"""Offline deterministic end-to-end API simulator for CCC v0.4.19.

Never invokes the real `colab` binary, creates a real Colab VM, or reads real auth.
Uses an in-memory imitation of official CLI stdout behind the REAL ColabBackend
and REAL local HTTP request handler. 1000 independently checked scenarios.
"""
from __future__ import annotations

import collections
import csv
import json
import random
import sys
import tempfile
import threading
import time
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from colab_control.backend import ColabBackend, CliError, CommandResult
from colab_control import __version__
from colab_control.models import Usage
from colab_control.server import build_handler
from colab_control.session_origins import SessionOrigins
from colab_control.usage_history import DailyUsageHistory

SEED = 20261106
N = 1000
randomizer = random.Random(SEED)

class CliEmulator:
    def __init__(self):
        self.lock = threading.RLock()
        self.sessions = {}
        self.endpoint_serial = 0
        self.fail_next = False
        self.actions = []
    def show(self, name, s):
        return f'[{name}] {s["endpoint"]} | Hardware: {s["hardware"]} | Shape: Standard | Variant: {"CPU" if s["hardware"]=="CPU" else "GPU"} | Status: {s["status"]}'
    def inject_reallocation(self, name):
        with self.lock:
            self.endpoint_serial += 1
            self.sessions[name]['endpoint'] = f'vm-{self.endpoint_serial:08d}'
            self.sessions[name]['status'] = 'IDLE'
            return self.sessions[name]['endpoint']
    def run(self, args, *, stdin=None, timeout=25):
        op = args[0]
        with self.lock:
            self.actions.append((op, tuple(args)))
            if op == 'sessions':
                return CommandResult('\n'.join(self.show(n,s) for n,s in self.sessions.items()) if self.sessions else '[colab] No active sessions found on server.\n')
            if op == 'status':
                n=args[args.index('-s')+1]
                return CommandResult(self.show(n,self.sessions[n]) if n in self.sessions else '[colab] Session not found.\n')
            if op == 'new':
                n=args[args.index('-s')+1]
                if self.fail_next:
                    self.fail_next=False
                    raise CliError('模拟网络错误：Colab allocation failed')
                if n in self.sessions:
                    raise CliError('模拟重复分配')
                hardware = args[args.index('--gpu')+1] if '--gpu' in args else 'CPU'
                self.endpoint_serial+=1
                self.sessions[n]={'endpoint':f'vm-{self.endpoint_serial:08d}', 'hardware':hardware,'status':'IDLE'}
                return CommandResult(f'created {n}')
            if op=='stop':
                n=args[args.index('-s')+1]
                if n not in self.sessions:raise CliError('模拟会话不存在')
                del self.sessions[n]
                return CommandResult('stopped')
            if op=='restart-kernel':
                n=args[args.index('-s')+1]
                if n not in self.sessions:raise CliError('模拟会话不存在')
                return CommandResult('restarted')
            if op=='usage':
                return CommandResult('Current balance: 1000 compute units\nUsage rate: 0/hr\nActive assignments: '+str(len(self.sessions)))
            if op=='version':
                return CommandResult('mock CLI')
            if op=='log':
                return CommandResult('mock activity')
            raise AssertionError(f'UNEXPECTED MOCK CLI COMMAND: {args!r}')

class Client:
    def __init__(self, port, pairing_token):
        self.base=f'http://127.0.0.1:{port}'
        request=Request(self.base+'/api/auth/pair',method='POST',
            data=json.dumps({'pairing_token':pairing_token}).encode(),
            headers={'Origin':self.base,'Content-Type':'application/json'})
        with urlopen(request,timeout=5) as response:
            paired=json.load(response)
            self.auth={'Cookie':response.headers['Set-Cookie'].split(';',1)[0],
                       'X-Colab-Client':paired['client_token'],
                       'X-Colab-CSRF':paired['csrf_token']}
    def call(self, method, path, data=None):
        payload=json.dumps(data).encode() if data is not None else None
        headers={'Origin':self.base,**self.auth}
        if method=='POST': headers['Content-Type']='application/json'
        req=Request(self.base+path, method=method, data=payload, headers=headers)
        try:
            with urlopen(req,timeout=5) as resp:
                return resp.status, json.load(resp)
        except HTTPError as e:
            try: body=json.load(e)
            except Exception: body={'error':'Unparseable error response'}
            return e.code,body
    def get(self, path):return self.call('GET',path)
    def post(self,path,data):return self.call('POST',path,data)

