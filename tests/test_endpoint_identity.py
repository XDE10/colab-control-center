"""Regression for stale-runtime identity when HTTP `endpoint` is omitted."""
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import pytest

from colab_control.server import build_handler
from colab_control.models import Session, Usage
from colab_control.session_origins import SessionOrigins
from auth_helpers import auth_headers, pair_server

class RemoteStub:
    def __init__(self):
        self.calls=[]
    def sessions(self):
        return [Session('training','vm-new','T4','Standard','GPU','IDLE')]
    def status(self,name):
        return self.sessions()[0]
    def usage(self):
        return Usage(100,0,1)
    def stop(self,name):
        self.calls.append(('stop',name))
    def restart_kernel(self,name):
        self.calls.append(('restart',name))
    def remove(self,name,path):
        self.calls.append(('remove',name,path))
    def log(self,name,count):
        self.calls.append(('log',name))
        return 'recent'

@pytest.fixture
def mock_http(tmp_path):
    backend=RemoteStub()
    server=ThreadingHTTPServer(('127.0.0.1',0),build_handler(
        backend,'csrf',origins=SessionOrigins(tmp_path/'origins.json',tmp_path/'history')))
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    root='http://127.0.0.1:'+str(server.server_port)
    pair_server(root,'csrf')
    yield root,backend
    server.shutdown();server.server_close();worker.join(2)

def send(base,method,path,data=None):
    req=Request(base+path,method=method,data=json.dumps(data).encode() if data is not None else None,
                headers=auth_headers(base,{'Content-Type':'application/json'}))
    try:
        with urlopen(req,timeout=3) as r:return r.status,json.load(r)
    except HTTPError as e:return e.code,json.load(e)

@pytest.mark.parametrize('path,body',[
    ('/api/sessions/stop',{'session':'training'}),
    ('/api/sessions/restart',{'session':'training'}),
    ('/api/files/delete',{'session':'training','path':'/content/checkpoint.pt'}),
    ('/api/sessions/stop',{'session':'training','endpoint':''}),
    ('/api/sessions/stop',{'session':'training','endpoint':'vm-old'}),
    ('/api/sessions/stop',{'session':'training','endpoint':None}),
])
def test_remote_write_rejects_missing_or_stale_endpoint(mock_http,path,body):
    base,backend=mock_http
    code,response=send(base,'POST',path,body)
    assert code==400, response
    assert not backend.calls

@pytest.mark.parametrize('path',[
    '/api/log?session=training',
    '/api/log?session=training&endpoint=',
    '/api/log?session=training&endpoint=vm-old',
    '/api/files?session=training&path=/content',
])
def test_remote_read_rejects_missing_or_stale_endpoint(mock_http,path):
    base,backend=mock_http
    code,response=send(base,'GET',path)
    assert code==400,response
    assert not backend.calls

def test_valid_endpoint_still_works(mock_http):
    base,backend=mock_http
    code,result=send(base,'GET','/api/log?session=training&endpoint=vm-new')
    assert code==200 and result['text']=='recent'
    code,result=send(base,'POST','/api/sessions/restart',{'session':'training','endpoint':'vm-new'})
    assert code==200 and result['ok']
    assert backend.calls==[('log','training'),('restart','training')]
