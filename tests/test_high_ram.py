"""Memory shape flags, safety validation, and UI regression tests."""
import pytest
from pathlib import Path
from colab_control.backend import ColabBackend, CommandResult, CliError
from colab_control.hardware import cli_accelerator_args, FIXED_MEMORY_ACCELERATORS

ROOT=Path(__file__).resolve().parents[1]

class FakeRunner:
    def __init__(self, status='IDLE'):
        self.calls=[];self.state=status
    def run(self, args, *, stdin=None, timeout=25):
        self.calls.append(list(args))
        if args[0]=='status':
            return CommandResult(f'[train] e1 | Hardware: T4 | Shape: High RAM | Variant: GPU | Status: {self.state}')
        return CommandResult('ok')

@pytest.mark.parametrize('accelerator,argv',[
    ('CPU',['--high-mem']),
    ('T4',['--gpu','T4','--high-mem']),
    ('A100',['--gpu','A100','--high-mem']),
    ('G4',['--gpu','G4','--high-mem']),
    ('H100',['--gpu','H100','--high-mem']),
])
def test_high_ram_flags(accelerator,argv):
    assert cli_accelerator_args(accelerator,True)==argv
    r=FakeRunner();ColabBackend(r).new('train',accelerator,True)
    assert r.calls[-1] == ['new','-s','train',*argv]

@pytest.mark.parametrize('accelerator',sorted(FIXED_MEMORY_ACCELERATORS))
def test_fixed_memory_hardware_rejects_high_ram(accelerator):
    with pytest.raises(ValueError,match='内存规格固定'):
        cli_accelerator_args(accelerator,True)
    r=FakeRunner();b=ColabBackend(r)
    with pytest.raises(ValueError):b.new('train',accelerator,True)
    assert r.calls==[]

@pytest.mark.parametrize('value',[None,1,0,'false',{},[]])
def test_high_ram_strict_boolean(value):
    with pytest.raises(ValueError):cli_accelerator_args('T4',value)

def test_rebuild_high_ram_reaches_official_cli():
    r=FakeRunner();ColabBackend(r).rebuild('train','G4',True)
    assert ['stop','-s','train'] in r.calls
    assert ['new','-s','train','--gpu','G4','--high-mem'] in r.calls

def test_rebuild_invalid_hardware_cannot_release_old_vm():
    for hardware in ('L4','TPU:v5e1','TPU:v6e1'):
        r=FakeRunner();backend=ColabBackend(r)
        with pytest.raises(ValueError):backend.rebuild('train',hardware,True)
        assert r.calls==[]

def test_busy_runtime_never_rebuilt():
    r=FakeRunner(status='BUSY (training)')
    with pytest.raises(CliError,match='运行中'):
        ColabBackend(r).rebuild('train','T4',True)
    assert not any(cmd[0]=='stop' for cmd in r.calls)

def test_high_ram_ui_and_server_are_wired():
    web=(ROOT/'src/colab_control/web/app.js').read_text()
    server=(ROOT/'src/colab_control/server.py').read_text()
    assert 'function highRamChoice' in web
    assert 'function updateHighRamChoice' in web
    assert "updateHighRamChoice();return;" in web
    assert 'high_ram=Boolean' in web
    assert "'/api/sessions/new', {name, accelerator, high_ram}" in web
    assert 'ack,saved,accelerator,high_ram' in web
    assert 'backend.new(name, accelerator, high_ram)' in server
    assert 'backend.rebuild(s.name, accelerator, high_ram)' in server
    assert "type(high_ram) is not bool" in server


def test_cache_api_removed_and_saved_files_untouched():
    server=(ROOT/'src/colab_control/server.py').read_text()
    web=(ROOT/'src/colab_control/web/app.js').read_text()
    assert '/api/cache/setup' not in server
    assert '/api/model-cache/discover' not in server
    assert 'model-cache' not in web
