from http.server import ThreadingHTTPServer
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from pathlib import Path
import json,tempfile,threading
from colab_control.server import build_handler
from colab_control.models import Session,Usage
from colab_control.session_origins import SessionOrigins

class Fake:
  def __init__(self):self.stop_calls=[];self.restart_calls=[];self.delete_calls=[]
  def sessions(self):return [Session('same-name','vm-NEW','CPU','Standard','CPU','IDLE')]
  def status(self,name):return self.sessions()[0]
  def usage(self):return Usage(100,0,1)
  def stop(self,name):self.stop_calls.append(name)
  def restart_kernel(self,name):self.restart_calls.append(name)
  def remove(self,name,path):self.delete_calls.append((name,path))
  def version(self):return 'fake'

with tempfile.TemporaryDirectory() as d:
  fake=Fake()
  s=ThreadingHTTPServer(('127.0.0.1',0), build_handler(fake,'csrf', origins=SessionOrigins(Path(d)/'origin.json',Path(d)/'history')))
  t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
  root='http://127.0.0.1:%d'%s.server_port
  pair=Request(root+'/api/auth/pair',data=b'{"pairing_token":"csrf"}',method='POST',headers={'Content-Type':'application/json'})
  with urlopen(pair) as response:
    paired=json.load(response);cookie=response.headers['Set-Cookie'].split(';',1)[0]
  auth={'Cookie':cookie,'X-Colab-Client':paired['client_token'],'X-Colab-CSRF':paired['csrf_token']}
  def post(api,body):
    req=Request(root+api,data=json.dumps(body).encode(),method='POST',headers={**auth,'Content-Type':'application/json'})
    try:
      with urlopen(req) as r:return r.status,json.load(r)
    except HTTPError as e:return e.code,json.load(e)
  cases={
    'stop_missing_endpoint':post('/api/sessions/stop',{'session':'same-name'}),
    'restart_missing_endpoint':post('/api/sessions/restart',{'session':'same-name'}),
    'delete_missing_endpoint':post('/api/files/delete',{'session':'same-name','path':'/content/example.txt'}),
    'stop_wrong_endpoint':post('/api/sessions/stop',{'session':'same-name','endpoint':'vm-OLD'}),
  }
  print(json.dumps({'results':cases,'backend_calls':{'stop':fake.stop_calls,'restart':fake.restart_calls,'delete':fake.delete_calls}},indent=2,ensure_ascii=False))
  s.shutdown();s.server_close();t.join(3)
