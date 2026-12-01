"""No browser/socket lifetime dependency for accepted long-running commands."""
from __future__ import annotations
import hashlib
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from colab_control.background_jobs import TaskCenter, JobError
from colab_control.models import Session, Usage
from colab_control.server import build_handler
from auth_helpers import auth_headers, pair_server
from colab_control import workspace


class WaitingBackend:
    def __init__(self):
        self.started=threading.Event()
        self.release=threading.Event()
        self.restores=0
        self.stops=[]
        self.preflights=0
    def sessions(self):
        return [Session('alpha','VM-1','T4','Standard','GPU','IDLE'),
                Session('beta','VM-2','T4','Standard','GPU','IDLE')]
    def status(self, name):
        return next((s for s in self.sessions() if s.name==name),None)
    def environment_restore(self,*a,**kw):
        self.started.set()
        assert self.release.wait(8)
        self.restores += 1
    def stop(self,name):self.stops.append(name)
    def usage(self):return Usage(100,1,2)
    def monitor_preflight(self,*args):
        self.preflights+=1
        raise AssertionError('The HTTP endpoint must not preflight a second time')


@pytest.fixture
def service(monkeypatch,tmp_path):
    projects=tmp_path/'projects';projects.mkdir();(projects/'project').mkdir()
    monkeypatch.setattr(workspace,'project_root',lambda:projects)
    backend=WaitingBackend()
    srv=ThreadingHTTPServer(('127.0.0.1',0),build_handler(backend,'csrf'))
    thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
    root=f'http://127.0.0.1:{srv.server_port}'
    pair_server(root,'csrf')
    yield root,backend,projects
    backend.release.set()
    srv.shutdown();srv.server_close();thread.join(2)


def post(url, path, payload):
    req=Request(url+path,data=json.dumps(payload).encode(),
       headers=auth_headers(url,{'Content-Type':'application/json'}),method='POST')
    with urlopen(req,timeout=3) as response:return json.load(response)


def get(url,path):
    request=Request(url+path,headers=auth_headers(url))
    with urlopen(request,timeout=3) as response:return json.load(response)


def test_detached_restore_survives_original_http_request_and_remains_observable(service):
    url, backend, projects=service
    accepted=post(url,'/api/jobs/start',{'operation':'/api/environment/restore',
        'payload':{'session':'alpha','endpoint':'VM-1','source':'wsl','project':'project'}})
    task_id=accepted['job']['id']
    assert len(task_id)==32
    assert backend.started.wait(2)
    # The original request is already finished, and no browser connection is open.
    assert get(url,'/api/jobs?id='+task_id)['job']['state']=='running'
    # Other sessions, local actions and status are not blocked by a restore.
    assert post(url,'/api/sessions/stop',{'session':'beta','endpoint':'VM-2'})['ok']
    assert post(url,'/api/files/folder',{'side':'local','directory':str(projects/'project'),'name':'safe'})['ok']
    assert get(url,'/api/overview')['sessions'][0]['name']=='alpha'
    backend.release.set()
    for _ in range(40):
        detail=get(url,'/api/jobs?id='+task_id)['job']
        if detail['state']!='running':break
        time.sleep(.04)
    assert detail['state']=='done',detail
    assert backend.restores==1
    assert get(url,'/api/jobs')['jobs'][0]['id']==task_id


def test_invalid_jobs_fail_without_acting_and_whitelist_is_server_side(service):
    url,backend,_=service
    with pytest.raises(HTTPError) as err:
        post(url,'/api/jobs/start',{'operation':'/api/sessions/stop','payload':{'session':'alpha'}})
    assert err.value.code==400
    task=post(url,'/api/jobs/start',{'operation':'/api/sessions/rebuild',
        'payload':{'session':'alpha','endpoint':'VM-1','ack':'wrong','saved':False,'accelerator':'T4'}})['job']
    for _ in range(40):
        status=get(url,'/api/jobs?id='+task['id'])['job']
        if status['state'] in ('done','failed'):break
        time.sleep(.04)
    assert status['state']=='failed'
    assert backend.stops==[]
    assert '确认' in status['message']


def test_launch_training_only_checks_current_vm_and_terminal_owns_monitor_gate(service,monkeypatch):
    url,backend,projects=service
    script=projects/'project'/'train.py';script.write_text('print(123)')
    import colab_control.workspace as mod
    monkeypatch.setattr(mod.shutil,'which',lambda binary:None if binary=='wt.exe' else '/usr/bin/'+binary)
    result=post(url,'/api/train/launch',{'session':'alpha','endpoint':'VM-1','file':str(script)})
    assert not result['opened']
    assert backend.preflights==0
    assert hashlib.sha256(b'VM-1').hexdigest() in result['command']
    assert '--expected-vm' in result['command']


def test_task_center_limits_and_records_errors():
    center=TaskCenter(max_running=1)
    hold=threading.Event();started=threading.Event()
    def slow():
        started.set(); assert hold.wait(2);return {'message':'ready'}
    job=center.submit('slow',slow)
    assert started.wait(1)
    with pytest.raises(JobError):center.submit('second',lambda:{})
    hold.set()
    for _ in range(50):
        if center.get(job['id'])['state']=='done':break
        time.sleep(.01)
    assert center.get(job['id'])['state']=='done'
    failure=center.submit('bad',lambda:1/0)
    for _ in range(50):
        if center.get(failure['id'])['state']=='failed':break
        time.sleep(.01)
    assert center.get(failure['id'])['state']=='failed'
    assert 'division' in center.get(failure['id'])['message']
