import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from colab_control.backend import DemoBackend
from colab_control.file_ops import entry_name
from colab_control.server import (build_handler, _download_content_disposition,
                                  validate_session_name, validate_remote_file)
from auth_helpers import auth_headers, pair_server, pairing_cookie
import pytest


def test_validate_paths_and_names():
    assert validate_session_name('model_01') == 'model_01'
    assert validate_remote_file('/content/train.py') == '/content/train.py'
    for x in ('/content', '/content/mydrive', '/content/drive/MyDrive', '/content/../etc/passwd'):
        with pytest.raises(ValueError): validate_remote_file(x)
    for x in ('a/b', '', '中文 空格', '../anything'):
        with pytest.raises(ValueError): validate_session_name(x)


def test_download_names_reject_header_metacharacters():
    unsafe = [f'report{chr(codepoint)}.txt' for codepoint in (
        *range(32), *range(127, 160)
    )] + ['report".txt', 'report;.txt']
    for name in unsafe:
        with pytest.raises(ValueError):
            entry_name(name)
        with pytest.raises(ValueError):
            validate_remote_file('/content/' + name)


def test_download_header_encodes_name_and_allowlists_fallback():
    header = _download_content_disposition('模型 final.pt')
    assert header == ('attachment; filename="download.pt"; '
                      "filename*=UTF-8''%E6%A8%A1%E5%9E%8B%20final.pt")
    injected = _download_content_disposition('report\r\nX-Injected: yes.txt')
    assert '\r' not in injected and '\n' not in injected
    assert 'filename="download.txt"' in injected
    assert '%0D%0A' in injected


@pytest.fixture
def server_url():
    server = ThreadingHTTPServer(('127.0.0.1',0), build_handler(DemoBackend(), 'secret', demo=True))
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        root=f'http://127.0.0.1:{server.server_port}'
        pair_server(root,'secret')
        yield root
    finally:
        server.shutdown()
        t.join(timeout=2)
        server.server_close()


def get(url):
    request = urllib.request.Request(url, headers=auth_headers(url))
    with urllib.request.urlopen(request,timeout=3) as r: return r.status, r.read(), r.headers


def test_web_serves_existing_assets(server_url):
    for p in ('/', '/app.css', '/app.js'):
        status,body,headers = get(server_url+p)
        assert status==200 and len(body)>100
        assert headers.get('Content-Security-Policy')
    status,body,_=get(server_url+'/api/bootstrap')
    data=json.loads(body)
    assert data['demo'] and data['drive_path']=='/content/drive/MyDrive'
    assert 'font_installed' in data


def test_web_reads_sessions_and_gpu(server_url):
    _,body,_=get(server_url+'/api/overview')
    data=json.loads(body)
    assert data['usage']['balance']==172.4
    assert data['sessions'][0]['hardware']=='G4'
    assert data['sessions'][0]['manageable'] is True
    _,body,_=get(server_url+'/api/metrics?session=training&endpoint=demo-endpoint')
    assert json.loads(body)['metrics']['vram_total_mib']==98304.0


def test_web_files_and_drive(server_url):
    _,body,_=get(server_url+'/api/files?session=training&endpoint=demo-endpoint&path=/content')
    assert any(x['name']=='mydrive' for x in json.loads(body)['files'])
    _,body,_=get(server_url+'/api/drive?session=training&endpoint=demo-endpoint')
    assert '挂载' in json.loads(body)['text']


def test_web_blocks_wrong_host(server_url):
    req=urllib.request.Request(server_url+'/api/bootstrap',headers={'Host':'evil.example'})
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req,timeout=3)
    assert err.value.code==403


def test_web_api_reads_require_paired_session(server_url):
    paths=('/api/auth/session',
           '/api/overview',
           '/api/local/download?directory=/tmp&name=secret',
           '/api/files/download?session=training&endpoint=demo-endpoint&path=/content/secret')
    cookie_only={'Cookie':auth_headers(server_url)['Cookie']}
    for path in paths:
        for headers in ({}, {'X-Colab-Token': 'secret'}, cookie_only):
            req=urllib.request.Request(server_url+path,headers=headers)
            with pytest.raises(urllib.error.HTTPError) as err:
                urllib.request.urlopen(req,timeout=3)
            assert err.value.code==403
    status,body,_=get(server_url+'/api/overview')
    assert status==200 and json.loads(body)['sessions']


def test_disclosed_header_cannot_authorize_exec(server_url):
    request=urllib.request.Request(server_url+'/api/exec',method='POST',
        headers={'X-Colab-Token':'secret','Content-Type':'application/json'},
        data=b'{"session":"training","endpoint":"demo-endpoint","code":"print(1)"}')
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(request,timeout=3)
    assert err.value.code==403


