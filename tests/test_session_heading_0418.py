"""Session heading is typographically clean; provenance remains in session rows."""
from pathlib import Path

WEB=Path(__file__).resolve().parents[1]/"src"/"colab_control"/"web"

def test_session_heading_has_no_help_symbol():
    js=(WEB/"app.js").read_text()
    start=js.index("function showSessions()")
    end=js.index("function explorerRows(",start)
    markup=js[start:end]
    assert '<div class="title-row"><h1>会话</h1></div>' in markup
    assert 'session-origin-guide' not in markup
    assert 'session-heading' not in markup
    assert 'session-origin' in markup
    assert 'sessionOriginTitle(s)' in markup
