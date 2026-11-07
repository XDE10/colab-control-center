"""Real UI screenshots and critical interaction checks; all values synthetic."""
from pathlib import Path
import base64, re, json
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
web=root/'src/colab_control/web'
out=root/'previews'
out.mkdir(exist_ok=True)
index=(web/'index.html').read_text().replace('__COLAB_TOKEN__','browser-test-csrf')
index=re.sub(r'<script[^>]+src="/[^>]+></script>','',index)
index=re.sub(r'<link[^>]+href="/app.css"[^>]*>','',index)
mock=r'''(() => {
const vars={};
Object.defineProperty(window,'localStorage',{configurable:true,value:{getItem(k){return vars[k]||null;},setItem(k,v){vars[k]=String(v)},removeItem(k){delete vars[k]}}});
window.__requests=[];
let simulateConflict=false;
window.__setConflict=v=>simulateConflict=v;
window.fetch=async function(request,options={}) {
 const url=new URL(String(request),'http://demo.invalid'),p=url.pathname,q=url.searchParams;
 const now=Date.now()/1000;let d={},status=200;
 if(p==='/api/bootstrap')d={demo:false,version:'0.4.12',font_installed:true,cli_available:true,wsl_project:'/home/demo/projects/my-ai-project',saved_settings:{driveMode:'custom'}};
 else if(p==='/api/overview')d={sessions:[
   {name:'research-g4',endpoint:'demo-g4',hardware:'G4',shape:'Standard',variant:'GPU',status:'IDLE',manageable:true},
   {name:'data-t4',endpoint:'demo-t4',hardware:'T4',shape:'Standard',variant:'GPU',status:'IDLE',manageable:true}],
   usage:{balance:2490.99,rate_hourly:14.60,allocations:2},errors:{}};
 else if(p==='/api/metrics')d={source:'demo',endpoint:q.get('endpoint'),session:q.get('session'),sampled_at:now,
  metrics:{gpu_name:'NVIDIA RTX PRO 6000',gpu_percent:63,vram_used_mib:28364.8,vram_total_mib:98304,
  cpu_percent:31,ram_used_gib:21.2,ram_total_gib:83.5,disk_used_gib:18,disk_total_gib:112,gpu_temp_c:63}};
 else if(p==='/api/local/files'){
  const dir=q.get('path')||'/home/demo/projects';
  const atProject=dir.includes('my-ai-project');
  d={root:'/home/demo/projects',path:dir,files:atProject?
  [{name:'configs',is_dir:true},{name:'src',is_dir:true},{name:'train.py',is_dir:false},{name:'requirements.txt',is_dir:false}]:
  [{name:'my-ai-project',is_dir:true},{name:'inference',is_dir:true},{name:'tests',is_dir:true}]};
 } else if(p==='/api/files')d={path:q.get('path')||'/content',endpoint:'demo-g4',files:
  [{name:'mydrive',is_dir:true},{name:'datasets',is_dir:true},{name:'checkpoints',is_dir:true},{name:'train.py',is_dir:false},{name:'output.log',is_dir:false},{name:'model.safetensors',is_dir:false}]};
 else if(p==='/api/log')d={text:'[2026-11-06 08:31:20] SESSION: research-g4 ready\n[2026-11-06 08:31:23] GPU: G4 allocated\n[2026-11-06 08:31:27] DRIVE: /content/mydrive mounted\n[2026-11-06 08:31:35] MONITOR: ready\n[2026-11-06 08:31:41] PYTHON: checkpoint saved'};
 else if(p==='/api/drive/watch')d={text:'running'};
 else if(p==='/api/preferences')d={ok:true,settings:{}};
 else if(p==='/api/files/manage'||p==='/api/files/folder'||p==='/api/local/delete'){
  const payload=JSON.parse(options.body);window.__requests.push({path:p,payload});
  if(p==='/api/files/manage'&&simulateConflict&&!payload.overwrite){status=409;d={error:'目标文件已存在，是否覆盖？'};} else d={ok:true,message:'复制完成'};
 }
 else if(p==='/api/transfers/plan')d={files:2,bytes:2300000000,over_1gb:true,items:[],drive_route_available:true};
 else if(p==='/api/monitor/health')d={ready:true};
 else d={ok:true,message:'完成'};
 return new Response(JSON.stringify(d),{status,headers:{'Content-Type':'application/json'}});
};
})();'''