def test_pairing_is_one_time_and_not_disclosed(server_url):
    with urllib.request.urlopen(server_url+'/',timeout=3) as response:
        page=response.read()
    assert b'secret' not in page and b'__COLAB_TOKEN__' not in page
    cookie=pairing_cookie(server_url)
    assert 'HttpOnly' in cookie and 'SameSite=Strict' in cookie and 'Path=/' in cookie
    _,session_body,_=get(server_url+'/api/auth/session')
    assert json.loads(session_body)['ok'] is True
    replay=urllib.request.Request(server_url+'/api/auth/pair',method='POST',
        headers={'Content-Type':'application/json'},data=b'{"pairing_token":"secret"}')
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(replay,timeout=3)
    assert err.value.code==403


def test_web_demo_blocks_writes(server_url):
    req=urllib.request.Request(server_url+'/api/sessions/stop', method='POST',
         headers=auth_headers(server_url,{'Content-Type':'application/json'}),
         data=b'{"session":"training","endpoint":"demo-endpoint"}')
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req,timeout=3)
    assert err.value.code == 400


def test_web_csrf(server_url):
    req=urllib.request.Request(server_url+'/api/sessions/stop', method='POST',
         headers=auth_headers(server_url,{'X-Colab-CSRF':'bad','Content-Type':'application/json'}),
         data=b'{"session":"training"}')
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req,timeout=3)
    assert err.value.code==403


def test_metrics_get_is_read_only_and_bootstrap_is_authenticated():
    from colab_control.backend import CliError
    class MissingMonitorBackend(DemoBackend):
        def __init__(self):
            super().__init__()
            self.calls=[]
        def sessions(self):
            self.calls.append('sessions')
            return super().sessions()
        def monitor_read(self, name):
            self.calls.append('monitor_read')
            raise CliError('missing')
        def monitor_start(self, name):
            self.calls.append('monitor_start')

    backend=MissingMonitorBackend()
    server=ThreadingHTTPServer(('127.0.0.1',0),build_handler(backend,'secret',demo=False))
    runner=threading.Thread(target=server.serve_forever,daemon=True);runner.start()
    root=f'http://127.0.0.1:{server.server_port}'
    try:
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(root+'/api/metrics?session=training&endpoint=demo-endpoint',timeout=3)
        assert err.value.code==403 and backend.calls==[]
        pair_server(root,'secret')
        _,body,_=get(root+'/api/metrics?session=training&endpoint=demo-endpoint')
        assert json.loads(body)['needs_bootstrap'] is True
        assert 'monitor_start' not in backend.calls
        start=urllib.request.Request(root+'/api/monitor/start',method='POST',
            data=b'{"session":"training","endpoint":"demo-endpoint"}',
            headers=auth_headers(root,{'Content-Type':'application/json'}))
        with urllib.request.urlopen(start,timeout=3) as response:
            assert json.load(response)['skipped'] is True
        assert backend.calls[-1]=='monitor_start'
    finally:
        server.shutdown();runner.join(timeout=2);server.server_close()


def test_browser_authenticates_api_reads_and_downloads(server_url):
    _,app,_=get(server_url+'/app.js')
    source=app.decode('utf-8')
    assert "'X-Colab-Client': clientToken, 'X-Colab-CSRF': csrf" in source
    assert "await establishSession();" in source
    assert "body:JSON.stringify({pairing_token:pairingToken})" in source
    assert "if (opts.method === 'POST')" not in source
    assert source.count('headers:authenticatedHeaders()') == 3
    assert "api('/api/monitor/start', {method:'POST'" in source


def test_web_includes_appearance_and_translations(server_url):
    for asset in ('/i18n.js', '/appearance.js'):
        status, body, headers = get(server_url + asset)
        assert status == 200
        assert b'localStorage' in body or b'CCC' in body
        assert headers.get('Content-Type', '').startswith('text/javascript')


def test_language_switcher_and_theme_button_in_assets(server_url):
    _, html_body, _ = get(server_url + '/')
    _, js_body, _ = get(server_url + '/app.js')
    _, css_body, _ = get(server_url + '/app.css')
    assert b'id="theme-toggle"' in html_body
    assert b'id="i-sun"' in html_body and b'id="i-moon"' in html_body
    assert b'data-language' in js_body and b'data-drive' in js_body
    assert b'applyTheme' in js_body and b'applyLanguage' in js_body
    assert b'[data-theme="light"]' in css_body
    assert b'Anthropic Sans' in css_body


