"""v0.4.19 real HTML/CSS/JS Chromium visual acceptance.

All images contain synthetic data, not a user's real Colab session or account.
"""
from pathlib import Path
import base64
import re
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
web=root/'src/colab_control/web'
out=root/'previews'
out.mkdir(exist_ok=True)
markup=(web/'index.html').read_text().replace('__COLAB_TOKEN__','offline-preview-token')
markup=re.sub(r'<script[^>]+src="/[^>]+></script>','',markup)
markup=re.sub(r'<link[^>]+href="/app.css"[^>]*>','',markup)
mock=(root/'tests/render_release_048.py').read_text().split("mock=r'''",1)[1].split("'''",1)[0]
mock=mock.replace("version:'0.4.8'", "version:'0.4.23'")
mock=mock.replace("else if(p==='/api/monitor/health')", r'''else if(p==='/api/history/backup-status') data={enabled:true,supported:true,running:false,last_success:'2026-11-06 09:32',remote_path:'mydrive:ColabControl/backups/cu-history/'};
  else if(p==='/api/history') {
    const period=q.get('period')||'day',page=Number(q.get('page')||0),size=Number(q.get('size')||30),rows=[];
    if(period==='day')for(let i=0;i<46;i++){
      const d=new Date(Date.UTC(2026,10,6-i)).toISOString().slice(0,10);
      rows.push({date:d,cu_used:+(6.5+i*0.37).toFixed(2),covered_seconds:7200,active_seconds:6000,session_seconds:9000,session_count:i%4===0?2:1,max_concurrent:2,gaps:0,sessions:[{name:'research-g4',hardware:'G4',duration_seconds:6000},{name:'data-t4',hardware:'T4',duration_seconds:3000}]});
    }
    else if(period==='month')rows.push({date:'2026-11',cu_used:148.5},{date:'2026-10',cu_used:275.7},{date:'2026-09',cu_used:91.3},{date:'2025-12',cu_used:133.8},{date:'2025-11',cu_used:95.6},{date:'2024-12',cu_used:46.1});
    else rows.push({date:'2026',cu_used:648.8},{date:'2025',cu_used:801.2},{date:'2024',cu_used:46.1});
    const filtered=rows.filter(r=>!q.get('year')||r.date.startsWith(q.get('year'))).filter(r=>!q.get('month')||r.date.startsWith(q.get('month')));
    data={period,page,page_size:size,total:filtered.length,pages:Math.max(1,Math.ceil(filtered.length/size)),recording_since:'2024-12-30',rows:filtered.slice(page*size,(page+1)*size).map(r=>({active_seconds:8200,session_seconds:12500,session_count:2,max_concurrent:2,gaps:0,covered_seconds:8200,sessions:[],...r}))};
  }
  else if(p==='/api/monitor/health')''')

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-web-security'])
    page=browser.new_page(viewport={'width':1440,'height':930},device_scale_factor=1)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_content(markup,wait_until='domcontentloaded')
    page.add_style_tag(content=(web/'app.css').read_text())
    page.add_script_tag(content=mock)
    page.add_script_tag(content=(web/'i18n.js').read_text())
    page.add_script_tag(content=(web/'app.js').read_text())
    logo='data:image/svg+xml;base64,'+base64.b64encode((web/'colab-logo.svg').read_bytes()).decode()
    page.evaluate('(logo)=>document.querySelector(".brand-mark img").src=logo',logo)
    page.wait_for_timeout(1100)
    def capture(name, width=None):
        page.wait_for_timeout(80)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),f'horizontal overflow in {name}'
        page.screenshot(path=str(out/name),full_page=True)
        print(name)
    def close_modal():
        page.locator('[data-action="modal-close"]').first.click()
    def page_to(key):
        page.locator(f'[data-page="{key}"]').click()
        page.wait_for_timeout(200)
    capture('01-overview.png')
    page.locator('[data-action="usage-history"]').click()
    page.wait_for_timeout(220)
    capture('01b-history-daily.png')
    assert page.locator('.history-info').count()==0
    assert page.locator('#history-title .ico').count()==0
    page.locator('[data-history-page="next"]').click()
    page.wait_for_timeout(200)
    capture('01c-history-page2.png')
    page.locator('[data-history-period="month"]').click()
    page.wait_for_timeout(220)
    capture('01d-history-monthly.png')
    page.locator('[data-history-entry="2026-11"]').click()
    page.wait_for_timeout(180)
    capture('01e-history-month-detail.png')
    page.locator('[data-history-period="year"]').click()
    page.wait_for_timeout(220)
    capture('01f-history-yearly.png')
    page.locator('[data-history-entry="2025"]').click()
    page.wait_for_timeout(220)
    capture('01g-history-year-detail.png')
    close_modal()

    page_to('sessions')
    order=page.locator('.runtime-action-buttons').locator('details.environment-menu,button[data-action="open-console"],button[data-action="start-training"]').evaluate_all('els => els.map(el=>el.dataset.action || "environment-menu")')
    assert order==['environment-menu','open-console','start-training'],order
    # Physical x coordinates: monitor left, operations right, primary CTA rightmost.
    bounds=page.locator('.runtime-action-buttons').locator('summary,button[data-action="open-console"],button[data-action="start-training"]').evaluate_all('els=>els.map(el=>el.getBoundingClientRect().x)')
    assert bounds==sorted(bounds),bounds
    capture('02-sessions.png')
    page.locator('.environment-menu summary').click()
    capture('02c-environment-menu.png')
    page.locator('[data-action="rebuild"]').click()
    capture('02d-change-gpu.png')
    close_modal()
    # Menu may close when modal re-renders; reopen when necessary
    if page.locator('.environment-menu').get_attribute('open') is None:
        page.locator('.environment-menu summary').click()
    page.locator('[data-action="snapshot"]').click(timeout=6000)
    capture('02e-environment-snapshot.png')
    close_modal()
    if page.locator('.environment-menu').get_attribute('open') is None:
        page.locator('.environment-menu summary').click()
    page.locator('[data-action="restore"]').click(timeout=6000)
    capture('02f-restore-environment.png')
    close_modal()
    if page.locator('.environment-menu').get_attribute('open') is None:
        page.locator('.environment-menu summary').click()
    page.locator('[data-action="bootstrap-script"]').click(timeout=6000)
    capture('02g-bootstrap-script.png')
    close_modal()
    page.locator('[data-action="start-training"]').click()
    capture('02b-training.png')
    close_modal()
    page.locator('[data-action="new"]').first.click()
    capture('02h-new-session.png')
    close_modal()

    page_to('files')
    page.wait_for_timeout(250)
    capture('03-files.png')
    page.locator('.explorer-row[data-side="remote"][data-name="train.py"]').click(button='right')
    capture('03b-files-menu.png')
    page.keyboard.press('Escape')
    page_to('logs')
    capture('04-logs.png')
    page.locator('#settings').click()
    capture('05-settings.png')
    page.locator('.modal-content').evaluate('(el)=>el.scrollTop=el.scrollHeight')
    page.wait_for_timeout(60)
    capture('05c-settings-backup.png')
    page.locator('.inline-info summary').click()
    capture('05d-settings-info-open.png')
    close_modal()

    page.set_viewport_size({'width':1366,'height':768})
    page_to('sessions')
    capture('10-sessions-laptop-1366.png')
    page.locator('#settings').click()
    capture('10b-settings-laptop-1366.png')
    close_modal()
    page.set_viewport_size({'width':600,'height':850})
    page.evaluate("go('sessions')")
    capture('11-sessions-narrow-600.png')
    page.set_viewport_size({'width':1440,'height':930})
    # Changing theme only for screenshot; user preferences untouched.
    page.evaluate("applyTheme('light')")
    page_to('sessions')
    capture('12-sessions-light-theme.png')
    page.evaluate("applyTheme('dark')")
    page.evaluate('applyLanguage("en")')
    page_to('sessions')
    capture('13-sessions-english.png')
    page.evaluate('applyLanguage("zh")')
    page.evaluate('state.sessions=[];state.selected="";state.endpoint="";renderHeader();render();')
    order=page.locator('.runtime-action-buttons').locator('button[data-action="open-wsl"],button[data-action="start-training"]').evaluate_all('els => els.map(el=>el.dataset.action)')
    assert order==['open-wsl','start-training'],order
    assert page.locator('[data-action="start-training"]').is_disabled()
    capture('14-sessions-no-active-session.png')
    assert not errors,errors
    browser.close()
print('PASS: all main pages, actions, modals, history variants, responsive and empty-state acceptance')
