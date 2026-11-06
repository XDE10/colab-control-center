"""Small, non-secret WSL preferences that survive changes of localhost port.

No tokens or credentials are accepted by this store.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import uuid

_ALLOWED = {
    'language': {'zh', 'en'},
    'theme': {'dark', 'light'},
    'driveMode': {'official', 'custom'},
    'refresh': {10, 20, 60},
    'gpuRefresh': {3, 5, 10},
    'historyBackup': {True, False},
}


def path() -> Path:
    return (Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')) /
            'colab-cli-control-center' / 'settings.json')


def validate(raw: object) -> dict:
    if not isinstance(raw, dict):
        raise ValueError('设置格式无效')
    if set(raw) - set(_ALLOWED):
        raise ValueError('不允许保存账户、凭据或其他非界面配置')
    for key, value in raw.items():
        if type(value) is not (bool if key == 'historyBackup' else int if key in {'refresh', 'gpuRefresh'} else str) or value not in _ALLOWED[key]:
            raise ValueError(f'设置项 {key} 不合法')
    return dict(raw)


def load() -> dict:
    file = path()
    if not file.is_file():
        return {}
    try:
        if file.stat().st_size > 4096:
            return {}
        return validate(json.loads(file.read_text(encoding='utf-8')))
    except (ValueError, OSError, json.JSONDecodeError, TypeError):
        return {}


def save(raw: object) -> dict:
    settings = validate(raw)
    file = path()
    file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = file.with_name('.settings-' + uuid.uuid4().hex + '.tmp')
    try:
        with temp.open('x', encoding='utf-8') as fh:
            fh.write(json.dumps(settings, ensure_ascii=False, indent=2) + '\n')
        temp.chmod(0o600)
        temp.replace(file)
        file.chmod(0o600)
    finally:
        temp.unlink(missing_ok=True)
    return settings
