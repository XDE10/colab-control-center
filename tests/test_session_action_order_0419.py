from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "src" / "colab_control" / "web"


def test_environment_terminal_training_are_ordered_rightmost():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    block = js.split('function showSessions() {', 1)[1].split('function explorerRows(', 1)[0]
    actions = block.split('class="runtime-action-buttons"', 1)[1]
    assert actions.index('class="environment-menu"') < actions.index("'open-console':'open-wsl'")
    assert actions.index("'open-console':'open-wsl'") < actions.index('data-action="start-training"')
    assert 'data-action="start-training"' in actions.split('current()?',1)[-1]


def test_terminal_fallback_and_right_alignment_retained():
    js = (WEB / "app.js").read_text(encoding="utf-8")
    css = (WEB / "app.css").read_text(encoding="utf-8")
    block = js.split('function showSessions() {', 1)[1].split('function explorerRows(', 1)[0]
    assert "current()?'Colab 终端':'Ubuntu 终端'" in block
    assert "current()?'open-console':'open-wsl'" in block
    assert 'current()?`<button class="btn primary" data-action="start-training"' in block
    assert '.runtime-action-buttons{display:flex;align-items:center;justify-content:flex-end;' in css
