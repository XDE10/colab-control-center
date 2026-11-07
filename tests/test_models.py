import json
import pytest
from colab_control.models import (parse_usage, parse_sessions, parse_files,
                                  parse_probe, normalize_remote_path, join_remote)


def test_usage_actual_official_format():
    u = parse_usage("Current balance: 172.40 compute units\nUsage rate: 2.11/hr\nActive assignments: 1")
    assert u.balance == 172.4
    assert u.rate_hourly == 2.11
    assert u.allocations == 1
    assert u.runway_hours == pytest.approx(172.4 / 2.11)


def test_missing_usage_is_not_invented():
    u = parse_usage("[colab] Warning: could not load usage")
    assert u.balance is None and u.rate_hourly is None and u.allocations is None
    assert u.runway_hours is None


def test_zero_burn_rate_no_false_runway():
    u = parse_usage("Current balance: 25 compute units\nUsage rate: 0/hr\nActive assignments: 0")
    assert u.runway_hours is None


def test_session_lines_match_official():
    s = parse_sessions("[train] endpoint-a | Hardware: T4 | Shape: Standard | Variant: GPU\n"
                       "[other] endpoint-b | Hardware: CPU | Shape: High RAM | Variant: DEFAULT | Status: BUSY (exec)\n")
    assert len(s) == 2
    assert s[0].name == "train" and s[0].hardware == "T4"
    assert s[1].status == "BUSY (exec)"


def test_orphaned_assignment_not_manageable():
    assert not parse_sessions("[?] abcd | Hardware: H100 | Shape: Standard | Variant: GPU")[0].manageable


def test_files_dirs_first():
    f = parse_files("model.pt\nsamples/\ntrain.py\ndrive/\n")
    assert [x.name for x in f] == ["drive", "samples", "model.pt", "train.py"]
    assert f[0].is_dir


def test_files_skip_server_error_text():
    assert parse_files("[colab] Error: permission denied") == []


@pytest.mark.parametrize("bad", ["/tmp/a", "/content/../secrets", "content/./file", "/content/a/../../b", "\\content", "\x00"])
def test_path_guard(bad):
    with pytest.raises(ValueError):
        normalize_remote_path(bad)


def test_good_paths():
    assert normalize_remote_path("/content/drive/MyDrive") == "content/drive/MyDrive"
    assert join_remote("/content", "a.py") == "/content/a.py"
    with pytest.raises(ValueError):
        join_remote("/content", "../etc")


def test_probe_valid():
    data = {"gpu_name": "Tesla T4", "gpu_percent": 35.0, "drive_mounted": True}
    metrics = parse_probe("[colab] running...\nCOLAB_MONITOR_JSON:" + json.dumps(data))
    assert metrics.gpu_percent == 35.0
    assert metrics.drive_mounted is True


def test_probe_malformed_is_not_defaulted():
    with pytest.raises(ValueError):
        parse_probe("COLAB_MONITOR_JSON:garbage")


def test_empty_sessions_server_message_is_not_a_session():
    # Regression: old parser treated the `[colab]` log prefix as session name.
    output = "[colab] No active sessions found on server.\n"
    assert parse_sessions(output) == []


def test_empty_sessions_status_message_is_not_a_session():
    assert parse_sessions("[colab] No active sessions.\n") == []


def test_log_lines_do_not_create_fake_sessions():
    output = ("[colab] No active sessions found on server.\n"
              "[colab] syncing...\n"
              "[training] vm-1 | Hardware: G4 | Shape: Standard | Variant: GPU\n")
    sessions = parse_sessions(output)
    assert [s.name for s in sessions] == ["training"]


def test_session_can_legitimately_be_named_colab():
    output = "[colab] vm-2 | Hardware: T4 | Shape: Standard | Variant: GPU\n"
    sessions = parse_sessions(output)
    assert len(sessions) == 1
    assert sessions[0].name == "colab"


def test_runtime_identity_uses_name_and_endpoint():
    from colab_control.models import Session, runtime_identity
    old = [Session("training", "vm-old", "T4", "Standard", "GPU")]
    new = [Session("training", "vm-new", "T4", "Standard", "GPU")]
    assert runtime_identity(old, "training") == ("training", "vm-old")
    assert runtime_identity(new, "training") == ("training", "vm-new")
    assert runtime_identity(new, "training") != runtime_identity(old, "training")

def test_runtime_identity_rejects_orphans_and_missing():
    from colab_control.models import Session, runtime_identity
    sessions = [Session("?", "vm-orphan", "T4", "Standard", "GPU")]
    assert runtime_identity(sessions, "?") is None
    assert runtime_identity(sessions, None) is None
    assert runtime_identity(sessions, "unseen") is None
