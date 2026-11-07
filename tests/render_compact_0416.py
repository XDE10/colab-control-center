"""Offline Chromium acceptance: daily/monthly/yearly/history backup and all pages.
The data is synthetic and deliberately does not represent the user's CU balance.
"""
from pathlib import Path
import base64
import re
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
web=root/'src/colab_control/web'
out=root/'previews'
out.mkdir(exist_ok=True)
markup=(web/'index.html').read_text().replace('__COLAB_TOKEN__','offline-acceptance')
markup=re.sub(r'<script[^>]+src="/[^>]+></script>','',markup)
markup=re.sub(r'<link[^>]+href="/app.css"[^>]*>','',markup)
mock=(root/'tests/render_release_048.py').read_text().split("mock=r'''",1)[1].split("'''",1)[0]
mock=mock.replace("version:'0.4.8'","version:'0.4.14'")
mock=mock.replace("else if(p==='/api/monitor/health')",r'''else if(p==='/api/history/backup-status') data={enabled:true,supported:true,running:false,last_success:'2026-11-06 09:32',remote_path:'mydrive:ColabControl/backups/cu-history/'};
  else if(p==='/api/history') {
    const period=q.get('period')||'day',page=Number(q.get('page')||0),size=Number(q.get('size')||30);
    const rows=[];
    if(period==='day'){
      for(let i=0;i<46;i++){
        const d=new Date(Date.UTC(2026,10,6-i)).toISOString().slice(0,10);
        rows.push({date:d,cu_used:+(6.5+i*0.37).toFixed(2),covered_seconds:7200,active_seconds:6000,session_seconds:9000,session_count:i%4===0?2:1,max_concurrent:2,gaps:i===3?1:0,
          sessions:[{name:'research-g4',hardware:'G4',shape:'HIGH_RAM',duration_seconds:6000},{name:'data-t4',hardware:'T4',shape:'STANDARD',duration_seconds:3000}]});
      }
    } else if(period==='month'){
      rows.push({date:'2026-11',cu_used:148.5},{date:'2026-10',cu_used:275.7},{date:'2026-09',cu_used:91.3},
        {date:'2025-12',cu_used:133.8},{date:'2025-11',cu_used:95.6},{date:'2024-12',cu_used:46.1});
    } else rows.push({date:'2026',cu_used:648.8},{date:'2025',cu_used:801.2},{date:'2024',cu_used:46.1});
    const filtered=rows.filter(r=>!q.get('year')||r.date.startsWith(q.get('year'))).filter(r=>!q.get('month')||r.date.startsWith(q.get('month')));
    data={period,page,month:q.get("month"),year:q.get("year"),page_size:size,total:filtered.length,pages:Math.max(1,Math.ceil(filtered.length/size)),recording_since:'2024-12-30',
      rows:filtered.slice(page*size,(page+1)*size).map(r=>({active_seconds:8200,session_seconds:12500,session_count:2,max_concurrent:2,gaps:0,covered_seconds:8200,sessions:[],...r}))};
  }
  else if(p==='/api/monitor/health')''')

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-web-security'])
    page=browser.new_page(viewport={'width':1440,'height':930},device_scale_factor=1)
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_content(markup,wait_until='domcontentloaded')
    page.add_style_tag(content=(web/'app.css').read_text())
    page.add_script_tag(content=mock)
    page.add_script_tag(content=(web/'i18n.js').read_text())
    page.add_script_tag(content=(web/'app.js').read_text())
    logo='data:image/svg+xml;base64,'+base64.b64encode((web/'colab-logo.svg').read_bytes()).decode()
    page.evaluate('(logo)=>document.querySelector(".brand-mark img").src=logo',logo)
    page.wait_for_timeout(1100)
    page.screenshot(path=str(out/'01-overview.png'),full_page=True)
    assert page.locator('.monitor-line').count()==0
    assert page.locator('.title-row .subline').count()==0
    page.locator('[data-action="usage-history"]').click()
    page.wait_for_timeout(400)
    assert page.locator('[data-history-entry]').count()==30
    assert page.locator('.history-period').count()==3
    assert page.locator('.history-info:not([open])').count()==1
    assert page.get_by_text('统计说明').count()==0
    page.locator('.history-info summary').click()
    page.screenshot(path=str(out/'01h-history-info-open.png'),full_page=True)
    assert 'Drive' in page.locator('#history-info-body').inner_text()
    page.locator('.history-info summary').click()
    page.screenshot(path=str(out/'01b-history-daily.png'),full_page=True)
    page.locator('[data-history-page=next]').click()
    page.wait_for_timeout(200)
    assert '2 / 2' in page.locator('.history-navigation').inner_text()
    page.screenshot(path=str(out/'01c-history-page2.png'),full_page=True)
    page.locator('[data-history-period=month]').click()
    page.wait_for_timeout(220)
    assert page.locator('[data-history-entry]').count()==6
    page.screenshot(path=str(out/'01d-history-monthly.png'),full_page=True)
    page.locator('[data-history-entry="2026-11"]').click()
    page.wait_for_timeout(230)
    assert page.locator('[data-history-back]').count()==1
    assert page.locator('[data-history-entry]').count()==6
    page.screenshot(path=str(out/'01e-history-month-detail.png'),full_page=True)
    page.locator('[data-history-period=year]').click()
    page.wait_for_timeout(230)
    assert page.locator('[data-history-entry]').count()==3
    page.screenshot(path=str(out/'01f-history-yearly.png'),full_page=True)
    page.locator('[data-history-entry="2025"]').click()
    page.wait_for_timeout(250)
    assert page.locator('[data-history-back]').count()==1
    assert page.locator('[data-history-entry]').count()==2
    page.screenshot(path=str(out/'01g-history-year-detail.png'),full_page=True)
    page.locator('[data-action="modal-close"]').click()
    page.locator('[data-page=sessions]').click()
    page.screenshot(path=str(out/'02-sessions.png'),full_page=True)
    assert page.locator('.session-title .sub').count()==0
    assert page.locator('.runtime-monitor').count()==1
    page.locator('[data-action=start-training]').click()
    page.screenshot(path=str(out/'02b-training.png'),full_page=True)
    page.locator('[data-action=modal-close]').first.click()
    page.locator('[data-page=files]').click();page.wait_for_timeout(300)
    page.screenshot(path=str(out/'03-files.png'),full_page=True)
    page.locator('.explorer-row[data-side=remote][data-name="train.py"]').click(button='right')
    page.screenshot(path=str(out/'03b-files-menu.png'),full_page=True)
    page.keyboard.press('Escape')
    page.locator('[data-page=logs]').click();page.wait_for_timeout(300)
    page.screenshot(path=str(out/'04-logs.png'),full_page=True)
    assert page.locator('.log-meta').count()==0
    assert page.locator('.title-row .subline').count()==0
    page.locator('#settings').click()
    assert page.locator('[data-history-backup=true]').count()==1
    page.screenshot(path=str(out/'05-settings.png'),full_page=True)
    assert page.locator('.inline-info').count()==1
    assert page.locator('.settings-section .history-footnote').count()==0
    page.locator('.modal-content').evaluate('(el)=>{el.scrollTop=el.scrollHeight}')
    page.wait_for_timeout(90)
    assert page.locator('[data-history-backup=true]').is_visible()
    page.locator('.inline-info summary').click()
    assert page.locator('.inline-info-body').is_visible()
    page.screenshot(path=str(out/'05d-settings-info-open.png'),full_page=True)
    page.locator('.inline-info summary').click()
    page.screenshot(path=str(out/'05c-settings-backup.png'),full_page=True)
    page.locator('[data-history-backup=false]').click()
    assert page.locator('[data-history-backup=false]').get_attribute('aria-pressed')=='true'
    page.locator('.modal-footer').get_by_text('保存').click()
    assert page.evaluate('state.settings.historyBackup') is False
    page.locator('#settings').click()
    assert page.locator('[data-history-backup=false]').get_attribute('aria-pressed')=='true'
    page.locator('[data-action="modal-close"]').first.click()
    page.set_viewport_size({'width':1366,'height':768})
    page.locator('#settings').click()
    page.screenshot(path=str(out/'05b-settings-1366x768.png'),full_page=True)
    # Bottom save action remains in view.
    assert page.locator('.modal-footer').bounding_box()['y'] < 768
    page.locator('[data-action="modal-close"]').first.click()
    page.evaluate("applyLanguage('en')")
    page.locator('[data-page=overview]').click()
    page.locator('[data-action=usage-history]').click()
    page.wait_for_timeout(220)
    assert page.locator('[data-history-period=month]').inner_text()=='Monthly'
    page.screenshot(path=str(out/'06-history-english.png'),full_page=True)
    assert not errors,errors
    browser.close()
print('PASS: history day/month/year, pagination & drilldown, backup, English, five pages, small viewport')