failures=[]
counts=collections.Counter()
records=[]
post_create=0
purchases=collections.Counter()

def check(ok, descr, run_num, context=None):
    if not ok:
        failures.append({'round':run_num,'problem':descr,'context':context})

def created(client,name,hardware,i):
    global post_create
    code,body=client.post('/api/sessions/new',{'name':name,'accelerator':hardware,'high_ram':False})
    if code==200 and body.get('ok'):
        purchases[hardware]+=1
        post_create+=1
    return code,body

def endpoint(emu,name):
    with emu.lock:
        return emu.sessions.get(name,{}).get('endpoint')

with tempfile.TemporaryDirectory(prefix='ccc-stress-1000-') as tempdir:
    root=Path(tempdir)
    cli=CliEmulator()
    backend=ColabBackend(cli)
    origins=SessionOrigins(root/'origin.json', root/'cli-history')
    history=DailyUsageHistory(root/'usage.sqlite')
    server=ThreadingHTTPServer(('127.0.0.1',0),build_handler(backend,'stress-test-token',origins=origins,history=history))
    worker=threading.Thread(target=server.serve_forever,daemon=True)
    worker.start()
    client=Client(server.server_port,'stress-test-token')
    # Four conditions each scenario, sampled across CPU and T4 only.
    scenario_types=(['lifecycle']*580 + ['duplicate']*90 + ['stale_vm']*90 +
                    ['busy_rebuild']*80 + ['input_reject']*70 + ['cli_failure']*50 +
                    ['two_clients']*40)
    randomizer.shuffle(scenario_types)
    start_wall=time.monotonic()
    sample_time=time.time()-1000*125
    simulated_balance=1000.0
    try:
        for i,typ in enumerate(scenario_types,1):
            name=f'stress{i:04d}'
            hardware='CPU' if randomizer.random()<.8 else 'T4'
            counts[typ]+=1
            result='ok'
            try:
                if typ=='input_reject':
                    bad_cases=[('bad/name','CPU',False),('invalid','X100',False),('valid','CPU','yes'),('','T4',False)]
                    n,h,ram=bad_cases[i%len(bad_cases)]
                    before=len(cli.sessions)
                    code,body=client.post('/api/sessions/new',{'name':n,'accelerator':h,'high_ram':ram})
                    check(code==400 and len(cli.sessions)==before,'Invalid request accepted or allocated a runtime',i,body)
                elif typ=='cli_failure':
                    cli.fail_next=True
                    code,body=created(client,name,hardware,i)
                    check(code==400 and endpoint(cli,name) is None,'Failed CLI allocation appeared successful',i,body)
                elif typ=='two_clients':
                    # One race, account-global lock prevents double allocation.
                    responses=[]
                    lock=threading.Lock()
                    def submit():
                        outcome=created(client,name,hardware,i)
                        with lock:responses.append(outcome)
                    threads=[threading.Thread(target=submit) for _ in range(2)]
                    for t in threads:t.start()
                    for t in threads:t.join(timeout=5)
                    check(len(responses)==2 and sorted(c for c,_ in responses)==[200,400],
                          'Concurrent create was not correctly serialized',i,responses)
                    ep=endpoint(cli,name)
                    if ep:
                        code,body=client.post('/api/sessions/stop',{'session':name,'endpoint':ep})
                        check(code==200,'Clean-up after racing create failed',i,body)
                else:
                    code,body=created(client,name,hardware,i)
                    check(code==200,'Valid allocation failed',i,body)
                    ep=endpoint(cli,name)
                    check(ep is not None,'Allocation did not produce VM',i,body)
                    if typ=='duplicate':
                        code,body=client.post('/api/sessions/new',{'name':name,'accelerator':hardware,'high_ram':False})
                        check(code==400 and endpoint(cli,name)==ep,'Duplicate creation not refused',i,body)
                    if typ=='stale_vm':
                        newep=cli.inject_reallocation(name)
                        code,body=client.post('/api/sessions/stop',{'session':name,'endpoint':ep})
                        check(code==400 and endpoint(cli,name)==newep,'Stale VM stop not refused',i,body)
                        ep=newep
                    if typ=='busy_rebuild':
                        cli.sessions[name]['status']='BUSY'
                        code,body=client.post('/api/sessions/rebuild',{'session':name,'endpoint':ep,'ack':name,'saved':True,'accelerator':'CPU','high_ram':False})
                        check(code==400 and endpoint(cli,name)==ep,'Busy GPU rebuild not refused',i,body)
                        cli.sessions[name]['status']='IDLE'
                    code,body=client.get('/api/overview')
                    observed=body.get('sessions',[]) if code==200 else []
                    check(code==200 and any(s['name']==name and s['endpoint']==ep for s in observed),
                          'New session absent from overview or endpoint mismatched',i,body)
                    if typ=='lifecycle' and i%7==0:
                        code,body=client.post('/api/sessions/restart',{'session':name,'endpoint':ep})
                        check(code==200,'Kernel restart failed',i,body)
                    code,body=client.post('/api/sessions/stop',{'session':name,'endpoint':ep})
                    check(code==200 and endpoint(cli,name) is None,'Normal stop failed or session remained',i,body)
                # Persistent CU usage history with synthetic values (NOT real billing).
                sample_time+=125
                simulated_balance-=randomizer.random()*.02
                history.record(sampled_at=sample_time,usage=Usage(balance=simulated_balance,rate_hourly=None,allocations=len(cli.sessions)),sessions=backend.sessions())
                if i%100==0:
                    st,rec=client.get('/api/history?period=day&page=0&size=30')
                    check(st==200 and isinstance(rec.get('rows'),list),'Daily CU history query failed',i,rec)
                    st,rec=client.get('/api/history?period=month&page=0&size=30')
                    check(st==200 and isinstance(rec.get('rows'),list),'Monthly CU history query failed',i,rec)
                    st,rec=client.get('/api/history?period=year&page=0&size=30')
                    check(st==200 and isinstance(rec.get('rows'),list),'Yearly CU history query failed',i,rec)
                if cli.sessions:check(False,'Mock sessions leaked after scenario',i,dict(cli.sessions))
            except Exception as e:
                result='exception'
                failures.append({'round':i,'problem':f'Unexpected exception {type(e).__name__}: {e}','context':None})
                with cli.lock:cli.sessions.clear()
            records.append({'round':i,'scenario':typ,'accelerator':hardware if typ!='input_reject' else 'none','result':result,'cumulative_failures':len(failures)})
    finally:
        server.shutdown(); server.server_close(); worker.join(3)
    duration=time.monotonic()-start_wall
    report= {
      'version':__version__, 'seed':SEED,'simulated_scenarios':len(records),
      'scenario_counts':dict(counts),'successful_simulated_creations':post_create,
      'creation_hardware':dict(purchases),'cli_calls':len(cli.actions),
      'elapsed_seconds':round(duration,3),'failures':failures,
      'actual_colab_creations':0,'actual_cu_spent':0,
      'test_method':'Local threaded HTTP server + production ColabBackend + stateful simulated CLI runner + ephemeral SQLite usage history'
    }
    out=Path(sys.argv[1]) if len(sys.argv)>1 else Path('stress_results.json')
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out.parent/'stress_cases.csv').open('w',newline='',encoding='utf-8') as f:
        wr=csv.DictWriter(f,fieldnames=records[0].keys());wr.writeheader();wr.writerows(records)
    print(json.dumps({k:v for k,v in report.items() if k not in {'failures'}},indent=2,ensure_ascii=False))
    if failures:
        print('FIRST FAILURES',json.dumps(failures[:12],ensure_ascii=False,indent=2))
        sys.exit(1)
