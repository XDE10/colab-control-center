"""Verify every real scrolling surface without showing scrollbar chrome.

Chromium renders the actual application with simulated CLI data; this test
never connects to a real Colab account. Run: python tests/verify_hidden_scrollbars_0422.py
"""
from pathlib import Path
import base64
import os
import re
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
web=root/'src/colab_control/web'
out=root/'previews'
out.mkdir(exist_ok=True)
html=(web/'index.html').read_text().replace('__COLAB_TOKEN__','offline-scroll-regression')
html=re.sub(r'<script[^>]+src="/[^>]+></script>', '', html)
html=re.sub(r'<link[^>]+href="/app.css"[^>]*>', '', html)
raw=(root/'tests/render_release_048.py').read_text().split("mock=r'''",1)[1].split("'''",1)[0]
mock=raw.replace("version:'0.4.8'", "version:'0.4.22'")
mock=mock.replace("else if(p==='/api/monitor/health')", r'''else if(p==='/api/history') {
    data={period:q.get('period')||'day',page:0,pages:1,total:40,rows:Array.from({length:40},(_,i)=>({date:`2026-10-${String((i%30)+1).padStart(2,'0')}`,session_count:2,active_seconds:3300,session_seconds:3900,cu_used:1.35,sessions:[]}))};
  } else if(p==='/api/monitor/health')''')

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM_EXECUTABLE','/usr/bin/chromium'),args=['--no-sandbox','--disable-web-security'])
    page=browser.new_page(viewport={'width':600,'height':470},device_scale_factor=1)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.set_content(html,wait_until='domcontentloaded')
    page.add_style_tag(content=(web/'app.css').read_text())
    page.add_script_tag(content=mock)
    page.add_script_tag(content=(web/'i18n.js').read_text())
    page.add_script_tag(content=(web/'app.js').read_text())
    logo='data:image/svg+xml;base64,'+base64.b64encode((web/'colab-logo.svg').read_bytes()).decode()
    page.evaluate('(logo)=>{document.querySelector(".brand-mark img").src=logo}',logo)
    page.wait_for_timeout(700)
    def info(sel):
        return page.locator(sel).first.evaluate('''el=>({top:el.scrollTop,left:el.scrollLeft,
            height:el.clientHeight,scrollHeight:el.scrollHeight,
            width:el.clientWidth,scrollWidth:el.scrollWidth,
            scrollbar:getComputedStyle(el).scrollbarWidth,
            webkitDisplay:getComputedStyle(el,'::-webkit-scrollbar').display,
            overflowX:getComputedStyle(el).overflowX,
            overflowY:getComputedStyle(el).overflowY})''')
    def hidden(sel):
        d=info(sel)
        assert d['scrollbar']=='none' and d['webkitDisplay']=='none',(sel,d)
        return d
    def mouse_wheel(sel,dy=700,dx=0):
        el=page.locator(sel).first
        el.hover(timeout=3000)
        el.scroll_into_view_if_needed(timeout=3000)
        box=el.bounding_box()
        assert box,(sel,'not visible')
        page.mouse.move(box['x']+min(box['width']/2,140),box['y']+min(box['height']/2,90))
        page.mouse.wheel(dx,dy)
        page.wait_for_timeout(240)
    def shot(name):
        page.screenshot(path=str(out/name),full_page=True)
        print(name)
    # 1. Page scrolling in a resized window, including keyboard PageDown.
    d=hidden('#main'); assert d['scrollHeight']>d['height']+300,d
    mouse_wheel('#main')
    assert info('#main')['top']>0,('main wheel',info('#main'))
    page.locator('#main').focus()
    before=info('#main')['top'];page.keyboard.press('PageDown');page.wait_for_timeout(150)
    assert info('#main')['top']>before,('main keyboard',before,info('#main'))
    shot('scroll-01-narrow-page.png')
    # 2. Settings modal with its fixed header/footer, scrolling middle content.
    page.locator('#settings').click()
    d=hidden('.modal-content');assert d['scrollHeight']>d['height']+40,('modal',d)
    mouse_wheel('.modal-content',1400)
    assert info('.modal-content')['top']>40,('modal wheel',info('.modal-content'))
    assert page.locator('.modal-footer').is_visible() or page.locator('.modal-header').is_visible()
    shot('scroll-02-settings-bottom.png')
    page.locator('[data-action="modal-close"]').first.click()
    # 3. File list scrolling: insert synthetic long file list in the actual pane.
    page.evaluate("go('files')")
    page.wait_for_timeout(240)
    page.locator('.explorer-scroller').first.evaluate('''el=>{el.innerHTML=Array.from({length:60},(_,i)=>
      `<div class="explorer-row"><span>checkpoint-${String(i+1).padStart(2,'0')}.safetensors</span></div>`).join('');el.scrollTop=0}''')
    d=hidden('.explorer-scroller');assert d['scrollHeight']>d['height']+200,d
    mouse_wheel('.explorer-scroller',920)
    assert info('.explorer-scroller')['top']>100,('files wheel',info('.explorer-scroller'))
    shot('scroll-03-files-bottom.png')
    # 4. Session dropdown when many sessions exist, visible without track.
    page.locator('#session-trigger').click()
    page.locator('#session-menu').evaluate('''el=>{el.insertAdjacentHTML('beforeend', Array.from({length:40},(_,i)=>
      `<button class="session-option" type="button">demo-session-${i+1}</button>`).join(''))}''')
    d=hidden('#session-menu');assert d['scrollHeight']>d['height']+200,d
    mouse_wheel('#session-menu',700)
    assert info('#session-menu')['top']>10,('dropdown wheel',info('#session-menu'))
    shot('scroll-04-session-picker.png')
    page.locator('#session-trigger').click()
    # 5. Logs: lots of output still scrolls independently.
    page.evaluate("go('logs')")
    page.wait_for_timeout(170)
    page.locator('#log-output').evaluate("el=>{el.textContent=Array.from({length:110},(_,i)=>'[train] batch '+i+' completed').join('\\n');el.scrollTop=0}")
    d=hidden('#log-output');assert d['scrollHeight']>d['height']+300,d
    mouse_wheel('#log-output',740)
    assert info('#log-output')['top']>20,('logs wheel',info('#log-output'))
    shot('scroll-05-long-logs.png')
    # 6. Daily usage history with many rows and a narrow horizontal overflow.
    page.evaluate("go('overview')");page.wait_for_timeout(100)
    page.locator('[data-action="usage-history"]').click()
    page.wait_for_timeout(260)
    d=hidden('#history-content'); assert d['scrollHeight']>d['height']+100 or info('.history-table-wrap')['scrollHeight']>info('.history-table-wrap')['height']+100,(d,info('.history-table-wrap'))
    mouse_wheel('.history-table-wrap',640)
    assert info('.history-table-wrap')['top']>30 or info('#history-content')['top']>30,('history vertical wheel',info('#history-content'),info('.history-table-wrap'))
    hidden('.history-table-wrap')
    shot('scroll-06-history-bottom.png')
    page.set_viewport_size({'width':360,'height':520})
    page.wait_for_timeout(150)
    w=hidden('.history-table-wrap')
    # On narrow screens, table remains horizontally scrollable even without a bar.
    assert w['scrollWidth']>w['width']+10,('history horizontal overflow expected',w)
    page.locator('.history-table-wrap').evaluate('el=>el.scrollLeft=0')
    mouse_wheel('.history-table-wrap',0,650)
    assert info('.history-table-wrap')['left']>0,('horizontal touchpad-like wheel',info('.history-table-wrap'))
    shot('scroll-07-history-horizontal.png')
    assert not errors,errors
    print('PASS: no visible scrollbars, page wheel + keyboard, modal, files, session picker, logs, history vertical+horizontal')
    browser.close()
