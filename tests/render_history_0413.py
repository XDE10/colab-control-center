"""Offline Chromium visual acceptance for all pages and daily CU history.

Synthetic data only: never presented as connected account billing history.
"""
from pathlib import Path
import base64
import re
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
web=root/'src/colab_control/web'
out=root/'previews'
out.mkdir(exist_ok=True)
markup=(web/'index.html').read_text().replace('__COLAB_TOKEN__','demo-acceptance')
markup=re.sub(r'<script[^>]+src="/[^>]+></script>','',markup)
markup=re.sub(r'<link[^>]+href="/app.css"[^>]*>','',markup)
source=(root/'tests/render_release_048.py').read_text()
mock=source.split("mock=r'''",1)[1].split("'''",1)[0]
mock=mock.replace("version:'0.4.8'","version:'0.4.13'")
mock=mock.replace("else if(p==='/api/monitor/health')", """else if(p==='/api/history')data={recording_since:'2026-11-04',sample_interval_seconds:120,days:[
      {date:'2026-11-06',cu_used:29.80,cu_added:0,covered_seconds:10140,active_seconds:10140,session_seconds:16200,session_count:2,max_concurrent:2,gaps:0,first_balance:2500,last_balance:2470.2,sessions:[{name:'research-g4',hardware:'G4',shape:'HIGH_RAM',duration_seconds:10140},{name:'data-t4',hardware:'T4',shape:'STANDARD',duration_seconds:6060}]},
      {date:'2026-11-05',cu_used:14.40,cu_added:0,covered_seconds:7200,active_seconds:7200,session_seconds:7200,session_count:1,max_concurrent:1,gaps:1,first_balance:2514.4,last_balance:2500,sessions:[{name:'research-g4',hardware:'G4',shape:'HIGH_RAM',duration_seconds:7200}]},
      {date:'2026-11-04',cu_used:0,cu_added:0,covered_seconds:0,active_seconds:0,session_seconds:0,session_count:0,max_concurrent:0,gaps:0,sessions:[]}]};
  else if(p==='/api/monitor/health')""")
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-web-security'])
    page=browser.new_page(viewport={'width':1440,'height':900},device_scale_factor=1)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_content(markup,wait_until='domcontentloaded')
    page.add_style_tag(content=(web/'app.css').read_text())
    page.add_script_tag(content=mock)
    page.add_script_tag(content=(web/'i18n.js').read_text())
    page.add_script_tag(content=(web/'app.js').read_text())
    logo='data:image/svg+xml;base64,'+base64.b64encode((web/'colab-logo.svg').read_bytes()).decode()
    page.evaluate('(logo)=>{document.querySelector(".brand-mark img").src=logo}',logo)
    page.wait_for_timeout(1200)
    assert page.locator('[data-action="usage-history"]').count()==1
    page.screenshot(path=str(out/'01-overview.png'),full_page=True)
    page.locator('[data-action="usage-history"]').click()
    page.wait_for_timeout(200)
    assert page.locator('.history-table tbody tr').count()==3
    assert '29.80' in page.locator('#history-content').inner_text()
    assert '2' in page.locator('.history-detail').inner_text()
    page.screenshot(path=str(out/'01b-cu-history.png'),full_page=True)
    page.locator('[data-history-day="2026-11-05"]').click()
    assert '数据缺口' in page.locator('#history-content').inner_text()
    page.screenshot(path=str(out/'01c-history-detail.png'),full_page=True)
    page.locator('[data-action="modal-close"]').click()
    page.locator('[data-page="sessions"]').click()
    page.screenshot(path=str(out/'02-sessions.png'),full_page=True)
    page.locator('[data-page="files"]').click();page.wait_for_timeout(500)
    page.screenshot(path=str(out/'03-files.png'),full_page=True)
    page.locator('[data-page="logs"]').click();page.wait_for_timeout(250)
    page.screenshot(path=str(out/'04-logs.png'),full_page=True)
    page.locator('#settings').click();page.screenshot(path=str(out/'05-settings.png'),full_page=True)
    page.locator('[data-action="modal-close"]').first.click()
    page.locator('#theme-toggle').click()
    page.locator('[data-page="overview"]').click()
    page.locator('[data-action="usage-history"]').click()
    page.wait_for_timeout(200)
    page.screenshot(path=str(out/'01d-history-light.png'),full_page=True)
    page.evaluate("applyLanguage('en')")
    page.wait_for_timeout(200)
    assert 'CU usage history' in page.locator('#history-title').inner_text()
    assert 'Sessions' in page.locator('#history-content').inner_text()
    page.screenshot(path=str(out/'01e-history-english.png'),full_page=True)
    assert not errors,errors
    browser.close()
print('PASS: 7 offline screenshots + history interactions + light theme, synthetic data')
