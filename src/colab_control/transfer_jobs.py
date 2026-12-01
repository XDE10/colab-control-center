"""Conservative, bounded Drive staging for large Colab files.

WSL files are copied directly by rclone; browser uploads are streamed to rcat.
No file content or OAuth tokens are persisted by this module. Never delete sources.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from threading import Lock, Thread
import os
import re
import shutil
import stat
import subprocess
import time
import uuid
import json

from .workspace import open_local_directory
from .file_ops import entry_name
from .backend import CliError

GIB = 1024 ** 3
STAGE_ROOT = 'ColabControl/transfers'
MAX_TRANSFER_FILES = 10000
MAX_DEPTH = 24
MAX_STREAM_BYTES = 50 * GIB
_SAFE_REMOTE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]*:$')


class StageError(ValueError):
    pass


@dataclass
class ManifestEntry:
    path: Path
    name: str
    is_dir: bool
    size: int
    fd: int | None = None

    def __iter__(self):
        return iter((self.path, self.name, self.is_dir, self.size))

    def __getitem__(self, index):
        return (self.path, self.name, self.is_dir, self.size)[index]

    def __len__(self):
        return 4

    @property
    def source_path(self) -> str:
        if self.fd is None:
            raise StageError('传输源描述符已关闭；拒绝重新按路径打开')
        return f'/proc/self/fd/{self.fd}'

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def rclone_binary_config() -> tuple[str, Path, str]:
    binary = shutil.which('rclone')
    config = Path.home() / '.config/colab-drive/mydrive.conf'
    if not binary:
        raise StageError('WSL 未安装 rclone；请先安装并配置网盘')
    if not config.is_file():
        raise StageError('未找到 ~/.config/colab-drive/mydrive.conf；无法从 WSL 直接上传 Drive')
    if config.is_symlink():
        raise StageError('rclone 配置不能是符号链接')
    return binary, config, 'mydrive:'


def _directory_manifest(fd: int) -> tuple[int, int]:
    count = 0
    bytes_total = 0
    for base, dirs, files, base_fd in os.fwalk('.', topdown=True, follow_symlinks=False,
                                                dir_fd=fd):
        if len(Path(base).parts) > MAX_DEPTH:
            raise StageError('文件夹层级超过限制')
        if any(name.startswith('.') for name in [*dirs, *files]):
            raise StageError('文件夹中存在隐藏文件或符号链接；请先检查源目录')
        for name in [*dirs, *files]:
            details = os.stat(name, dir_fd=base_fd, follow_symlinks=False)
            if stat.S_ISLNK(details.st_mode):
                raise StageError('文件夹中存在隐藏文件或符号链接；请先检查源目录')
        count += len(files)
        if count > MAX_TRANSFER_FILES:
            raise StageError('文件数量超过 10000 个；请拆分传输')
        for name in files:
            details = os.stat(name, dir_fd=base_fd, follow_symlinks=False)
            if not stat.S_ISREG(details.st_mode):
                raise StageError('存在非普通文件')
            bytes_total += details.st_size
    return count, bytes_total


def transfer_manifest(directory: str, names: list[str], *, retain: bool = False) -> list[ManifestEntry]:
    """Validate sources through descriptors and optionally retain them for a job."""
    if not isinstance(names, list) or not (1 <= len(names) <= 100):
        raise StageError('请选择 1–100 个文件或文件夹')
    results: list[ManifestEntry] = []
    count = 0
    try:
        with open_local_directory(directory) as root:
            for raw in names:
                name = entry_name(raw)
                fd, details = root.open_entry(name)
                keep = False
                try:
                    candidate = root.path / name
                    if stat.S_ISREG(details.st_mode):
                        item_count, bytes_total, is_dir = 1, details.st_size, False
                    elif stat.S_ISDIR(details.st_mode):
                        item_count, bytes_total = _directory_manifest(fd)
                        is_dir = True
                    else:
                        raise StageError(f'文件不存在：{name}')
                    count += item_count
                    if count > MAX_TRANSFER_FILES:
                        raise StageError('文件数量超过限制')
                    results.append(ManifestEntry(candidate, name, is_dir, bytes_total,
                                                 fd if retain else None))
                    keep = retain
                finally:
                    if not keep:
                        os.close(fd)
        if len({item.name for item in results}) != len(results):
            raise StageError('不能重复选择同名文件')
        return results
    except Exception:
        for item in results:
            item.close()
        raise


def stage_destination(job_id: str, name: str) -> str:
    if not re.fullmatch(r'[a-f0-9]{32}', job_id):
        raise StageError('传输任务标识无效')
    if not isinstance(name, str): raise StageError('文件路径无效')
    parts = name.split('/')
    if not 1 <= len(parts) <= MAX_DEPTH or any(not part or part in {'.','..'} for part in parts):
        raise StageError('文件夹相对路径无效')
    for part in parts: entry_name(part)
    return f'{STAGE_ROOT}/{job_id}/'+'/'.join(parts)


def vm_drive_root(drive_mode: str) -> str:
    if drive_mode == 'custom':
        return '/content/mydrive'
    if drive_mode == 'official':
        return '/content/drive/MyDrive'
    raise StageError('未知网盘模式')


def cloud_copy_script(source: str, destination: str, *, is_dir: bool) -> str:
    """VM-only copy; refuses symlinks, destination collisions and path escapes."""
    if not source.startswith('/content/') or not destination.startswith('/content/'):
        raise StageError('只能在 Colab 的 /content 范围内复制')
    return '''import pathlib, shutil, os
src = pathlib.Path(''' + repr(source) + ''')
dst = pathlib.Path(''' + repr(destination) + ''')
root = pathlib.Path('/content').resolve()
def checked(p):
    if p.is_symlink() or '..' in p.parts:
        raise ValueError('untrusted path')
    q=p.resolve(strict=False)
    if q == root or root not in q.parents: raise ValueError('outside /content')
    return q
src=checked(src); dst=checked(dst)
if str(src).startswith('/content/mydrive/') and not os.path.ismount('/content/mydrive'):
    raise ValueError('Drive is not mounted in the Colab runtime')
if not src.exists() or dst.exists() or not dst.parent.is_dir():
    raise ValueError('source missing or destination exists')
for base, dirs, files in os.walk(src) if src.is_dir() else []:
    for part in dirs+files:
        if (pathlib.Path(base)/part).is_symlink(): raise ValueError('symlink in directory')
if src.is_dir():
    shutil.copytree(src,dst,symlinks=False)
else:
    if not src.is_file(): raise ValueError('not regular file')
    shutil.copy2(src,dst)
print('CCC_DRIVE_COPY_OK')
'''


@dataclass
class Job:
    id: str
    state: str = 'queued'
    title: str = ''
    current: str = ''
    percent: int = 0
    transferred: int = 0
    total_bytes: int = 0
    count: int = 0
    done_count: int = 0
    message: str = ''
    staged_root: str = ''
    created_at: float = 0
    session: str = ''


class TransferManager:
    def __init__(self, backend, get_session=None, rclone=None, state_dir=None):
        self.backend = backend
        self.get_session = get_session
        self.rclone = rclone
        self.lock = Lock()
        self.jobs: dict[str, Job] = {}
        self.specs: dict[str, dict] = {}
        self.state_dir = Path(state_dir) if state_dir else (Path.home()/'.local/state/colab-cli-control-center/transfers')
        self._restore()

    def _restore(self):
        if not self.state_dir.is_dir(): return
        for f in list(self.state_dir.glob('*.json'))[-100:]:
            if not re.fullmatch(r'[a-f0-9]{32}',f.stem) or f.is_symlink(): continue
            try:
                payload = json.loads(f.read_text(encoding='utf-8'))
                job = Job(**payload['job'])
                if job.id != f.stem: continue
                if job.state not in {'done', 'failed'}:
                    job.state = 'failed'
                    job.message = '本地服务已重启；可从已完成文件继续重试'
                spec=payload['spec']
                if set(spec) != {'directory','names','mode','session','endpoint','dest_dir'}:continue
                self.jobs[job.id]=job
                self.specs[job.id]=spec
            except (ValueError,TypeError,KeyError,UnicodeError,OSError):continue

    def _persist(self,jid):
        self.state_dir.mkdir(parents=True, exist_ok=True,mode=0o700)
        self.state_dir.chmod(0o700)
        with self.lock:
            payload={'job':asdict(self.jobs[jid]), 'spec':dict(self.specs[jid])}
        dest=self.state_dir/(jid+'.json')
        temp=self.state_dir/(jid+'.'+uuid.uuid4().hex+'.tmp')
        with open(temp,'x',encoding='utf-8') as f:
            os.chmod(temp,0o600)
            json.dump(payload,f,ensure_ascii=False)
        os.replace(temp,dest)

    def snapshot(self, job_id: str):
        with self.lock:
            job = self.jobs.get(job_id)
            if not job: raise StageError('找不到传输任务')
            return asdict(job)

    def latest(self):
        with self.lock:
            return [asdict(j) for j in sorted(self.jobs.values(), key=lambda j:j.created_at, reverse=True)[:20]]

    def _update(self, job_id, **kwargs):
        with self.lock:
            for k, v in kwargs.items(): setattr(self.jobs[job_id], k, v)

    def start(self, *, directory: str, names: list[str], mode: str, session: str = '', endpoint: str = '', dest_dir: str = '/content', job_id: str | None = None):
        if mode not in {'drive', 'drive_and_colab'}:
            raise StageError('不支持的目标')
        if mode == 'drive_and_colab':
            if not session or not endpoint or not dest_dir.startswith('/content/') and dest_dir != '/content':
                raise StageError('需要指定活动的 Colab 会话与目标目录')
            if self.get_session:
                self.get_session(session, endpoint)
        binary, config, remote = self.rclone or rclone_binary_config()
        manifest = transfer_manifest(directory, names, retain=True)
        handed_off = False
        try:
            # Preflight conflicts before spending minutes uploading gigabytes.
            # The cloud-copy script independently rechecks destinations for TOCTOU.
            if mode == 'drive_and_colab':
                if not hasattr(self.backend, 'ls'):
                    raise StageError('无法检查 Colab 目标目录；已拒绝启动可能冲突的大文件中转')
                found = {item.name for item in self.backend.ls(session, dest_dir)}
                collisions = [name for _,name,_,_ in manifest if name in found]
                if collisions:
                    raise StageError('Colab 目标已存在同名文件或文件夹：' + ', '.join(collisions[:3]) + '；请先改名或选其他目录')
            jid = job_id or uuid.uuid4().hex
            if not re.fullmatch(r'[a-f0-9]{32}', jid): raise StageError('任务号无效')
            with self.lock:
                if sum(j.state in {'queued','running'} for j in self.jobs.values()) >= 2:
                    raise StageError('最多同时上传两个任务；请等待当前任务完成')
                if jid in self.jobs and (not job_id or self.jobs[jid].state != 'failed'): raise StageError('任务已存在')
                if len(self.jobs) > 100:
                    for key, job in list(self.jobs.items()):
                        if job.state in {'done','failed'}:
                            self.jobs.pop(key, None); self.specs.pop(key,None)
                            (self.state_dir/(key+'.json')).unlink(missing_ok=True)
                job = Job(jid, title='上传 Drive', total_bytes=sum(r[3] for r in manifest), count=len(manifest),
                          created_at=time.time(), staged_root=STAGE_ROOT+'/'+jid, session=session)
                self.jobs[jid] = job
                self.specs[jid] = {'directory':directory,'names':names,'mode':mode, 'session':session,'endpoint':endpoint,'dest_dir':dest_dir}
            self._persist(jid)
            def task():
                try:
                    self._run(jid, manifest, binary, config, remote, mode, session, endpoint, dest_dir)
                finally:
                    for item in manifest:
                        item.close()
            Thread(target=task, name=f'colab-transfer-{jid[:8]}', daemon=True).start()
            handed_off = True
            return asdict(job)
        finally:
            if not handed_off:
                for item in manifest:
                    item.close()

    def retry(self, jid):
        with self.lock:
            job = self.jobs.get(jid)
            if not job or job.state != 'failed': raise StageError('只有失败任务可以重试')
            spec = dict(self.specs[jid])
        return self.start(job_id=jid, **spec)

    def _run(self, jid, manifest, binary, config, remote, mode, session, endpoint, dest_dir):
        completed = 0
        try:
            self._update(jid,state='running',message='直接从 WSL 上传到 Google Drive')
            for i,item in enumerate(manifest):
                path, name, is_dir, size = item
                self._update(jid,current=name)
                remote_path=stage_destination(jid,name)
                args=[binary,'--config',str(config),'copyto',item.source_path,remote+remote_path,
                      '--copy-links=false','--stats=1s','--stats-one-line','--log-level=INFO',
                      '--checkers=2','--transfers=2']
                # rclone handles per-file retries; retrying the job skips identical files.
                descriptor_args = {'pass_fds': (item.fd,)} if item.fd is not None else {}
                process=subprocess.Popen(args,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
                                         text=True,bufsize=1,**descriptor_args)
                try:
                    for line in process.stderr:
                        m=re.search(r'\b(\d{1,3})%\b',line)
                        pct=max(0,min(99,int(m.group(1)))) if m else 0
                        self._update(jid,percent=int((completed+size*pct/100)/max(1,self.jobs[jid].total_bytes)*90))
                    status=process.wait()
                finally:
                    if process.poll() is None: process.kill()
                if status:
                    raise StageError('Drive 上传失败；检查 rclone 连接或配额后可重试')
                completed+=size
                self._update(jid,transferred=completed,done_count=i+1,percent=int(90*completed/max(1,self.jobs[jid].total_bytes)))
                self._persist(jid)
            if mode == 'drive_and_colab':
                if self.get_session: self.get_session(session, endpoint)
                status=self.backend.status(session)
                if status is None or status.status.upper().startswith('BUSY'):
                    raise StageError('已上传 Drive，但 Colab 内核忙碌或不可用；暂不复制到 /content，可稍后从 Drive 手动复制')
                self._update(jid,message='Drive 上传完成，正在云端复制到 /content',percent=90)
                for i,(_,name,is_dir,size) in enumerate(manifest):
                    if self.get_session:self.get_session(session, endpoint)
                    src='/content/mydrive/'+stage_destination(jid,name)
                    dest=dest_dir.rstrip('/')+'/'+name
                    code=cloud_copy_script(src,dest,is_dir=is_dir)
                    result=(self.backend.exec_long_code(session,code,timeout=1800) if hasattr(self.backend,'exec_long_code') else self.backend.exec_code(session,code,timeout=1800))
                    if 'CCC_DRIVE_COPY_OK' not in result:raise StageError('云端复制未确认完成；原件仍保留在 Drive')
                    self._update(jid,percent=int(90+10*(i+1)/len(manifest)))
            self._update(jid,state='done',percent=100,current='',message='已上传 Drive'+(' 并复制到 Colab' if mode=='drive_and_colab' else ''))
            self._persist(jid)
        except Exception as exc:
            self._update(jid,state='failed',message=str(exc)[:220])
            self._persist(jid)


def stream_to_drive(file_input, bytes_count: int, filename: str, jid: str, *, binary: str, config: Path,
                    remote: str = 'mydrive:', progress=None):
    """Browser -> rclone stdin -> Drive; no 1GB WSL temporary file.

    Crucially this cannot byte-resume: source stdin is not seekable. Failure
    must be retried from zero, unlike copyto's skip-identical behaviour.
    """
    if not 0 < bytes_count <= MAX_STREAM_BYTES: raise StageError('流式上传最大 50 GiB')
    target = remote + stage_destination(jid, filename)
    p = subprocess.Popen([binary,'--config',str(config),'rcat','--size',str(bytes_count),target],
                         stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    done=0
    try:
        while done < bytes_count:
            chunk=file_input.read(min(1024*1024,bytes_count-done))
            if not chunk:raise StageError('浏览器连接中断，上传内容不完整')
            p.stdin.write(chunk)
            done+=len(chunk)
            if progress:progress(done,bytes_count)
        p.stdin.close()
        err=p.stderr.read(8192)
        if p.wait(timeout=3600):raise StageError('Drive 流式上传失败，请重试：'+err.decode('utf-8','replace')[-150:])
    except Exception:
        p.kill();p.wait()
        raise
    finally:
        if p.poll() is None: p.kill()
    return STAGE_ROOT+'/'+jid+'/'+filename