with sync_playwright() as play:
    browser=play.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-web-security'])
    page=browser.new_page(viewport={'width':1440,'height':900},device_scale_factor=1)
    page.set_default_timeout(5500)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_content(index,wait_until='domcontentloaded')
    page.add_style_tag(content=(web/'app.css').read_text())
    page.add_script_tag(content=mock)
    page.add_script_tag(content=(web/'i18n.js').read_text())
    page.add_script_tag(content=(web/'app.js').read_text())
    logo='data:image/svg+xml;base64,'+base64.b64encode((web/'colab-logo.svg').read_bytes()).decode()
    page.evaluate('(src)=>document.querySelector(".brand-mark img").src=src',logo)
    page.wait_for_timeout(650)
    assert page.locator('.side-version').inner_text()=='v0.4.12'
    page.screenshot(path=str(out/'01-overview.png'))
    page.locator('[data-page="sessions"]').click()
    page.screenshot(path=str(out/'02-sessions.png'))
    assert page.locator('[data-action="check-monitor"]').count()==0
    assert page.locator('.environment-menu').count()==1
    assert page.locator('.session-line .session-action [data-action="choose"]').count()==0
    page.locator('.environment-menu summary').click()
    page.screenshot(path=str(out/'02b-environment-menu.png'))
    page.locator('.environment-menu summary').click()
    page.locator('[data-action="new"]').last.click()
    page.locator('[data-hardware="L4"]').click()
    assert page.locator('#high-ram').is_disabled()
    page.locator('[data-hardware="T4"]').click()
    assert not page.locator('#high-ram').is_disabled()
    page.screenshot(path=str(out/'02c-high-ram.png'))
    page.locator('[data-action="modal-close"]').first.click()
    page.locator('[data-action="start-training"]').click()
    assert page.locator('#training-path').input_value()=='/home/demo/projects/my-ai-project/train.py'
    page.screenshot(path=str(out/'06-training.png'))
    page.locator('[data-action="modal-close"]').first.click()
    page.locator('[data-page="files"]').click()
    page.wait_for_timeout(350)
    page.screenshot(path=str(out/'03-files.png'))
    assert page.locator('.transfer-tools').count()==0
    assert page.locator('.explorer-head [data-action="choose-folder"]').count()==1
    page.locator('.explorer-row[data-side="local"][data-name="my-ai-project"]').click()
    page.wait_for_timeout(200)
    page.locator('.explorer-row[data-side="local"][data-name="train.py"]').click(button='right')
    page.screenshot(path=str(out/'03b-context-menu.png'))
    page.locator('#file-context-menu [data-file-command="rename"]').click()
    page.locator('#file-rename-input').fill('train-renamed.py')
    page.locator('#modal-ok').click()
    page.wait_for_timeout(200)
    actions=page.evaluate('window.__requests')
    assert actions[-1]['payload']['source']=='local' and 'session' not in actions[-1]['payload'],actions
    # Also test local folder creation in no-session UI state.
    page.evaluate("state.sessions=[];state.selected='';state.endpoint='';renderHeader();render();")
    page.locator('.explorer-pane[data-side="local"] .explorer-label').click(button='right')
    page.locator('#file-context-menu [data-file-command="mkdir"]').click()
    page.locator('#new-folder-name').fill('created')
    page.locator('#modal-ok').click()
    page.wait_for_timeout(250)
    actions=page.evaluate('window.__requests')
    assert actions[-1]['path']=='/api/files/folder' and 'session' not in actions[-1]['payload'],actions
    # Restore session and test active-pane copy and remote overwrite retried.
    page.evaluate("state.sessions=[{name:'research-g4',endpoint:'demo-g4',hardware:'G4',shape:'Standard',status:'IDLE',manageable:true}];state.selected='research-g4';state.endpoint='demo-g4';state.files=[{name:'train.py',is_dir:false}];state.filePath='/content';renderHeader();render();")
    page.locator('.explorer-row[data-side="remote"][data-name="train.py"]').click()
    page.keyboard.press('Control+c')
    assert page.evaluate('state.fileClipboard.side')=='remote'
    page.evaluate("window.__setConflict(true)")
    # Call real UI action, including the custom conflict confirmation.
    page.evaluate("() => {window.__tryOverwrite=fileManage(fileItem('local','train.py',false),'remote','/content');return true;}")
    page.locator('[data-sheet-yes]').wait_for(timeout=2500)
    page.screenshot(path=str(out/'03c-overwrite-confirm.png'))
    page.locator('[data-sheet-yes]').click()
    page.wait_for_timeout(250)
    actions=page.evaluate('window.__requests')
    manage=[x for x in actions if x['path']=='/api/files/manage']
    assert len(manage)>=3 and manage[-1]['payload']['overwrite'] is True,manage
    page.locator('[data-page="logs"]').click()
    page.wait_for_timeout(130)
    page.screenshot(path=str(out/'04-logs.png'))
    page.set_viewport_size({'width':1366,'height':768})
    page.evaluate("document.querySelectorAll('#toast-region .toast').forEach(el=>el.remove())")
    page.locator('#settings').click()
    page.screenshot(path=str(out/'05-settings-1366x768.png'))
    coords=page.locator('.modal-footer').bounding_box()
    bounds=page.locator('.modal').bounding_box()
    assert coords and bounds
    assert coords['y']>=bounds['y'] and coords['y']+coords['height']<=768, (coords,bounds)
    assert page.locator('#modal-ok').is_visible()
    page.locator('[data-language="en"]').click()
    page.locator('#modal-ok').click()
    page.locator('[data-page="logs"]').click()
    assert page.locator('.nav-item[data-page="logs"]').inner_text()=='Logs'
    page.evaluate("document.querySelectorAll('#toast-region .toast').forEach(el=>el.remove())")
    page.screenshot(path=str(out/'05b-english.png'))
    # Simulate accepted asynchronous task, then show live job card while it
    # remains owned by the server. Browser stays interactive during the task.
    page.evaluate('''() => {
      const oldFetch=window.fetch;
      window.fetch=async function(req, options={}) {
        const path=new URL(String(req),'http://demo.invalid').pathname;
        if(path==='/api/jobs/start')return new Response(JSON.stringify({ok:true,job:{id:'f'.repeat(32),operation:'/api/environment/restore',state:'running',stage:'正在执行'}}),{status:202,headers:{'Content-Type':'application/json'}});
        if(path==='/api/jobs')return new Response(JSON.stringify({job:{id:'f'.repeat(32),operation:'/api/environment/restore',state:'running',stage:'正在执行'}}),{status:200,headers:{'Content-Type':'application/json'}});
        return oldFetch(req,options);
      };
      window.__taskPromise=postAction('/api/environment/restore',{session:'research-g4',endpoint:'demo-g4',source:'drive'});
    }''')
    page.locator('.task-card[data-job-id]').wait_for(timeout=3000)
    page.evaluate("applyLanguage('zh'); go('sessions')")
    page.evaluate("syncServerJobCard({id: 'f'.repeat(32), operation: '/api/environment/restore', state: 'running', stage: '正在执行'})")
    assert page.locator('.nav-item.active').get_attribute('data-page')=='sessions'
    page.mouse.move(1350,740)
    page.screenshot(path=str(out/'07-background-tasks.png'))
    assert page.locator('.task-card[data-job-id]').count()==1
    assert not errors, errors
    browser.close()
print('PASS: pages/dialogs, server-owned task card, no-session files, remote overwrite, High-RAM, English, 1366x768')
