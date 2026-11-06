"""Focus regression: no external Colab requests, all data synthetic."""
from pathlib import Path
import base64,re
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
web=root/'src/colab_control/web'
out=root/'previews';out.mkdir(exist_ok=True)
html=(web/'index.html').read_text().replace('__COLAB_TOKEN__','synthetic-token')
html=re.sub(r'<script[^>]+src="/[^>]+></script>', '', html)
html=re.sub(r'<link[^>]+href="/app.css"[^>]*>', '', html)
mock=(root/'tests/render_every_screen_0419.py').read_text().split('mock=(root/\'tests/render_release_048.py\')',1)[1]
# Reproduce same mocked adapter as the full-view renderer.
source=(root/'tests/render_every_screen_0419.py').read_text()
mock=source.split("mock=(root/'tests/render_release_048.py').read_text().split(\"mock=r'''\",1)[1].split(\"'''\",1)[0]",1)[1].split('with sync_playwright() as p:',1)[0]
raw=(root/'tests/render_release_048.py').read_text().split("mock=r'''",1)[1].split("'''",1)[0]
# reuse its modifications without evaluating the rest of the renderer
ns={'mock':raw,'root':root}
exec('mock=(root/\'tests/render_release_048.py\').read_text().split("mock=r\'\'\'",1)[1].split("\'\'\'",1)[0]'+mock,ns)
mock=ns['mock']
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
  page.evaluate('(logo)=>document.querySelector(".brand-mark img").src=logo',logo)
  page.wait_for_timeout(950)
  def shot(fname):
    page.wait_for_timeout(80)
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),fname
    page.screenshot(path=str(out/fname),full_page=True)
    print(fname)
  page.locator('[data-action="usage-history"]').click()
  page.wait_for_timeout(250)
  assert page.locator('#history-title').inner_text()=='CU 使用历史'
  assert page.locator('.history-info,.history-title-group').count()==0
  aligns=page.locator('.history-table th,.history-table td').evaluate_all('els=>Array.from(new Set(els.map(el=>getComputedStyle(el).textAlign)))')
  assert aligns==['left'],aligns
  shot('21-history-left-aligned.png')
  # One-record case matches the user screenshot (no explanatory microcopy or inert pager).
  page.evaluate('''()=>{
    const report={period:'day',page:0,pages:1,rows:[{date:'2026-11-06',session_count:0,active_seconds:0,session_seconds:0,covered_seconds:7200,cu_used:0,sessions:[]}]};
    document.querySelector('#history-content').innerHTML=cuHistoryContents(report,'2026-11-06');
  }''')
  assert page.locator('.history-navigation,.history-info,.history-detail').count()==0
  shot('22-history-one-day.png')
  page.locator('[data-action="modal-close"]').click()
  page.locator('[data-page="sessions"]').click()
  page.wait_for_timeout(120)
  train=page.locator('[data-action="start-training"]')
  assert train.count()==1 and train.is_enabled()
  btns=page.locator('.runtime-action-buttons summary,.runtime-action-buttons button').evaluate_all('els=>els.filter(e=>e.closest(".environment-actions")==null).map(e=>({label:e.textContent.trim(),x:e.getBoundingClientRect().x,y:e.getBoundingClientRect().y}))')
  assert [x['label'].strip() for x in btns]==['环境管理','Colab 终端','开始训练'],btns
  assert [x['x'] for x in btns]==sorted(x['x'] for x in btns),btns
  assert max(x['y'] for x in btns)-min(x['y'] for x in btns)<2,btns
  shot('23-sessions-actions-aligned.png')
  # Session rows present but endpoint not chosen yet: never silently hide the CTA.
  page.evaluate('state.selected="";state.endpoint="";renderHeader();render()')
  train=page.locator('[data-action="start-training"]')
  assert train.count()==1 and train.is_disabled()
  assert page.locator('[data-action="open-wsl"]').count()==1
  shot('24-session-listed-unselected.png')
  page.locator('[data-page="logs"]').click()
  icon_nav=page.locator('.nav-item[data-page="logs"] use').get_attribute('href')
  icon_empty=page.locator('.empty .round-icon use').get_attribute('href')
  assert icon_nav==icon_empty=='#i-log',(icon_nav,icon_empty)
  shot('25-logs-empty-icon.png')
  page.locator('[data-page="sessions"]').click()
  page.evaluate('state.sessions=[];state.selected="";state.endpoint="";renderHeader();render()')
  assert page.locator('[data-action="start-training"]').count()==1
  assert page.locator('[data-action="start-training"]').is_disabled()
  assert page.locator('[data-action="open-wsl"]').count()==1
  shot('26-no-sessions.png')
  assert not errors,errors
  browser.close()
print('PASS: CU alignment, no info popover, CTA visible/disabled, no-session state, log icon identical')
