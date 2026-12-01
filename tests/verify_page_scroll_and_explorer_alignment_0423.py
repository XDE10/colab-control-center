"""Offline Chromium regression: desktop main-page scroll and two file-pane alignment."""
from pathlib import Path
import os,re,base64,json
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
web=root/'src/colab_control/web'
out=root/'previews';out.mkdir(exist_ok=True)
markup=(web/'index.html').read_text().replace('__COLAB_TOKEN__','preview-token')
markup=re.sub(r'<script[^>]+src="/[^>]+></script>', '', markup)
markup=re.sub(r'<link[^>]+href="/app.css"[^>]*>', '', markup)
mock=(root/'tests/render_release_048.py').read_text().split("mock=r'''",1)[1].split("'''",1)[0]
mock=mock.replace("version:'0.4.8'", "version:'0.4.23'")
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True,executable_path=os.environ.get('CHROMIUM_EXECUTABLE','/usr/bin/chromium'),args=['--no-sandbox','--disable-web-security'])
 page=browser.new_page(viewport={'width':1380,'height':640},device_scale_factor=1)
 errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.set_content(markup,wait_until='domcontentloaded')
 page.add_style_tag(content=(web/'app.css').read_text());page.add_script_tag(content=mock);page.add_script_tag(content=(web/'i18n.js').read_text());page.add_script_tag(content=(web/'app.js').read_text())
 logo='data:image/svg+xml;base64,'+base64.b64encode((web/'colab-logo.svg').read_bytes()).decode();page.evaluate('(logo)=>document.querySelector(".brand-mark img").src=logo',logo)
 page.wait_for_timeout(450)
 def metrics():
  return page.evaluate('''()=>{let a=document.querySelector('#main'),s=document.querySelector('.main-shell'),p=document.querySelector('.app-layout');return {top:a.scrollTop,client:a.clientHeight,scroll:a.scrollHeight,rect:a.getBoundingClientRect().toJSON(),shell:s.getBoundingClientRect().toJSON(),app:p.getBoundingClientRect().toJSON(),overflow:getComputedStyle(a).overflowY,scrollbar:getComputedStyle(a).scrollbarWidth,webkit:getComputedStyle(a,'::-webkit-scrollbar').display,width:document.documentElement.scrollWidth, viewport:innerWidth}}''')
 def go(name):page.evaluate(f"go('{name}')");page.wait_for_timeout(100)
 def screen(name):page.screenshot(path=str(out/name),full_page=False)
 def wheel():
  box=page.locator('#main').bounding_box(); page.mouse.move(box['x']+box['width']*0.65,box['y']+min(150,box['height']*.35));page.mouse.wheel(0,600);page.wait_for_timeout(350)
 # strict desktop regression: previously app grid expanded to 754px at 640px viewport and main refused to scroll
 for width,height in [(1380,640),(1440,620),(1366,768),(1024,650),(600,470),(360,520)]:
  page.set_viewport_size({'width':width,'height':height});go('overview');page.evaluate("document.querySelector('#main').scrollTop=0")
  if width==1380: screen('00-overview-top-1380x640.png')
  before=metrics();assert before['rect']['bottom']<=height+1,(width,height,before)
  assert before['shell']['bottom']<=height+1,(width,height,before)
  assert before['width']<=width+1,(width,height,before)
  assert before['scrollbar']=='none' and before['webkit']=='none'
  if before['scroll']>before['client']+10:
   wheel();after=metrics();assert after['top']>15,(width,height,before,after)
   page.locator('#main').evaluate('el=>el.scrollTop=0');page.locator('#main').focus();was=metrics()['top'];page.keyboard.press('PageDown');page.wait_for_timeout(240)
   assert metrics()['top']>was,(width,height,'keydown',metrics(),was)
  print('SCROLL',width,height,json.dumps(before,ensure_ascii=False)[:350])
  if width==1380: screen('01-overview-scrolled-1380x640.png')
  if width==600:screen('02-overview-scrolled-600x470.png')
 # screenshots of aligned file panes without sessions
 page.set_viewport_size({'width':1380,'height':640});go('files');page.evaluate("document.querySelector('#main').scrollTop=0")
 page.evaluate("state.sessions=[];state.selected='';state.endpoint='';state.localFiles=[];state.files=[];state.localFileError='';state.fileError='';state.localPath='/home/xde10/projects';render();renderHeader()")
 page.wait_for_timeout(100)
 loc=page.evaluate('''()=>{let sels=['.explorer-pane[data-side="local"] .explorer-head','.explorer-pane[data-side="remote"] .explorer-head','.explorer-pane[data-side="local"] .explorer-navigation','.explorer-pane[data-side="remote"] .explorer-navigation','.explorer-pane[data-side="local"] .explorer-scroller','.explorer-pane[data-side="remote"] .explorer-empty','.explorer-pane[data-side="local"] .muted-empty'];return Object.fromEntries(sels.map(s=>{let e=document.querySelector(s),r=e.getBoundingClientRect();return [s,{top:r.top,bottom:r.bottom,cy:r.top+r.height/2}]}))}''')
 # The upper panels and vertical empty-state text should line up.
 items=list(loc.values());assert abs(items[0]['bottom']-items[1]['bottom'])<=1,loc
 assert abs(items[2]['bottom']-items[3]['bottom'])<=1,loc
 assert abs(items[5]['cy']-items[6]['cy'])<=5,loc
 print('ALIGN EMPTY',loc);screen('03-files-aligned-no-session-1380x640.png')
 # When connected, make sure list starts at the same vertical coordinate.
 page.evaluate('''()=>{state.sessions=[{name:'sample-t4',endpoint:'vm-test-0423',hardware:'T4',status:'IDLE'}];state.selected='sample-t4';state.endpoint='vm-test-0423';state.localFiles=[];state.files=[];render();renderHeader();}''')
 page.wait_for_timeout(100)
 a=page.locator('.explorer-scroller').evaluate_all('es=>es.map(e=>e.getBoundingClientRect().top)')
 assert len(a)==2 and abs(a[0]-a[1])<=1,('connected top alignment',a)
 blanks=page.locator('.explorer-scroller .muted-empty').evaluate_all('es=>es.map(e=>{let r=e.getBoundingClientRect();return r.top+r.height/2})')
 assert len(blanks)==2 and abs(blanks[0]-blanks[1])<=5,('connected empty center',blanks)
 print('ALIGN CONNECTED',a,blanks);screen('04-files-aligned-connected-1380x640.png')
 # Populate both lists and assert row starts align as well.
 page.evaluate('''()=>{state.localFiles=[{name:'data',is_dir:true},{name:'train.py',is_dir:false}];state.files=[{name:'results',is_dir:true},{name:'checkpoint.pt',is_dir:false}];render();}''');page.wait_for_timeout(100)
 rows=page.locator('.explorer-pane .explorer-row').evaluate_all('es=>es.map(e=>e.getBoundingClientRect().top)')
 assert abs(rows[0]-rows[2])<=2,('populated list alignment',rows)
 screen('05-files-aligned-populated-1380x640.png')
 # Verify bottom of all pages remains reachable with hidden bars when reduced height
 page.set_viewport_size({'width':1024,'height':520})
 for key in ('overview','sessions','files','logs'):
  go(key);page.evaluate("document.querySelector('#main').scrollTop=0");m=metrics();assert m['rect']['bottom']<=521,(key,m)
  if m['scroll']>m['client']+15:
   wheel(); assert metrics()['top']>0,(key,metrics())
  assert m['width']<=1025,(key,m)
  screen(f'06-page-{key}-1024x520.png')
 print('PAGE ERRORS',errors);assert not errors,errors
 browser.close()
