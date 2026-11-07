"""Project-owned Drive-first files and v0.4.5 read compatibility."""
from pathlib import Path
import pytest
from colab_control.backend import ColabBackend, CommandResult, CliError
from colab_control.workspace import validate_project_name, local_project_snapshot


class FakeRunner:
    def __init__(self, mounted=True, fallback=False):
        self.calls=[];self.mounted=mounted;self.fallback=fallback
    def run(self,args,*,stdin=None,timeout=25):
        self.calls.append((args,stdin,timeout))
        if args[0]=='exec':
            if '___CCC_FREEZE_BEGIN___' in (stdin or ''):
                return CommandResult('___CCC_FREEZE_BEGIN___\ntorch==2.5.0\n-e git+https://bad.example/a\n___CCC_FREEZE_END___')
            if 'CCC_DRIVE_READY' in (stdin or ''):
                return CommandResult('CCC_DRIVE_READY' if self.mounted else 'CCC_DRIVE_UNMOUNTED')
            if 'CCC_READY' in (stdin or ''):
                return CommandResult('CCC_READY' if self.mounted else 'CCC_MISSING')
        if args[0]=='download':
            if self.fallback and '/ColabProjects/' in args[-2]:
                raise CliError('colab download failed: 404 not found')
            Path(args[-1]).write_text('torch==2.5.0\n',encoding='utf-8')
        return CommandResult('ok')


def test_project_name_not_tied_to_session_and_does_not_persist_local(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_DATA_HOME',str(tmp_path/'xdg'))
    monkeypatch.setenv('HOME',str(tmp_path/'home'))
    runner=FakeRunner();data=ColabBackend(runner).environment_snapshot('runtime-01','custom',project='paper-training')
    assert data['remote_path']=='/content/mydrive/ColabProjects/paper-training/requirements.txt'
    assert 'path' not in data
    assert not list(tmp_path.rglob('requirements.lock'))
    uploads=[args for args,_,_ in runner.calls if args[0]=='upload']
    assert len(uploads)==1
    assert not Path(uploads[0][-2]).exists(), 'staged file must be deleted'


def test_wsl_project_snapshot_only_when_user_requests(tmp_path,monkeypatch):
    monkeypatch.setattr(Path,'home',classmethod(lambda cls:tmp_path))
    runner=FakeRunner()
    data=ColabBackend(runner).environment_snapshot('runtime-01','custom','wsl','paper-training')
    assert data['path']==str(tmp_path/'projects/paper-training/requirements.txt')
    assert Path(data['path']).read_text()=='torch==2.5.0\n'
    assert not any(args[0]=='upload' for args,_,_ in runner.calls)
    ColabBackend(runner).environment_restore('runtime-01','custom','wsl','paper-training')
    assert any(args[0]=='install' for args,_,_ in runner.calls)


def test_unmounted_drive_creates_no_wsl_copy(tmp_path,monkeypatch):
    monkeypatch.setattr(Path,'home',classmethod(lambda cls:tmp_path))
    runner=FakeRunner(mounted=False)
    with pytest.raises(CliError,match='网盘未挂载'):
        ColabBackend(runner).environment_snapshot('s1','custom',project='abc')
    assert not (tmp_path/'projects').exists()


@pytest.mark.parametrize('bad',['..','../escape','/tmp/a','.ssh','project name','','abc\\def'])
def test_reject_project_traversal(bad):
    with pytest.raises(ValueError):validate_project_name(bad)


def test_bootstrap_uses_project_on_cloud_without_local_copy():
    runner=FakeRunner()
    b=ColabBackend(runner)
    b.environment_bootstrap('current','',source='drive',drive_mode='custom',project='existing-project')
    src=next(stdin for args,stdin,_ in runner.calls if args[0]=='exec')
    assert '/content/mydrive/ColabProjects/existing-project/scripts/bootstrap.py' in src
    compile(src,'remote.py','exec')


def test_old_cloud_snapshot_readable_without_writing_to_legacy():
    runner=FakeRunner(fallback=True)
    ColabBackend(runner).environment_restore('training','custom','drive')
    downloads=[a[-2] for a,_,_ in runner.calls if a[0]=='download']
    assert downloads==['content/mydrive/ColabProjects/training/requirements.txt','content/mydrive/ColabProjects/training/requirement.txt','content/mydrive/ColabProjects/training/env/requirements.lock','content/mydrive/ColabControl/snapshots/training/requirements.txt']
    assert any(a[0]=='install' for a,_,_ in runner.calls)


def test_frontend_project_binding_in_save_and_restore():
    p=Path(__file__).resolve().parents[1]/'src/colab_control/web/app.js'
    s=p.read_text()
    assert 'projectBinding' in s and 'rememberProject' in s
    assert "{...d,storage,project" in s and "{...d,source,project}" in s
    assert 'ColabProjects/' in s and "data-scriptsource=\"drive\" aria-pressed=\"true\"" in s
