import pytest
from colab_control.hardware import GPU_OPTIONS, cli_accelerator_args, LABELS, ACCELERATORS
from colab_control.backend import ColabBackend, CommandResult, CliError

class FakeRunner:
    def __init__(self): self.calls=[]
    def run(self, args, *, stdin=None, timeout=25):
        self.calls.append(args)
        return CommandResult('ok')

def test_g4_mapped_to_pro_6000():
    assert LABELS['G4'] == 'G4'
    assert cli_accelerator_args('G4') == ['--gpu', 'G4']

def test_all_options_use_supported_official_cli_flags():
    assert len(ACCELERATORS) == len(GPU_OPTIONS)
    for _, value in GPU_OPTIONS:
        assert cli_accelerator_args(value) == ([] if value == 'CPU' else ['--tpu',value[4:]] if value.startswith('TPU:') else ['--gpu',value])

def test_invalid_gpu_rejected_without_remote_allocation():
    runner=FakeRunner()
    with pytest.raises(ValueError): ColabBackend(runner).new('test', 'PRO6000')
    assert runner.calls == []

def test_g4_actual_new_command():
    runner=FakeRunner()
    ColabBackend(runner).new('training', 'G4')
    assert runner.calls == [['new','-s','training','--gpu','G4']]

def test_mydrive_root_protected():
    with pytest.raises(CliError): ColabBackend(FakeRunner()).remove('training','/content/mydrive')

def test_probe_checks_custom_rclone_mount():
    from colab_control.probe import PROBE_CODE
    assert '/content/mydrive' in PROBE_CODE
    assert '/content/drive/MyDrive' not in PROBE_CODE


def test_hardware_picker_uses_compact_labels():
    assert [label for label, value in GPU_OPTIONS] == [
        'CPU', 'T4', 'L4', 'A100', 'G4', 'H100', 'TPU v5e1', 'TPU v6e1'
    ]
    assert all('GB' not in label and 'NVIDIA' not in label for label, _ in GPU_OPTIONS)


def test_session_label_is_short_g4():
    from colab_control.hardware import hardware_label
    assert hardware_label('G4') == 'G4'
    assert hardware_label('H100') == 'H100'
