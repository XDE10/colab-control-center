"""Actual web app offline render, synthetic data only; no Colab account access."""
from pathlib import Path
import re
import base64
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
web=root/'src/colab_control/web'
out=Path('/mnt/data/colab-v0410-previews')
out.mkdir(exist_ok=True)
html=(web/'index.html').read_text().replace('__COLAB_TOKEN__','demo-test-token')
html=re.sub(r'<script[^>]+src="/[^>]+></script>','',html)
html=re.sub(r'<link[^>]+href="/app.css"[^>]*>','',html)
mock=r'''(() => {
const vars={};
Object.defineProperty(window,'localStorage',{configurable:true,value:{getItem(k){return vars[k]||null;},setItem(k,v){vars[k]=String(v)},removeItem(k){delete vars[k]}}});
window.fetch=async function(request) {
  const url=new URL(String(request),'http://demo.invalid');
  const p=url.pathname, q=url.searchParams;
  let data={};
  const now=Date.now()/1000;
  if(p==='/api/bootstrap')data={demo:true,version:'0.4.10',font_installed:true,cli_available:true,wsl_project:'/home/demo/projects/my-ai-project'};
  else if(p==='/api/overview')data={sessions:[
      {name:'research-g4',endpoint:'demo-g4',hardware:'G4',shape:'Standard',variant:'GPU',status:'IDLE',manageable:true},
      {name:'data-t4',endpoint:'demo-t4',hardware:'T4',shape:'Standard',variant:'GPU',status:'IDLE',manageable:true}],
      usage:{balance:2490.99,rate_hourly:14.60,allocations:2},errors:{}};
  else if(p==='/api/metrics')data={source:'demo',endpoint:q.get('endpoint'),session:q.get('session'),sampled_at:now,
     metrics:{gpu_name:'NVIDIA RTX PRO 6000',gpu_percent:63,vram_used_mib:28364.8,vram_total_mib:98304,
         cpu_percent:31,ram_used_gib:21.2,ram_total_gib:83.5,disk_used_gib:18,disk_total_gib:112,
         drive_mounted:true,gpu_temp_c:63}};
  else if(p==='/api/monitor/health')data={ready:true,samples:2};
  else if(p==='/api/local/files'){
     const dir=q.get('path')||'/home/demo/projects';const atProject=dir.includes('my-ai-project');
     data={root:'/home/demo/projects',path:dir,files:atProject?
       [{name:'configs',is_dir:true},{name:'src',is_dir:true},{name:'train.py',is_dir:false},{name:'requirements.txt',is_dir:false},{name:'README.md',is_dir:false}]:
       [{name:'my-ai-project',is_dir:true},{name:'inference',is_dir:true},{name:'tests',is_dir:true}]};
  } else if(p==='/api/files')data={path:q.get('path')||'/content', endpoint:'demo-g4',files:
      [{name:'mydrive',is_dir:true},{name:'datasets',is_dir:true},{name:'checkpoints',is_dir:true},{name:'train.py',is_dir:false},{name:'output.log',is_dir:false},{name:'model.safetensors',is_dir:false}]};
  else if(p==='/api/log')data={text:'[2026-11-06 08:31:20] SESSION: research-g4 ready\n[2026-11-06 08:31:23] GPU: G4 allocated\n[2026-11-06 08:31:27] DRIVE: /content/mydrive mounted\n[2026-11-06 08:31:35] MONITOR: ready; 3s sample interval\n[2026-11-06 08:31:41] PYTHON: checkpoint saved'};
  else if(p==='/api/drive/watch')data={text:'running'};
  else if(p==='/api/drive')data={text:'mounted',mode:'custom',path:'/content/mydrive'};
  else if(p==='/api/model-cache/discover')data={mounted:true,models_exists:true};
  return new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}});
};
})();'''

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-web-security'])
    page=browser.new_page(viewport={'width':1440,'height':930},device_scale_factor=1)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_content(html,wait_until='domcontentloaded')
    page.add_style_tag(content=(web/'app.css').read_text())
    page.add_script_tag(content=mock)
    page.add_script_tag(content=(web/'i18n.js').read_text())
    page.add_script_tag(content=(web/'app.js').read_text())
    logo='data:image/svg+xml;base64,'+base64.b64encode((web/'colab-logo.svg').read_bytes()).decode()
    page.evaluate('(logo) => {document.querySelector(".brand-mark img").src=logo}',logo)
    page.wait_for_timeout(1700)
    page.screenshot(path=str(out/'01-overview.png'),full_page=True)
    page.locator('[data-page="sessions"]').click()
    assert page.locator('.nav-item.active').get_attribute('data-page') == 'sessions'
    page.screenshot(path=str(out/'02-sessions.png'),full_page=True)
    # High-RAM dialog and disabled fixed-shape option
    page.locator('[data-action="new"]').last.click()
    assert page.locator('#high-ram').count() == 1
    assert not page.locator('#high-ram').is_disabled()
    page.locator('#high-ram').check()
    assert page.locator('#high-ram').is_checked()
    page.screenshot(path=str(out/'02b-high-ram.png'),full_page=True)
    page.locator('[data-hardware="L4"]').click()
    assert page.locator('#high-ram').is_disabled()
    assert not page.locator('#high-ram').is_checked()
    page.screenshot(path=str(out/'02c-l4-fixed-memory.png'),full_page=True)
    page.locator('[data-action="modal-close"]').first.click()
    assert page.locator('[data-action="model-cache"]').count() == 0
    page.locator('[data-action="rebuild"]').click()
    assert page.locator('#high-ram').count() == 1
    page.screenshot(path=str(out/'02d-rebuild-high-ram.png'),full_page=True)
    page.locator('[data-action="modal-close"]').first.click()
    # Assert icon-only restart and short terminal naming
    assert page.locator('.session-restart .ico').count()>=1
    assert '进入 Colab 终端' not in page.locator('main').inner_text()
    page.locator('[data-action="start-training"]').click()
    assert page.locator('#training-path').input_value()=='/home/demo/projects/my-ai-project/train.py'
    page.screenshot(path=str(out/'06-training.png'),full_page=True)
    page.locator('[data-action="modal-close"]').first.click()
    page.locator('[data-page="files"]').click()
    page.wait_for_timeout(800)
    page.screenshot(path=str(out/'03-files.png'),full_page=True)
    remote=page.locator('.explorer-row[data-side="remote"][data-name="train.py"]')
    remote.click(button='right')
    assert page.locator('#file-context-menu').is_visible()
    assert page.locator('#file-context-menu').get_by_text('复制').count()==1
    page.screenshot(path=str(out/'03b-files-context-menu.png'),full_page=True)
    page.keyboard.press('Escape')
    assert page.locator('#file-context-menu').count()==0
    page.locator('[data-page="logs"]').click()
    page.wait_for_timeout(300)
    page.screenshot(path=str(out/'04-logs.png'),full_page=True)
    page.locator('#settings').click()
    page.screenshot(path=str(out/'05-settings.png'),full_page=True)
    # Exercise true UI interactions with a mocked local endpoint, not just screenshots.
    page.locator('[data-action="modal-close"]').first.click()
    page.locator('[data-page="files"]').click()
    page.evaluate('''() => {
      state.demo=false; window.__managedFiles=[];
      const originalFetch=window.fetch;
      window.fetch=(request, options={})=>{
        const key=String(request);
        if(key.startsWith('/api/files/manage')) {
          window.__managedFiles.push(JSON.parse(options.body));
          return Promise.resolve(new Response(JSON.stringify({ok:true,message:'复制完成'}),{status:200,headers:{'Content-Type':'application/json'}}));
        }
        return originalFetch(request,options);
      }
    }''')
    page.on('dialog',lambda dialog:dialog.accept())
    page.locator('.explorer-row[data-side="remote"][data-name="train.py"]').click(button='right')
    page.locator('#file-context-menu [data-file-command="copy"]').click()
    page.locator('.explorer-pane[data-side="local"] .explorer-scroller').click(button='right',position={'x':90,'y':130})
    page.locator('#file-context-menu [data-file-command="paste"]').click()
    page.wait_for_timeout(200)
    payloads=page.evaluate('window.__managedFiles')
    assert len(payloads)==1,payloads
    assert payloads[0]['source']=='remote' and payloads[0]['destination']=='local' and payloads[0]['move'] is False,payloads
    page.locator('.explorer-row[data-side="local"][data-name="my-ai-project"]').click()
    page.wait_for_timeout(150)
    # A genuine browser DataTransfer, not directly invoking the application helper.
    page.evaluate('''() => {
      const row=document.querySelector('.explorer-row[data-side="local"][data-name="train.py"]');
      const pane=document.querySelector('.explorer-pane[data-side="remote"]');
      const dt=new DataTransfer();
      row.dispatchEvent(new DragEvent('dragstart',{bubbles:true,cancelable:true,dataTransfer:dt}));
      pane.dispatchEvent(new DragEvent('dragover',{bubbles:true,cancelable:true,dataTransfer:dt}));
      pane.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}));
    }''')
    page.wait_for_timeout(200)
    payloads=page.evaluate('window.__managedFiles')
    assert len(payloads)==2 and payloads[1]['source']=='local' and payloads[1]['destination']=='remote' and payloads[1]['move'] is False,payloads
    assert not errors,errors
    # New v0.4.9 interaction: ctrl-select two WSL files and plan a Drive transfer.
    page.evaluate('''() => {
      state.settings.driveMode='custom';state.demo=false;
      const original=window.fetch;
      window.fetch=(request,options={})=>{
        const key=String(request);
        if(key==='/api/transfers/plan')return Promise.resolve(new Response(JSON.stringify({files:2,bytes:2345678901,over_1gb:true,
          items:[{name:'train.py',size:10,is_dir:false},{name:'requirements.txt',size:2345678891,is_dir:false}],drive_route_available:true}),{status:200,headers:{'Content-Type':'application/json'}}));
        return original(request,options);
      };
    }''')
    page.locator('.explorer-row[data-side="local"][data-name="train.py"]').click(modifiers=['Control'])
    page.locator('.explorer-row[data-side="local"][data-name="requirements.txt"]').click(modifiers=['Control'])
    assert page.locator('[data-action="drive-stage-selected"]').is_enabled()
    page.screenshot(path=str(out/'03c-files-multiselect.png'),full_page=True)
    page.locator('[data-action="drive-stage-selected"]').click()
    page.wait_for_timeout(130)
    assert page.locator('#modal-title').inner_text() == '上传到 Drive'
    assert '2.18 GiB' in page.locator('.modal').inner_text()
    page.screenshot(path=str(out/'03d-drive-staging.png'),full_page=True)
    assert not errors,errors
    browser.close()
print('PASS actual offline browser: 7 screenshots, context menu, mocked remote-to-local copy, modal and pages; demo data')
