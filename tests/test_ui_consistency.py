from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / 'src/colab_control/web'

def test_history_help_removed_entirely():
    js=(WEB/'app.js').read_text(encoding='utf-8')
    block=js.split('async function openUsageHistory(){',1)[1].split('function selectUsageHistoryEntry(',1)[0]
    assert 'history-info' not in block
    assert '统计说明' not in block
    assert "api('/api/history/backup-status')" not in js[js.index('async function loadUsageHistory()'):js.index('async function openUsageHistory()')]

def test_all_cu_history_columns_left_aligned():
    css=(WEB/'app.css').read_text(encoding='utf-8')
    assert '.history-table th, .history-table td, .history-table .numeric { text-align:left; }' in css

def test_logs_empty_uses_log_icon():
    js=(WEB/'app.js').read_text(encoding='utf-8')
    block=js.split('function showLogs() {',1)[1].split('function render() {',1)[0]
    assert "${icon('log')}" in block
    assert "${icon('terminal')}" not in block
    html=(WEB/'index.html').read_text(encoding='utf-8')
    assert '<use href="#i-log"/>' in html

def test_training_button_not_hidden_with_unselected_session():
    js=(WEB/'app.js').read_text(encoding='utf-8')
    block=js.split('function showSessions() {',1)[1].split('function explorerRows(',1)[0]
    assert '<button class="btn primary" data-action="start-training"' in block
    assert 'disabled title="请先创建或选择会话"' in block
    assert "current()?'Colab 终端':'Ubuntu 终端'" in block
