"""Shell-free adapter over the *existing* first-party `colab` binary."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import shutil
import subprocess
import sys
from typing import Protocol

from .models import (Usage, Session, RemoteFile, RemoteMetrics, parse_usage,
                     parse_sessions, parse_files, parse_probe, normalize_remote_path)
from .probe import PROBE_CODE
from .hardware import cli_accelerator_args
from .drive import OFFICIAL, CUSTOM, root_for_mode, mount_point_for_mode, validate_drive_mode


class CliError(RuntimeError):
    pass


@dataclass(frozen=True)
class CommandResult:
    stdout: str
    stderr: str = ""
    returncode: int = 0


class Runner(Protocol):
    def run(self, args: list[str], *, stdin: str | None = None, timeout: int = 25,
            max_file_bytes: int | None = None) -> CommandResult: ...


class SubprocessRunner:
    def __init__(self, binary: str = "colab") -> None:
        self.binary = shutil.which(binary) or binary

    @property
    def available(self) -> bool:
        return shutil.which(self.binary) is not None or Path(self.binary).is_file()

    def run(self, args: list[str], *, stdin: str | None = None, timeout: int = 25,
            max_file_bytes: int | None = None) -> CommandResult:
        if not self.available:
            raise CliError("colab binary not found. Run this app in the same WSL shell where `colab` works.")
        command = [self.binary, *args]
        if max_file_bytes is not None:
            if type(max_file_bytes) is not int or max_file_bytes < 1:
                raise ValueError('max_file_bytes must be a positive integer')
            # Install the hard limit in a fresh process before the CLI can read
            # or materialize any remote bytes. The CLI and its children inherit it.
            command = [sys.executable, '-m', 'colab_control._limited_exec',
                       str(max_file_bytes), *command]
        try:
            completed = subprocess.run(command, input=stdin, text=True,
                                       capture_output=True, timeout=timeout, check=False,
                                       encoding="utf-8", errors="replace")
        except subprocess.TimeoutExpired as e:
            raise CliError(f"Command timed out ({timeout}s): colab {args[0]}") from e
        except OSError as e:
            raise CliError(str(e)) from e
        result = CommandResult(completed.stdout, completed.stderr, completed.returncode)
        if result.returncode:
            # Avoid copying complete terminal data or sensitive URLs into UI errors.
            detail = (result.stderr or result.stdout).strip().splitlines()
            msg = detail[-1] if detail else "Unknown CLI error"
            raise CliError(f"colab {args[0]} failed: {msg[:240]}")
        return result


class ColabBackend:
    def __init__(self, runner: Runner | None = None) -> None:
        self.runner = runner or SubprocessRunner()

    def _call(self, *args: str, stdin: str | None = None, timeout: int = 25,
              max_file_bytes: int | None = None) -> str:
        if max_file_bytes is None:
            return self.runner.run(list(args), stdin=stdin, timeout=timeout).stdout
        return self.runner.run(list(args), stdin=stdin, timeout=timeout,
                               max_file_bytes=max_file_bytes).stdout

    def usage(self) -> Usage:
        return parse_usage(self._call("usage"))

    def sessions(self) -> list[Session]:
        return parse_sessions(self._call("sessions"))

    def status(self, name: str) -> Session | None:
        parsed = parse_sessions(self._call("status", "-s", name))
        return next((x for x in parsed if x.name == name), None)

    def ls(self, name: str, path: str = "/content") -> list[RemoteFile]:
        return parse_files(self._call("ls", "-s", name, normalize_remote_path(path), timeout=35))

    def upload(self, name: str, local: str, remote: str) -> str:
        path = Path(local).expanduser().resolve()
        if not path.is_file():
            raise CliError(f"Local file not found: {path}")
        if remote.strip().endswith("/"):
            remote = remote.rstrip("/") + "/" + path.name
        target = normalize_remote_path(remote)
        if target == "content" or target in {"content/drive", "content/drive/MyDrive", "content/mydrive"}:
            raise CliError("A specific target filename is required")
        return self._call("upload", "-s", name, str(path), target, timeout=180)

    def download(self, name: str, remote: str, local: str, *, timeout: int = 180,
                 max_file_bytes: int | None = None) -> str:
        dest = Path(local).expanduser().resolve()
        if dest.exists():
            raise CliError("Local destination already exists; choose a different path")
        if not dest.parent.is_dir():
            raise CliError("Local destination directory does not exist")
        return self._call("download", "-s", name, normalize_remote_path(remote), str(dest),
                          timeout=timeout, max_file_bytes=max_file_bytes)

    def _remote_file_detail(self, name: str, remote: str, *, digest: bool) -> str:
        """Ask an idle Colab kernel for metadata; never download first and check later."""
        import re
        import json
        target = '/' + normalize_remote_path(remote)
        status = self.status(name)
        if status and status.status.upper().startswith('BUSY'):
            raise CliError('训练进行中无法验证下载大小，请使用 Drive')
        code = ('from pathlib import Path\nimport hashlib\n'
                + 'p=Path(' + repr(target) + ')\n'
                + "if not p.is_file() or p.is_symlink(): raise ValueError('not a regular file')\n"
                + "if Path('/content').resolve() not in p.resolve().parents: raise ValueError('file outside /content')\n")
        if digest:
            code += ("h=hashlib.sha256()\nwith p.open('rb') as f:\n"
                     "    for chunk in iter(lambda: f.read(1048576), b''): h.update(chunk)\n"
                     "print('CCC_SHA256:'+h.hexdigest())\n")
        else:
            code += "print('CCC_FILE_SIZE:'+str(p.stat().st_size))\n"
        result = self.exec_code(name, code, timeout=180 if digest else 30)
        pattern = r'CCC_SHA256:([a-f0-9]{64})' if digest else r'CCC_FILE_SIZE:(\d+)'
        match = re.search(pattern, result)
        if not match:
            raise CliError('云端未返回可验证的文件元信息，已中止传输')
        return match.group(1)

    def remote_file_size(self, name: str, remote: str) -> int:
        return int(self._remote_file_detail(name, remote, digest=False))

    def remote_file_sha256(self, name: str, remote: str) -> str:
        return self._remote_file_detail(name, remote, digest=True)

    def remove(self, name: str, remote: str) -> str:
        safe = normalize_remote_path(remote)
        if safe == "content" or safe in {"content/drive", "content/drive/MyDrive", "content/mydrive"}:
            raise CliError("Protected remote directory")
        return self._call("rm", "-s", name, safe, timeout=35)

    def probe(self, name: str) -> RemoteMetrics:
        return parse_probe(self._call("exec", "-s", name, stdin=PROBE_CODE, timeout=45))

    def monitor_start(self, name: str) -> None:
        """One-time shell-free install; MUST only be called while kernel is idle."""
        from .monitor_agent import AGENT_BOOTSTRAP
        out = self.exec_code(name, AGENT_BOOTSTRAP, timeout=65)
        if 'CCC_MONITOR_STARTED' not in out:
            raise CliError('云端监控代理没有确认启动')

    def monitor_read(self, name: str) -> tuple[RemoteMetrics, float]:
        """Read the 3s agent sample through Contents API, not the busy kernel."""
        import json, time
        from .monitor_agent import AGENT_FILE, AGENT_MAX_BYTES
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(prefix='colab-gpu-sample-') as directory:
            target = Path(directory) / 'metrics.json'
            # A fresh sample is already stale after 18 seconds. Keep this tiny
            # transfer bounded in both local file allocation and worker time.
            self.download(name, AGENT_FILE, str(target), timeout=15,
                          max_file_bytes=AGENT_MAX_BYTES)
            if not target.is_file() or target.stat().st_size > AGENT_MAX_BYTES:
                raise CliError('GPU 采样结果不存在或格式异常')
            payload = json.loads(target.read_text(encoding='utf-8'))
        timestamp = float(payload.pop('sampled_at'))
        age = max(0.0, time.time() - timestamp)
        if age > 18 or timestamp > time.time() + 5:
            raise CliError('GPU 采样超过 18 秒没有更新')
        keys = RemoteMetrics.__dataclass_fields__
        return RemoteMetrics(**{k:v for k,v in payload.items() if k in keys}), timestamp

    def monitor_preflight(self, name: str, hardware: str, *, timeout: float = 25.0) -> dict:
        """Fail-closed training gate: two separate fresh samples from one VM.

        Never uses a Colab execution kernel once training is running. If the agent
        is missing, bootstrap only while the kernel is IDLE; the caller must also
        confirm the session endpoint hasn't changed before starting the job.
        """
        import time
        from .monitor_gate import validate_monitor_sample
        if hardware.upper().startswith('TPU') or hardware.upper().startswith('V5') or hardware.upper().startswith('V6'):
            raise CliError('当前版本未实现可靠的 TPU 监控，禁止通过控制台启动 TPU 训练')
        end = time.monotonic() + max(1.0, min(timeout, 60.0))
        first = None
        started = False
        last_error = '未获取到 GPU 监控数据'
        while time.monotonic() < end:
            try:
                sample, stamp = self.monitor_read(name)
            except (CliError, ValueError, OSError, TypeError) as exc:
                last_error = str(exc)
                # Missing sample: bootstrap only in IDLE. Training kernel is never
                # interrupted by a monitor installation attempt.
                if not started:
                    status = self.status(name)
                    if status is None or status.status.upper().startswith('BUSY'):
                        raise CliError('内核正忙或状态不可知，无法安全初始化监控。请先在空闲会话启动监控。') from exc
                    self.monitor_start(name)
                    started = True
                    first = None
            else:
                # Invalid values are real telemetry failures, NOT an invitation
                # to inject/restart another monitor process.
                validate_monitor_sample(sample, stamp, hardware)
                if first is not None and stamp > first + 0.5:
                    return {'ready': True, 'samples': 2, 'sampled_at': stamp,
                            'hardware': hardware, 'gpu_name': sample.gpu_name,
                            'vram_used_mib': sample.vram_used_mib,
                            'vram_total_mib': sample.vram_total_mib}
                if first is None or stamp < first:
                    first = stamp
            time.sleep(0.7)
        raise CliError('监控未通过训练前检查（需连续两次有效采样）：' + last_error[:150])

    def log(self, name: str, count: int = 60) -> str:
        return self._call("log", "-s", name, "-n", str(min(500, max(1, count))))

    def version(self) -> str:
        return self._call("version").strip()

    def exec_code(self, name: str, code: str, *, timeout: int = 120) -> str:
        if not code.strip():
            raise CliError("Code is empty")
        return self._call("exec", "-s", name, stdin=code, timeout=timeout)

    def exec_long_code(self, name: str, code: str, *, timeout: int = 1800) -> str:
        """Run a trusted large file copy without CLI's default 30s idle-output timeout.

        Only invoke while the session is idle; caller rechecks session identity.
        """
        if not code.strip():
            raise CliError("Code is empty")
        return self._call("exec", "-s", name, "--timeout", "0", stdin=code, timeout=timeout)

    def stop(self, name: str) -> str:
        return self._call("stop", "-s", name, timeout=45)

    def restart_kernel(self, name: str) -> str:
        return self._call("restart-kernel", "-s", name, timeout=45)

    def new(self, name: str, accelerator: str = "CPU", high_ram: bool = False) -> str:
        args = ["new", "-s", name]
        args.extend(cli_accelerator_args(accelerator, high_ram))
        return self._call(*args, timeout=120)

    def drive_command(self, operation: str, name: str | None = None) -> str:
        """Read-only status/check from the installed colab-drive v1.2 script."""
        if operation not in {"check", "watch-status"}:
            raise CliError("Unsupported Drive status operation")
        if operation == "check" and not name:
            raise CliError("Choose a session before checking a mount")
        executable = shutil.which("colab-drive")
        if executable is None:
            raise CliError("colab-drive not found. Install your v1.2 script in this WSL environment.")
        try:
            cmd = [executable, operation] + ([name] if name else [])
            proc = subprocess.run(cmd, text=True, capture_output=True, timeout=90,
                                  encoding="utf-8", errors="replace", check=False)
        except (subprocess.TimeoutExpired, OSError) as e:
            raise CliError(f"colab-drive {operation} failed: {e}") from e
        if proc.returncode:
            raise CliError((proc.stderr or proc.stdout).strip()[-300:] or f"colab-drive exit {proc.returncode}")
        return proc.stdout.strip()

    def drive_status(self, name: str, mode: str = OFFICIAL) -> str:
        """Report mount status without performing any new mount or OAuth flow."""
        mode = validate_drive_mode(mode)
        if mode == CUSTOM:
            return self.drive_command('check', name)
        check = ("import os\n"
                 "p='/content/drive'\n"
                 "print('DRIVE_MOUNTED' if os.path.ismount(p) and "
                 "os.path.isdir('/content/drive/MyDrive') else 'DRIVE_NOT_MOUNTED')\n")
        result = self.exec_code(name, check)
        if 'DRIVE_MOUNTED' in result:
            return 'Google Drive 已挂载：/content/drive/MyDrive'
        if 'DRIVE_NOT_MOUNTED' in result:
            return 'Google Drive 尚未挂载'
        raise CliError('暂时无法确认 Google Drive 挂载状态')

    def manage_drive_watcher(self, operation: str) -> str:
        """Use the user's installed colab-drive v1.2, never create Colab sessions.

        watch-start may automatically upload credentials to newly discovered VMs;
        it must only be invoked after the user's explicit UI confirmation.
        """
        if operation not in {"watch-start", "watch-stop", "watch-status"}:
            raise CliError("Unsupported watch command")
        executable = shutil.which("colab-drive")
        if executable is None:
            raise CliError("未找到 colab-drive；请先在 WSL 安装你现有的 v1.2 脚本")
        try:
            proc = subprocess.run([executable, operation], capture_output=True, text=True,
                                  timeout=40, encoding="utf-8", errors="replace", check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CliError(f"colab-drive {operation} 超时或无法运行") from exc
        if proc.returncode:
            raise CliError(f"colab-drive {operation} 失败：{(proc.stderr or proc.stdout).strip()[-260:]}")
        return (proc.stdout or proc.stderr).strip()[-1200:] or f"colab-drive {operation} 执行完成"

    def mount_personal_drive(self, name: str) -> str:
        """Explicit request only. May transfer the user's rclone credentials to the Colab VM."""
        executable = shutil.which("colab-drive")
        if executable is None:
            raise CliError("未检测到 colab-drive，请先在 WSL 配置你的 v1.2 挂载脚本")
        try:
            proc = subprocess.run([executable, "up", name], capture_output=True, text=True,
                                  timeout=240, encoding="utf-8", errors="replace", check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CliError("网盘挂载超时或无法启动，请在 WSL 中运行 colab-drive doctor NAME 检查") from exc
        if proc.returncode:
            raise CliError("网盘挂载失败，请在 WSL 中运行 colab-drive doctor NAME 检查")
        return "挂载指令执行完成。请刷新并确认 /content/mydrive 可访问。"

    @staticmethod
    def _snapshot_remote_path(project: str, drive_mode: str) -> str:
        from .workspace import validate_project_name
        project = validate_project_name(project)
        return root_for_mode(validate_drive_mode(drive_mode)) + f'/ColabProjects/{project}/requirements.txt'

    def _prepare_drive_dir(self, name: str, folder: str, drive_mode: str) -> None:
        """Prove the FUSE mount exists before creating files. No OAuth operations."""
        mount = mount_point_for_mode(validate_drive_mode(drive_mode))
        code = ("import os\nfrom pathlib import Path\n"
                + f"mount={mount!r}\ntarget={folder!r}\n"
                + "if not os.path.ismount(mount):\n"
                + "    print('CCC_DRIVE_UNMOUNTED')\n"
                + "else:\n"
                + "    Path(target).mkdir(parents=True, exist_ok=True)\n"
                + "    print('CCC_DRIVE_READY')\n")
        result = self.exec_code(name, code, timeout=55)
        if 'CCC_DRIVE_UNMOUNTED' in result:
            raise CliError(f'网盘未挂载：{mount}。请先到「文件」页挂载；此次没有在 WSL 留下持久副本。')
        if 'CCC_DRIVE_READY' not in result:
            raise CliError('无法确认网盘已挂载，未向临时 /content 假目录写入快照')

    def environment_snapshot(self, name: str, drive_mode: str = OFFICIAL,
                             storage: str = 'drive', project: str | None = None,
                             overwrite: bool = False) -> dict:
        """Project-owned freeze file, Drive-first, without permanent WSL duplicates."""
        from .workspace import validate_project_name, extract_freeze, local_project_snapshot
        from tempfile import TemporaryDirectory
        project = validate_project_name(project or name)
        if storage not in {'drive', 'wsl'}:
            raise CliError('未知的环境快照保存位置')
        code = ("import subprocess,sys\n"
                "print('___CCC_FREEZE_BEGIN___')\n"
                "r=subprocess.run([sys.executable,'-m','pip','freeze'],capture_output=True,text=True,timeout=60)\n"
                "print(r.stdout if r.returncode==0 else '')\n"
                "print('___CCC_FREEZE_END___')")
        data = extract_freeze(self.exec_code(name, code, timeout=90))
        if storage == 'wsl':
            path = local_project_snapshot(project, create=False)
            if path.exists() and not overwrite:
                raise CliError('REQUIREMENTS_EXISTS: 项目根目录已有 requirements.txt，请确认覆盖')
            path = local_project_snapshot(project, create=True)
            # Restrict permissions, atomic replacement.
            temp = path.with_name('requirements.txt.tmp')
            temp.write_text(data['content'], encoding='utf-8')
            temp.chmod(0o600)
            temp.replace(path)
            path.chmod(0o600)
            return {'project': project, 'storage': 'wsl', 'path': str(path),
                    'count': data['count'], 'excluded': data['excluded']}
        remote = self._snapshot_remote_path(project, drive_mode)
        # Verify the mount BEFORE staging the temporary upload file.
        folder = remote.rsplit('/', 1)[0]
        self._prepare_drive_dir(name, folder, drive_mode)
        if not overwrite:
            files = self.ls(name, folder)
            if any(item.name == 'requirements.txt' for item in files):
                raise CliError('REQUIREMENTS_EXISTS: 网盘项目根目录已有 requirements.txt，请确认覆盖')
        with TemporaryDirectory(prefix='colab-snapshot-') as td:
            staged = Path(td) / 'requirements.txt'
            staged.write_text(data['content'], encoding='utf-8')
            self.upload(name, str(staged), remote)
        return {'project': project, 'storage': 'drive', 'remote_path': remote,
                'count': data['count'], 'excluded': data['excluded']}

    def environment_restore(self, name: str, drive_mode: str = OFFICIAL,
                            source: str = 'drive', project: str | None = None) -> str:
        from .workspace import validate_project_name, local_project_snapshot, clean_snapshot_content, existing_project_requirements
        from tempfile import TemporaryDirectory
        project = validate_project_name(project or name)
        if source not in {'drive', 'wsl'}:
            raise CliError('未知的环境快照来源')
        if source == 'wsl':
            path = existing_project_requirements(project) or local_project_snapshot(project)
            if not path.is_file() and project == name:
                # Read-only compatibility for v0.4.5 snapshots; never write new
                # data into the old application-specific folder.
                from .workspace import snapshot_dir
                old = snapshot_dir(name) / 'requirements.txt'
                if old.is_file():
                    path = old
            if not path.is_file():
                raise CliError(f'项目 {project} 中尚未保存环境依赖清单')
            # Validate before any pip install, including WSL-authored files.
            clean_snapshot_content(path.read_text(encoding='utf-8'))
            return self._call('install', '-s', name, '-r', str(path), timeout=900)
        root = root_for_mode(validate_drive_mode(drive_mode)) + f'/ColabProjects/{project}'
        candidates = [root + '/requirements.txt', root + '/requirement.txt',
                      root + '/env/requirements.lock']
        if project == name:
            candidates.append(root_for_mode(validate_drive_mode(drive_mode))
                              + f'/ColabControl/snapshots/{name}/requirements.txt')
        mount = mount_point_for_mode(validate_drive_mode(drive_mode))
        # Mount verification is read-only; never create a directory on restore.
        check = self.exec_code(name, f"import os; print('CCC_READY' if os.path.ismount({mount!r}) else 'CCC_MISSING')", timeout=40)
        if 'CCC_READY' not in check:
            raise CliError('网盘未挂载，无法恢复依赖')
        with TemporaryDirectory(prefix='colab-snapshot-') as td:
            dest = Path(td) / 'requirements.txt'
            last_missing = None
            for remote in candidates:
                try:
                    self.download(name, remote, str(dest))
                    break
                except CliError as exc:
                    dest.unlink(missing_ok=True)
                    if not any(t in str(exc).lower() for t in ('404', 'not found', '不存在', 'no such file')):
                        raise
                    last_missing = exc
            else:
                raise CliError(f'在项目 {project} 根目录没有找到 requirements.txt 或旧版快照') from last_missing
            safe = clean_snapshot_content(dest.read_text(encoding='utf-8'))
            dest.write_text(safe, encoding='utf-8')
            return self._call('install', '-s', name, '-r', str(dest), timeout=900)

    @staticmethod
    def _project_script_path(project: str, drive_mode: str) -> str:
        from .workspace import validate_project_name
        project = validate_project_name(project)
        return root_for_mode(drive_mode) + f'/ColabProjects/{project}/scripts/bootstrap.py'

    def environment_bootstrap(self, name: str, local_script: str, *,
                              source: str = 'wsl', drive_mode: str = OFFICIAL,
                              project: str | None = None) -> str:
        from .workspace import validate_project_name, project_root
        project = validate_project_name(project or name)
        if not local_script:
            local_script = (str(project_root() / project / 'scripts' / 'bootstrap.py')
                            if source == 'wsl' else
                            self._project_script_path(project, drive_mode))
        if source == 'wsl':
            from .workspace import local_path
            p = local_path(local_script)
            if not p.is_file() or p.suffix != '.py':
                raise CliError('初始化脚本必须是 ~/projects 内的 .py 文件')
            return self._call('exec', '-s', name, '-f', str(p), timeout=600)
        if source != 'drive':
            raise CliError('不支持的脚本来源')
        # Running user-selected scripts intentionally executes Python in the VM.
        from pathlib import PurePosixPath
        root = PurePosixPath(root_for_mode(validate_drive_mode(drive_mode)))
        script = PurePosixPath(local_script)
        if not script.is_absolute() or '..' in script.parts or script.suffix != '.py' or script == root or root not in script.parents:
            raise CliError('脚本必须是所选云盘目录下的 .py 文件')
        mount = mount_point_for_mode(drive_mode)
        code = ("from pathlib import Path\nimport os,runpy\n"
                + f"if not os.path.ismount({mount!r}): raise RuntimeError('云盘未挂载')\n"
                + f"script={str(script)!r}\n"
                + "if not Path(script).is_file():\n"
                + "    raise FileNotFoundError(script)\n"
                + "runpy.run_path(script,run_name='__main__')\n")
        return self.exec_code(name, code, timeout=600)

    def rebuild(self, name: str, accelerator: str, high_ram: bool = False) -> str:
        """Destructive: caller must explicitly reconfirm files are preserved."""
        cli_accelerator_args(accelerator, high_ram)  # Validate before releasing old runtime.
        current = self.status(name)
        if current is None or current.status.upper().startswith('BUSY'):
            raise CliError('运行中的会话不能一键切换，请先停止任务并刷新')
        self.stop(name)
        try:
            return self.new(name, accelerator, high_ram)
        except Exception as exc:
            raise CliError('旧运行环境已释放，但新硬件分配失败。请在「会话」中重新创建：' + str(exc)) from exc

    def url(self, name: str) -> str:
        return self._call("url", "-s", name).strip()

    @staticmethod
    def interactive_args(operation: str, name: str, *, path: str = "/content/drive") -> list[str]:
        if operation == "mount":
            return ["drivemount", "-s", name, path]
        if operation == "console":
            return ["console", "-s", name]
        if operation == "repl":
            return ["repl", "-s", name]
        if operation == "edit":
            return ["edit", "-s", name, normalize_remote_path(path)]
        raise ValueError("Unsupported interactive operation")

class DemoBackend(ColabBackend):
    """Completely offline illustrative data; all mutating operations are disabled."""
    def __init__(self) -> None:
        self.runner = None

    def usage(self) -> Usage:
        return Usage(172.40, 2.11, 1)

    def sessions(self) -> list[Session]:
        return [Session("training", "demo-endpoint", "G4", "Standard", "GPU", "IDLE"),
                Session("experiments", "demo-2", "CPU", "Standard", "DEFAULT", "IDLE")]

    def status(self, name: str) -> Session | None:
        return next((s for s in self.sessions() if s.name == name), None)

    def ls(self, name: str, path: str = "/content") -> list[RemoteFile]:
        if path.rstrip("/") == "/content":
            return [RemoteFile("mydrive", True), RemoteFile("drive", True), RemoteFile("samples", True),
                    RemoteFile("train.py", False), RemoteFile("model.pt", False)]
        if path.rstrip("/") in {"/content/mydrive", "/content/drive/MyDrive"}:
            return [RemoteFile("research", True), RemoteFile("checkpoints", True)]
        return []

    def probe(self, name: str) -> RemoteMetrics:
        return RemoteMetrics(gpu_name="NVIDIA RTX PRO 6000 Blackwell Server Edition", gpu_percent=37.0,
                             vram_used_mib=3250.0, vram_total_mib=98304.0,
                             gpu_temp_c=48.0, cpu_percent=14.2,
                             ram_used_gib=4.4, ram_total_gib=12.7,
                             disk_used_gib=8.1, disk_total_gib=78.2,
                             drive_mounted=True, python_version="3.12",
                             torch_version="2.x")

    def log(self, name: str, count: int = 60) -> str:
        return "[DEMO] Session created\n[DEMO] train.py executed\n[DEMO] checkpoint saved"

    def version(self) -> str:
        return "Demo environment (offline)"

    def _call(self, *args: str, stdin: str | None = None, timeout: int = 25) -> str:
        raise CliError("Demo mode is read-only. Restart without --demo to use real Colab.")
