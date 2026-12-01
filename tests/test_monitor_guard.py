"""Training guard must fail closed, independent of UI state."""
import time
from dataclasses import replace
import pytest
from colab_control.backend import CliError, ColabBackend
from colab_control.models import RemoteMetrics, Session
from colab_control.monitor_gate import MonitorReadDeferred, MonitorReadGate, validate_monitor_sample


def sample(**changes):
    obj = RemoteMetrics(gpu_name='NVIDIA Tesla T4', gpu_percent=23,
                        vram_used_mib=512, vram_total_mib=15360,
                        cpu_percent=10, ram_used_gib=2, ram_total_gib=12,
                        disk_used_gib=4, disk_total_gib=80)
    return replace(obj, **changes)


def test_monitor_sample_requires_fresh_gpu_ram_disk():
    validate_monitor_sample(sample(), time.time()-1, 'T4')
    with pytest.raises(CliError, match='过期'):
        validate_monitor_sample(sample(), time.time()-30, 'T4')
    with pytest.raises(CliError, match='RAM'):
        validate_monitor_sample(sample(ram_total_gib=None), time.time(), 'T4')
    with pytest.raises(CliError, match='GPU'):
        validate_monitor_sample(sample(gpu_percent=None), time.time(), 'T4')
    with pytest.raises(CliError, match='剩余显存'):
        validate_monitor_sample(sample(vram_used_mib=15200), time.time(), 'T4')


def test_cpu_does_not_require_gpu_but_requires_system_metrics():
    validate_monitor_sample(sample(gpu_name=None, gpu_percent=None,vram_total_mib=None),time.time(),'CPU')


def test_two_distinct_samples_required(monkeypatch):
    from colab_control import backend as mod
    monkeypatch.setattr(mod.time if hasattr(mod, 'time') else time, 'sleep', lambda s: None)
    b=ColabBackend()
    now=time.time()
    seq=iter([(sample(),now-2),(sample(),now-1)])
    monkeypatch.setattr(b,'monitor_read',lambda name: next(seq))
    assert b.monitor_preflight('test','T4')['samples']==2


def test_no_agent_bootstrap_while_busy(monkeypatch):
    b=ColabBackend()
    monkeypatch.setattr(b,'monitor_read',lambda name: (_ for _ in ()).throw(CliError('missing')))
    monkeypatch.setattr(b,'status',lambda name: Session(name,'endpoint','T4','Standard','GPU','BUSY (train)'))
    called=[]
    monkeypatch.setattr(b,'monitor_start',lambda name: called.append(name))
    with pytest.raises(CliError,match='内核正忙'):
        b.monitor_preflight('test','T4')
    assert called==[]


def test_does_not_start_training_if_telemetry_invalid(monkeypatch):
    b=ColabBackend()
    monkeypatch.setattr(b,'monitor_read',lambda name: (sample(vram_used_mib=15330),time.time()))
    called=[]
    monkeypatch.setattr(b,'monitor_start',lambda name: called.append(name))
    with pytest.raises(CliError,match='剩余显存'):
        b.monitor_preflight('test','T4')
    assert not called


def test_tpu_is_fail_closed():
    with pytest.raises(CliError,match='TPU'):
        ColabBackend().monitor_preflight('name','TPU')


def test_wsgi_training_and_execution_routes_gate_before_run():
    from colab_control import server
    import inspect
    source=inspect.getsource(server.build_handler)
    assert "elif path == '/api/train/launch':" in source
    assert "backend.monitor_preflight(s.name, s.hardware)" in source
    # The browser must NOT perform the final gate twice: the launched CLI
    # performs the authoritative check in the same process as the training.
    assert source.count('backend.monitor_preflight(s.name, s.hardware)') == 2
    from colab_control import __main__
    command_source=inspect.getsource(__main__.main)
    assert 'backend.monitor_preflight(session.name, session.hardware)' in command_source
    assert 'args.expected_vm' in command_source


def test_train_uses_no_shell(monkeypatch,tmp_path):
    from colab_control.workspace import open_wsl_training
    import colab_control.workspace as workspace
    monkeypatch.setattr(workspace,'project_root', lambda: tmp_path)
    monkeypatch.setattr(workspace.shutil,'which',lambda name:None)
    script=tmp_path/'train.py';script.write_text('print(1)')
    result=open_wsl_training('a',str(script))
    assert not result['opened']
    assert result['command'].startswith('colab-monitor train -s a -f ')


def test_monitor_reads_serialize_per_runtime_without_blocking_others():
    gate = MonitorReadGate()
    with gate.attempt(('session-a', 'vm-1'), now=0):
        with pytest.raises(MonitorReadDeferred, match='正在读取'):
            with gate.attempt(('session-a', 'vm-1'), now=0):
                pass
        with gate.attempt(('session-b', 'vm-2'), now=0):
            pass


def test_monitor_failures_back_off_and_success_resets_delay():
    gate = MonitorReadGate(initial_delay=5, max_delay=60)
    with pytest.raises(CliError):
        with gate.attempt(('session', 'vm'), now=10):
            raise CliError('oversized sample')
    with pytest.raises(MonitorReadDeferred, match='1 秒后'):
        with gate.attempt(('session', 'vm'), now=14):
            pass
    with pytest.raises(CliError):
        with gate.attempt(('session', 'vm'), now=15):
            raise CliError('still malformed')
    with pytest.raises(MonitorReadDeferred, match='1 秒后'):
        with gate.attempt(('session', 'vm'), now=24):
            pass
    with gate.attempt(('session', 'vm'), now=25):
        pass
    with pytest.raises(CliError):
        with gate.attempt(('session', 'vm'), now=30):
            raise CliError('new failure series')
    with gate.attempt(('session', 'vm'), now=35):
        pass
