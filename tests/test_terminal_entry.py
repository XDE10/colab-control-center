"""The UI has only one general terminal-launch action, in Sessions."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'src/colab_control/web'


def test_terminal_launch_only_in_session_tools():
    js=(ROOT/'app.js').read_text('utf-8')
    start=js.index('function showSessions()')
    end=js.index('function showFiles()')
    sessions=js[start:end]
    logs=js[js.index('function showLogs()'):js.index('function render()')]
    assert sessions.count('terminal-launch')==1
    assert "'open-console':'open-wsl'" in sessions
    assert 'open-console' not in logs and 'open-wsl' not in logs
    assert 'terminal-launch' not in logs
    assert '打开 Ubuntu 终端' not in logs


def test_logs_navigation_uses_distinct_log_icon():
    html=(ROOT/'index.html').read_text('utf-8')
    assert '<symbol id="i-log"' in html
    assert '<button class="nav-item" data-page="logs"><svg class="ico"><use href="#i-log"/></svg><span>日志</span></button>' in html
