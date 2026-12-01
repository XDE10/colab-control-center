"""Offline browser smoke without any navigation/network access.

PYTHONPATH=src python tests/manual_browser_smoke.py
"""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

WEB=Path(__file__).resolve().parents[1]/'src/colab_control/web'

page_html=(WEB/'index.html').read_text().replace('__COLAB_TOKEN__','test')
import re
page_html=re.sub(r'<script[^>]+src="/[^>]+></script>','',page_html)
page_html=re.sub(r'<link[^>]+href="/app.css"[^>]*>','',page_html)

mock_js=r'''(() => {
 const values={};
 Object.defineProperty(window, 'localStorage', {configurable:true, value:{
   getItem(k){return values[k]||null;},setItem(k,v){values[k]=String(v);},removeItem(k){delete values[k];}
 }});
 window.fetch = async function(path) {
    const u=new URL(String(path),'http://internal.invalid');
    let result={};
    if(u.pathname==='/api/bootstrap')result={demo:true,version:'0.4.1',cli_available:true,drive_path:'/content/drive/MyDrive',font_installed:false,hardware:[]};
    else if(u.pathname==='/api/overview')result={sessions:[{name:'training',endpoint:'demo-endpoint',hardware:'G4',shape:'Standard',variant:'GPU',status:'IDLE',manageable:true}],usage:{balance:120,rate_hourly:1.2,allocations:1},errors:{}};
    else if(u.pathname==='/api/files')result={files:[{name:'train.py',is_dir:false}],path:'/content'};
    else if(u.pathname==='/api/local/files')result={root:'/home/test/projects',path:'/home/test/projects',files:[]};
    else if(u.pathname==='/api/metrics')result={metrics:{gpu_percent:25,vram_used_mib:1200,vram_total_mib:96000}};
    else if(u.pathname==='/api/log')result={text:'training started'};
    else if(u.pathname==='/api/drive/watch')result={text:'watcher inactive'};
    return new Response(JSON.stringify(result), {status:200,headers:{'Content-Type':'application/json'}});
 };
})();'''

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM_EXECUTABLE','/usr/bin/chromium'),args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':1440,'height':900})
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_content(page_html,wait_until='domcontentloaded')
    page.add_style_tag(content=(WEB/'app.css').read_text())
    page.add_script_tag(content=mock_js)
    page.add_script_tag(content=(WEB/'i18n.js').read_text())
    page.add_script_tag(content=(WEB/'app.js').read_text())
    page.wait_for_timeout(1500)
    page.locator('#settings').click()
    assert page.locator('[data-drive="official"]').get_attribute('aria-pressed')=='true'
    page.locator('[data-drive="custom"]').click()
    page.locator('#modal-ok').click()
    page.locator('[data-page="files"]').click()
    assert page.locator('.root-chip[data-path="/content/mydrive"]').count()==1
    assert page.get_by_text('开启自动挂载').count()==1
    page.screenshot(path='/mnt/data/colab-control-drive-custom-v0.4.1.png')
    # Re-open settings and change to official; browser storage persists across SPA renders.
    page.locator('#settings').click()
    assert page.locator('[data-drive="custom"]').get_attribute('aria-pressed')=='true'
    page.locator('[data-drive="official"]').click()
    page.locator('#modal-ok').click()
    assert page.locator('.root-chip[data-path="/content/drive/MyDrive"]').count()==1
    assert page.get_by_text('开启自动挂载').count()==0
    page.screenshot(path='/mnt/data/colab-control-drive-official-v0.4.1.png')
    page.locator('#settings').click()
    page.locator('[data-language="en"]').click()
    page.locator('#modal-ok').click()
    assert page.locator('#page-heading').inner_text()=='Files'
    assert not errors,errors
    browser.close()
    print('PASS offline browser: custom/official settings, file roots, watcher visibility, language, JS')
