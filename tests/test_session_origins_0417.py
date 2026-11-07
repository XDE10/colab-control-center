import json
from datetime import datetime, timezone
from pathlib import Path
from colab_control.models import Session

from colab_control.session_origins import SessionOrigins


def session(name='alpha', endpoint='vm-a'):
    return Session(name=name, endpoint=endpoint, hardware='T4', status='IDLE')


def history(root, name, events):
    root.mkdir(parents=True, exist_ok=True)
    (root/f'{name}.jsonl').write_text('\n'.join(json.dumps(e) for e in events) + '\n')


def created(endpoint):
    return {'timestamp': datetime.now(timezone.utc).isoformat(), 'event_type': 'session_created', 'endpoint': endpoint,
            'variant': 'GPU', 'accelerator': 'T4'}


def test_wsl_cli_history_marks_matching_vm(tmp_path):
    h = tmp_path/'history'
    history(h,'alpha',[created('vm-a')])
    db = SessionOrigins(tmp_path/'journal.json', h)
    info = db.annotate([session()])[0]
    assert info['origin'] == 'wsl_cli'
    assert info['created_at'] is not None
    assert len(info['device_id']) == 16
    disk = (tmp_path/'journal.json').read_text()
    assert 'vm-a' not in disk and 'token' not in disk
    assert SessionOrigins(tmp_path/'journal.json', h).annotate([session()])[0]['origin'] == 'wsl_cli'


def test_renamed_recreated_vm_does_not_inherit_origin(tmp_path):
    h=tmp_path/'history'
    history(h,'alpha',[created('vm-previous')])
    db = SessionOrigins(tmp_path/'journal.json', h)
    assert db.annotate([session(endpoint='vm-previous')])[0]['origin'] == 'wsl_cli'
    assert db.annotate([session(endpoint='vm-new')])[0]['origin'] == 'unknown'
    history(h,'alpha',[created('vm-previous'),created('vm-new')])
    assert db.annotate([session(endpoint='vm-new')])[0]['origin'] == 'wsl_cli'


def test_dashboard_priority_and_unknown(tmp_path):
    db=SessionOrigins(tmp_path/'journal.json',tmp_path/'history')
    assert db.annotate([session()])[0]['origin'] == 'unknown'
    db.mark_created(session())
    assert db.annotate([session()])[0]['origin'] == 'dashboard'
    assert db.annotate([session(endpoint='another-vm')])[0]['origin'] == 'unknown'
    assert db.annotate([session(name='?')])[0]['origin'] == 'unknown'


def test_cli_history_does_not_infer_other_device(tmp_path):
    h=tmp_path/'history'
    history(h,'alpha',[{'timestamp':datetime.now(timezone.utc).isoformat(),
                        'event_type':'execution','endpoint':'vm-a'},
                       created('other')])
    db=SessionOrigins(tmp_path/'journal.json',h)
    assert db.annotate([session()])[0]['origin']=='unknown'


def test_unsafe_log_filename_or_symlink_does_not_get_read(tmp_path):
    h=tmp_path/'history';h.mkdir()
    private=tmp_path/'elsewhere.jsonl';private.write_text(json.dumps(created('vm-a')))
    (h/'alpha.jsonl').symlink_to(private)
    db=SessionOrigins(tmp_path/'journal.json',h)
    assert db.annotate([session()])[0]['origin']=='unknown'
    assert db.annotate([session('../alpha')])[0]['origin']=='unknown'
