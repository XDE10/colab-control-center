"""Regression checks for refresh semantics, terminal launch, and cache timeouts."""
from pathlib import Path
import pytest
from colab_control.backend import ColabBackend, CliError, CommandResult
from colab_control.workspace import terminal_launch_args, open_wsl_console, open_wsl_shell


WEB = Path(__file__).resolve().parents[1] / 'src/colab_control/web/app.js'


def test_one_refresh_button_per_page_and_context_aware_behavior():
    source = WEB.read_text(encoding='utf-8')
    assert 'async function refreshCurrentPage(forceProbe = false)' in source
    assert "$('#refresh').addEventListener('click',()=>refreshCurrentPage(true));" in source
    assert "if (page==='files' && state.page==='files')" in source
    assert "if (page==='logs' && state.page==='logs')" in source
    assert 'data-action="logs-refresh"' not in source
    assert 'data-action="files-refresh"' not in source
    assert 'class="icon-button session-restart"' in source
    assert 'data-action="restart"' in source
    assert 'log-panel' in source
    log_section = source.split('function showLogs()')[1].split('function render()')[0]
    assert 'open-wsl' not in log_section
    assert 'open-console' not in log_section


def test_terminal_targets_named_wsl_distro_and_keeps_errors_visible():
    command = terminal_launch_args('train', 'Ubuntu-24.04', binary='wt.exe')
    assert command[:4] == ['wt.exe', '-w', '0', 'new-tab']
    assert '--suppressApplicationTitle' in command
    assert command[command.index('--title')+1] == 'Ubuntu-24.04 · Colab'
    assert command[command.index('-d')+1] == 'Ubuntu-24.04'
    assert 'colab console -s train' in command[-1]
    assert 'exec /bin/bash -l' in command[-1] or 'exec /usr/bin/zsh -l' in command[-1] or 'exec /bin/zsh -l' in command[-1]
    with pytest.raises(ValueError):
        terminal_launch_args('bad;session', 'Ubuntu')


def test_local_terminal_launch_specifies_dist_and_title(monkeypatch):
    import colab_control.workspace as w
    launches = []
    class Dummy:
        pass
    monkeypatch.setenv('WSL_DISTRO_NAME', 'Ubuntu-24.04')
    monkeypatch.setattr(w.shutil, 'which', lambda value: 'wt.exe')
    monkeypatch.setattr(w.subprocess, 'Popen', lambda cmd, **kwargs: launches.append(cmd) or Dummy())
    info = open_wsl_shell()
    assert info['opened'] is True
    assert info['command'] == 'wsl.exe -d Ubuntu-24.04'
    assert 'Ubuntu-24.04' in launches[0]
    assert '--suppressApplicationTitle' in launches[0]
    launches.clear()
    info = open_wsl_console('train')
    assert info['opened'] is True
    assert 'colab console -s train' in launches[0][-1]


def test_model_cache_is_no_longer_a_runtime_operation():
    backend=ColabBackend()
    assert not hasattr(backend,'configure_model_cache')
    assert not hasattr(backend,'model_cache_discover')

def test_cache_ui_is_removed_with_no_duplicate_drive_selection():
    source=WEB.read_text(encoding='utf-8')
    assert '模型缓存' not in source
    assert 'data-action="model-cache"' not in source
    assert "'/api/cache/setup'" not in source
    assert 'modal-inline-error' in source

def test_model_cache_server_route_removed():
    server=(WEB.parents[1]/'server.py').read_text(encoding='utf-8')
    assert '/api/model-cache/discover' not in server
    assert '/api/cache/setup' not in server