def test_javascript_locale_dictionary_with_node():
    import shutil, subprocess
    from pathlib import Path
    if not shutil.which('node'):
        pytest.skip('Node is not installed')
    source = Path(__file__).resolve().parents[1] / 'src/colab_control/web/i18n.js'
    script = '''
    global.window={};global.document={documentElement:{lang:'en'}};
    require(process.argv[1]);
    const dict=window.CCCi18n;
    if(dict.convert('总览')!=='Overview')process.exit(1);
    if(dict.convert('文件')!=='Files')process.exit(2);
    if(dict.convert('选择 training')!=='Select training')process.exit(3);
    if(dict.convert('设置','zh')!=='设置')process.exit(4);
    if(dict.convert('G4')!=='G4')process.exit(5);
    '''
    result = subprocess.run(['node', '-e', script, str(source)], text=True,
                            capture_output=True, timeout=8)
    assert result.returncode == 0, result.stderr


def test_font_install_action_is_local_and_auth_protected(monkeypatch, tmp_path):
    import colab_control.server as web_server
    import colab_control.fonts as font_module
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path))
    called = []
    def fake_install():
        called.append(True)
        directory = font_module.font_directory()
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / 'anthropic-sans.woff2'
        path.write_bytes(b'wOF2' + b'FONT' * 2000)
        return path, '字体安装成功'
    monkeypatch.setattr(web_server, 'install_anthropic_sans', fake_install)
    server = ThreadingHTTPServer(('127.0.0.1', 0), build_handler(DemoBackend(), 'token', demo=False))
    runner = threading.Thread(target=server.serve_forever, daemon=True)
    runner.start()
    try:
        root=f'http://127.0.0.1:{server.server_port}'
        pair_server(root,'token')
        endpoint=root+'/api/font/install'
        bad=urllib.request.Request(endpoint, method='POST', data=b'{}',
                                   headers=auth_headers(root,{'X-Colab-CSRF':'wrong','Content-Type':'application/json'}))
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(bad, timeout=3)
        assert err.value.code==403 and not called
        req=urllib.request.Request(endpoint, method='POST', data=b'{}',
                                   headers=auth_headers(root,{'Content-Type':'application/json'}))
        with urllib.request.urlopen(req, timeout=3) as response:
            body=json.load(response)
        assert body['font_installed'] and len(called)==1
    finally:
        server.shutdown(); runner.join(timeout=2); server.server_close()


def test_escape_only_dismisses_overlays(server_url):
    _, script, _ = get(server_url + '/app.js')
    assert b"event.key==='Escape'" in script
    assert b"modal('\xe9\x80\x80\xe5\x87\xba\xe6\x8e\xa7\xe5\x88\xb6\xe5\x8f\xb0'" not in script
    assert b"/api/exit" not in script


def test_drive_modes(server_url):
    _,body,_=get(server_url+'/api/bootstrap')
    assert json.loads(body)['drive_modes']==['official','custom']
    _,body,_=get(server_url+'/api/drive?session=training&endpoint=demo-endpoint&drive_mode=custom')
    assert json.loads(body)['text']
    with pytest.raises(urllib.error.HTTPError) as err:
        get(server_url+'/api/drive/watch')
    assert err.value.code==400


def test_new_brand_is_served_and_session_picker_is_not_disabled_forever(server_url):
    _, body, _ = get(server_url + '/')
    text = body.decode('utf-8')
    assert 'colab-logo.svg' in text
    from colab_control import __version__
    assert f'favicon.svg?v={__version__}' in text
    _, logo, headers = get(server_url + '/colab-logo.svg')
    assert b'#E8710A' in logo and b'#F9AB00' in logo
    assert headers.get('Content-Type', '').startswith('image/svg+xml')
    _, favicon, favicon_headers = get(server_url + '/favicon.svg')
    assert favicon == logo
    assert favicon_headers.get('Content-Type', '').startswith('image/svg+xml')
    _, app, _ = get(server_url + '/app.js')
    script = app.decode('utf-8')
    assert "$('#session-picker').hidden = !available.length;" in script
    assert "trigger.disabled = false" in script
    assert '<div class="section-top"><h2>会话</h2>' not in script.split('function showSessions()')[0]

def test_new_settings_and_local_shell_endpoint(server_url):
    _, app, _ = get(server_url + '/app.js')
    source=app.decode('utf-8')
    assert 'data-drive="official"' in source and 'data-drive="custom"' in source
    assert "'/api/terminal/local'" in source
    assert '打开 Ubuntu 终端' in source

def test_wsl_shell_without_session(monkeypatch):
    import colab_control.workspace as w
    monkeypatch.setenv('WSL_DISTRO_NAME','Ubuntu')
    monkeypatch.setattr(w.shutil,'which',lambda n: None)
    info = w.open_wsl_shell()
    assert info['opened'] is False and info['command'] == 'wsl.exe -d Ubuntu'
    monkeypatch.setenv('WSL_DISTRO_NAME','bad;name')
    with pytest.raises(ValueError): w.open_wsl_shell()
