from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "src/colab_control/web"


def test_new_session_available_empty_and_nonempty():
    source = (WEB / "app.js").read_text(encoding="utf8")
    sessions = source.split("function showSessions()", 1)[1].split("function showFiles()", 1)[0]
    assert "emptyState('暂无活动会话', '', true)" in sessions
    assert '<div class="sessions-create-row">' in sessions
    assert 'data-action="new"' in sessions
    assert 'sessions-create-button' in sessions
    assert 'class="title-row"><h1>会话</h1>' in sessions
    assert "if(a==='new')openNew()" in source


def test_session_create_button_uses_theme_and_is_keyboard_focusable():
    css = (WEB / "app.css").read_text(encoding="utf8")
    assert '.sessions-create-button:hover' in css
    assert '.sessions-create-button:focus-visible' in css
    assert 'var(--panel-hover)' in css
