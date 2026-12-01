from pathlib import Path
import json
import sys
import time
import pytest
from colab_control.backend import ColabBackend, CliError, CommandResult, DemoBackend


class FakeRunner:
    def __init__(self, result: str = ""):
        self.calls = []
        self.result = result

    def run(self, args, *, stdin=None, timeout=25):
        self.calls.append((args, stdin, timeout))
        return CommandResult(self.result)


def test_sessions_use_existing_colab_cli():
    r = FakeRunner("[research] vm1 | Hardware: L4 | Shape: Standard | Variant: GPU")
    backend = ColabBackend(r)
    sessions = backend.sessions()
    assert r.calls[0][0] == ["sessions"]
    assert sessions[0].hardware == "L4"


def test_ls_exact_official_flags():
    r = FakeRunner("train.py\ndrive/\n")
    backend = ColabBackend(r)
    entries = backend.ls("research", "/content")
    assert r.calls[0][0] == ["ls", "-s", "research", "content"]
    assert entries[0].name == "drive"


def test_mount_is_delegated_as_interactive_command():
    assert ColabBackend.interactive_args("mount", "research") == [
        "drivemount", "-s", "research", "/content/drive"]


def test_code_piped_into_official_exec():
    r = FakeRunner("ready")
    backend = ColabBackend(r)
    backend.exec_code("lab", "print('ready')")
    assert r.calls[0][0] == ["exec", "-s", "lab"]
    assert r.calls[0][1] == "print('ready')"


def test_upload_and_target(tmp_path):
    src = tmp_path / "train.py"
    src.write_text("print(1)")
    r = FakeRunner()
    ColabBackend(r).upload("lab", str(src), "/content/")
    assert r.calls[0][0] == ["upload", "-s", "lab", str(src), "content/train.py"]


def test_upload_requires_existing_source(tmp_path):
    with pytest.raises(CliError):
        ColabBackend(FakeRunner()).upload("lab", str(tmp_path / "missing"), "/content/missing")


def test_download_no_overwrite(tmp_path):
    target = tmp_path / "file.py"
    target.write_text("existing")
    with pytest.raises(CliError):
        ColabBackend(FakeRunner()).download("lab", "/content/file.py", str(target))
    assert target.read_text() == "existing"


def test_delete_protected_roots():
    for path in ["/content", "/content/drive", "/content/drive/MyDrive"]:
        with pytest.raises(CliError):
            ColabBackend(FakeRunner()).remove("lab", path)


def test_demo_is_never_mutating():
    backend = DemoBackend()
    assert backend.sessions() and backend.usage().balance == 172.4
    with pytest.raises(CliError):
        backend.stop("training")


def test_new_runtime_flags():
    r = FakeRunner()
    backend = ColabBackend(r)
    backend.new("name", "T4")
    backend.new("other", "TPU:v5e1")
    assert r.calls[0][0] == ["new", "-s", "name", "--gpu", "T4"]
    assert r.calls[1][0] == ["new", "-s", "other", "--tpu", "v5e1"]


def test_probe_code_is_read_only_remote_probe():
    from colab_control.probe import PROBE_CODE
    assert "nvidia-smi" in PROBE_CODE and "psutil" in PROBE_CODE
    assert "COLAB_MONITOR_JSON:" in PROBE_CODE
    assert "pip install" not in PROBE_CODE


def test_subprocess_runner_resolves_same_shell_colab(tmp_path, monkeypatch):
    from colab_control.backend import SubprocessRunner
    executable = tmp_path / "colab"
    executable.write_text("#!/bin/sh\nprintf 'Current balance: 10 compute units\\nUsage rate: 1/hr\\nActive assignments: 1\\n'\n")
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    result = ColabBackend(SubprocessRunner()).usage()
    assert result.balance == 10 and result.allocations == 1


def test_argv_not_shell_evaluated(tmp_path, monkeypatch):
    from colab_control.backend import SubprocessRunner
    marker = tmp_path / "BAD"
    executable = tmp_path / "colab"
    executable.write_text("#!/bin/sh\nprintf 'session arg handled literally\\n'\n")
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    runner = SubprocessRunner()
    runner.run(["status", "-s", f"$(touch {marker})"])
    assert not marker.exists()


def test_backend_sessions_empty_message_no_phantom_runtime():
    r = FakeRunner("[colab] No active sessions found on server.\n")
    assert ColabBackend(r).sessions() == []
    assert r.calls == [(["sessions"], None, 25)]


class MonitorRunner:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def run(self, args, *, stdin=None, timeout=25, max_file_bytes=None):
        self.calls.append((args, stdin, timeout, max_file_bytes))
        Path(args[-1]).write_text(json.dumps(self.payload), encoding='utf-8')
        return CommandResult('')


def test_monitor_download_is_bounded_and_valid_samples_still_parse():
    from colab_control.monitor_agent import AGENT_MAX_BYTES
    sampled_at = time.time()
    runner = MonitorRunner({'sampled_at': sampled_at, 'gpu_percent': 42})
    metrics, stamp = ColabBackend(runner).monitor_read('training')
    args, stdin, timeout, max_file_bytes = runner.calls[0]
    assert args[:3] == ['download', '-s', 'training']
    assert stdin is None and timeout == 15 and max_file_bytes == AGENT_MAX_BYTES
    assert stamp == sampled_at and metrics.gpu_percent == 42


def test_file_limit_wrapper_sets_hard_limit_before_exec(monkeypatch):
    from colab_control import _limited_exec
    calls = []
    monkeypatch.setattr(_limited_exec.signal, 'signal',
                        lambda sig, action: calls.append(('signal', sig, action)))
    monkeypatch.setattr(_limited_exec.resource, 'setrlimit',
                        lambda kind, limits: calls.append(('limit', kind, limits)))
    def stop_exec(binary, argv):
        calls.append(('exec', binary, argv))
        raise RuntimeError('exec intercepted')
    monkeypatch.setattr(_limited_exec.os, 'execvp', stop_exec)
    with pytest.raises(RuntimeError, match='intercepted'):
        _limited_exec.exec_with_file_limit(['16384', 'colab', 'download'])
    assert calls[0][:2] == ('signal', _limited_exec.signal.SIGXFSZ)
    assert calls[1] == ('limit', _limited_exec.resource.RLIMIT_FSIZE, (16384, 16384))
    assert calls[2] == ('exec', 'colab', ['colab', 'download'])


def test_subprocess_runner_wraps_only_file_limited_calls(monkeypatch):
    from colab_control import backend as backend_module
    from colab_control.backend import SubprocessRunner
    commands = []
    def capture(command, **kwargs):
        commands.append(command)
        return backend_module.subprocess.CompletedProcess(command, 0, '', '')
    monkeypatch.setattr(backend_module.subprocess, 'run', capture)
    runner = SubprocessRunner('/bin/true')
    runner.run(['download', 'target'], max_file_bytes=16384)
    runner.run(['status'])
    assert commands[0] == [sys.executable, '-m', 'colab_control._limited_exec',
                           '16384', '/bin/true', 'download', 'target']
    assert commands[1] == ['/bin/true', 'status']
