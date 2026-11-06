"""v0.4.5 regression tests: real Drive-backed snapshots and safe HF cache."""
from pathlib import Path
import pytest
from colab_control.backend import ColabBackend, CommandResult, CliError
from colab_control.workspace import clean_snapshot_content


class RemoteRunner:
    def __init__(self, *, mounted=True, unsafe_download=False):
        self.calls = []
        self.mounted = mounted
        self.unsafe_download = unsafe_download

    def run(self, args, *, stdin=None, timeout=25):
        self.calls.append((args, stdin, timeout))
        if args[0] == 'status':
            return CommandResult('[test] vm1 | Hardware: T4 | Shape: Standard | Variant: GPU | Status: IDLE')
        if args[0] == 'exec':
            if '___CCC_FREEZE_BEGIN___' in (stdin or ''):
                return CommandResult('___CCC_FREEZE_BEGIN___\ntorch==2.5.0\ntransformers==4.45.0\n-e https://evil.example/x\n___CCC_FREEZE_END___')
            if 'CCC_DRIVE_READY' in (stdin or ''):
                return CommandResult('CCC_DRIVE_READY' if self.mounted else 'CCC_DRIVE_UNMOUNTED')
            if 'CCC_READY' in (stdin or ''):
                return CommandResult('CCC_READY' if self.mounted else 'CCC_MISSING')
            if 'CACHE_READY' in (stdin or ''):
                return CommandResult('CACHE_READY: /content/mydrive/model-cache/huggingface')
        if args[0] == 'download':
            local=Path(args[-1]);local.write_text('torch==2.5.0\n--extra-index-url=https://untrusted.example\n' if self.unsafe_download else 'torch==2.5.0\n',encoding='utf-8')
        return CommandResult('ok')


def test_snapshot_defaults_to_project_drive_without_persistent_wsl_copy(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path))
    runner=RemoteRunner()
    info=ColabBackend(runner).environment_snapshot('train','custom')
    assert info['storage']=='drive' and info['count']==2
    assert info['remote_path']=='/content/mydrive/ColabProjects/train/requirements.txt'
    assert 'path' not in info  # Drive mode does not leave an additional permanent WSL copy
    upload=[a for a,_,_ in runner.calls if a[0]=='upload']
    assert len(upload)==1 and upload[0][-1]=='content/mydrive/ColabProjects/train/requirements.txt'
    prepare=next(src for args,src,_ in runner.calls if args[0]=='exec' and 'CCC_DRIVE_READY' in src)
    assert "os.path.ismount('/content/mydrive')" not in prepare  # Uses validated variable
    assert "mount='/content/mydrive'" in prepare


def test_snapshot_refuses_unmounted_drive_and_does_not_fake_cloud_save(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path))
    runner=RemoteRunner(mounted=False)
    with pytest.raises(CliError, match='网盘未挂载'):
        ColabBackend(runner).environment_snapshot('train','custom')
    assert not any(args[0]=='upload' for args,_,_ in runner.calls)
    assert not (tmp_path/'colab-cli-control-center/snapshots/train/requirements.txt').exists()


def test_wsl_only_snapshot_does_not_touch_drive(tmp_path, monkeypatch):
    monkeypatch.setattr(Path,'home', classmethod(lambda cls: tmp_path))
    runner=RemoteRunner(mounted=False)
    data=ColabBackend(runner).environment_snapshot('train','custom','wsl')
    assert data['storage']=='wsl'
    assert not any(args[0]=='upload' for args,_,_ in runner.calls)


def test_restore_untrusted_cloud_requirements_are_rejected():
    runner=RemoteRunner(unsafe_download=True)
    with pytest.raises(ValueError, match='不支持的条目'):
        ColabBackend(runner).environment_restore('train','custom')
    assert not any(args[0]=='install' for args,_,_ in runner.calls)


def test_restore_good_cloud_requirements_calls_official_cli():
    runner=RemoteRunner()
    ColabBackend(runner).environment_restore('train','custom')
    assert any(args[0]=='install' and args[1:4]==['-s','train','-r'] for args,_,_ in runner.calls)


def test_drive_bootstrap_rejects_escape_and_uses_safe_path():
    b=ColabBackend(RemoteRunner())
    with pytest.raises(CliError):b.environment_bootstrap('train','/content/mydrive/../private.py',source='drive',drive_mode='custom')
    with pytest.raises(CliError):b.environment_bootstrap('train','/content/elsewhere/start.py',source='drive',drive_mode='custom')
    b.environment_bootstrap('train','/content/mydrive/project/setup.py',source='drive',drive_mode='custom')


def test_model_cache_removed_without_affecting_environment_snapshot():
    backend=ColabBackend(RemoteRunner())
    assert not hasattr(backend, 'configure_model_cache')
    assert hasattr(backend,'environment_snapshot')
    assert hasattr(backend,'environment_restore')

def test_snapshot_sanitizer_strict_pins():
    assert clean_snapshot_content('torch==2.5.0\n') == 'torch==2.5.0\n'
    for text in ['', 'pip install foo', 'git+ssh://secret', '--index-url=https://secret', 'pkg @ https://x']:
        with pytest.raises(ValueError):clean_snapshot_content(text)


def test_frontend_removes_cache_but_keeps_snapshot_and_nonblocking_refresh():
    source=(Path(__file__).resolve().parents[1]/'src/colab_control/web/app.js').read_text()
    assert '模型缓存' not in source
    assert "'/api/cache/setup'" not in source
    assert 'data-snapstore="drive"' in source
    assert 'setTimeout(() => refresh(true), 0);' in source
    assert 'state.pendingCreatedSession' in source
    assert 'await refresh(true)' not in source

