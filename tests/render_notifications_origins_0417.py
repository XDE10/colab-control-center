"""Chromium visual regression for quiet notifications and local Colab origins.
Only simulated sessions; no use of user account or WSL credentials.
"""
from pathlib import Path
import base64
import re
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
web = root / 'src/colab_control/web'
out = root / 'previews'
out.mkdir(exist_ok=True)
markup = (web / 'index.html').read_text().replace('__COLAB_TOKEN__', 'offline-token')
markup = re.sub(r'<script[^>]+src="/[^>]+></script>', '', markup)
markup = re.sub(r'<link[^>]+href="/app.css"[^>]*>', '', markup)
mock = r'''(() => {
  const values={};
  Object.defineProperty(window,'localStorage',{configurable:true,value:{getItem(k){return values[k]||null},setItem(k,v){values[k]=String(v)},removeItem(k){delete values[k]}}});
  const common={hardware:'T4',shape:'STANDARD',variant:'GPU',status:'IDLE',manageable:true};
  window.__mockSessions=[
    {...common,name:'training-g4',endpoint:'vm-01',hardware:'G4',origin:'dashboard',created_at:1793971000,first_seen:1793971000,device_id:'abcd12345678aaaa'},
    {...common,name:'research-t4',endpoint:'vm-02',origin:'wsl_cli',created_at:1793971800,first_seen:1793971800,device_id:'abcd12345678aaaa'},
    {...common,name:'external-check',endpoint:'vm-03',origin:'unknown',first_seen:1793972900}
  ];
  window.__failFiles=false;
  window.fetch=async function(input,options={}) {
    const url=new URL(String(input),'http://mock.invalid'), p=url.pathname;
    let data={};let code=200;
    if(p==='/api/bootstrap') data={demo:true,version:'0.4.19',cli_available:true,font_installed:true,wsl_project:'/home/demo/projects'};
    else if(p==='/api/overview') data={sessions:window.__mockSessions,usage:{balance:378.2,rate_hourly:1.6,allocations:window.__mockSessions.length},errors:{}};
    else if(p==='/api/jobs') data={jobs:[{id:'old-failure',operation:'/api/sessions/new',state:'failed',message:'OLD FAILURE',finished_at:1793970000}]};
    else if(p==='/api/local/files') {if(window.__failFiles){code=503;data={error:'本地目录暂不可用'}} else data={root:'/home/demo/projects',path:'/home/demo/projects',files:[{name:'my-ai-project',is_dir:true}]};}
    else if(p==='/api/files') {if(window.__failFiles){code=503;data={error:'远端目录暂不可用'}} else data={path:'/content',files:[{name:'mydrive',is_dir:true}]};}
    else if(p==='/api/metrics') data={skipped:true};
    else if(p==='/api/drive/watch') data={text:'disabled'};
    else if(p==='/api/log') data={text:''};
    else if(p==='/api/history/backup-status') data={enabled:false,supported:false};
    else if(p==='/api/history') data={rows:[],total:0,page:0,pages:1,period:'day'};
    return new Response(JSON.stringify(data),{status:code,headers:{'Content-Type':'application/json'}});
  };
})();'''

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-web-security'])
    page = browser.new_page(viewport={'width':1440,'height':850},device_scale_factor=1)
    errs=[]
    page.on('pageerror',lambda e:errs.append(str(e)))
    page.set_content(markup,wait_until='domcontentloaded')
    page.add_style_tag(content=(web / 'app.css').read_text())
    page.add_script_tag(content=mock)
    page.add_script_tag(content=(web / 'i18n.js').read_text())
    page.add_script_tag(content=(web / 'app.js').read_text())
    logo='data:image/svg+xml;base64,'+base64.b64encode((web/'colab-logo.svg').read_bytes()).decode()
    page.evaluate('(logo)=>document.querySelector(".brand-mark img").src=logo',logo)
    page.wait_for_timeout(650)
    assert page.locator('#task-region .task-card').count()==0,'stale failure must not appear'
    page.locator('[data-page="sessions"]').click()
    page.wait_for_timeout(170)
    assert page.locator('.title-row h1').inner_text()=='会话'
    assert page.locator('.title-row .session-origin-guide').count()==0
    assert page.get_by_text('本控制台创建').count()==1
    assert page.get_by_text('本机 CLI 记录').count()==1
    assert page.get_by_text('来源未核实').count()==1
    assert page.locator('.toast').count()==0
    assert 'session_created' in page.locator('.session-origin').nth(1).get_attribute('title')
    page.screenshot(path=str(out/'07-session-origin-labels.png'),full_page=True)

    # No-session state, including repeated automatic refresh and old failures.
    page.evaluate('window.__mockSessions=[]')
    for _ in range(3): page.evaluate('refresh()')
    page.wait_for_timeout(350)
    assert page.locator('.session-line.selectable-session').count()==0
    assert page.locator('[data-action="open-wsl"]').count()==1
    assert page.locator('#toast-region .toast').count()==0
    assert page.locator('#task-region .task-card').count()==0
    page.screenshot(path=str(out/'08-empty-sessions-no-toasts.png'),full_page=True)

    # Simulated repeated file read failures: in-pane notice, no popup.
    page.evaluate('window.__mockSessions=[{name:"research-t4",endpoint:"vm-02",hardware:"T4",shape:"STANDARD",variant:"GPU",status:"IDLE",manageable:true,origin:"wsl_cli",created_at:1793971800,device_id:"abcd12345678aaaa"}]; window.__failFiles=true;')
    page.evaluate('refresh()')
    page.wait_for_timeout(240)
    page.locator('[data-page="files"]').click()
    page.wait_for_timeout(280)
    assert page.locator('.inline-file-error').count()==2
    assert page.locator('#toast-region .toast').count()==0
    page.evaluate('Promise.all([loadFiles(),loadLocalFiles(),loadFiles()])')
    page.wait_for_timeout(140)
    assert page.locator('#toast-region .toast').count()==0
    page.screenshot(path=str(out/'09-file-fail-inline-no-toast.png'),full_page=True)
    assert not errs,errs
    browser.close()
print('PASS chromium provenance badges, old-failure quiet startup, empty session & repeated file failure without toast')
