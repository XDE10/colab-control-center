"""Drive integration modes, without sharing or rewriting OAuth credentials.

The official mode uses the first-party `colab drivemount` workflow.
The optional custom mode is specifically the user-installed `colab-drive` script,
which manages an rclone FUSE mount at /content/mydrive.
"""
from __future__ import annotations

OFFICIAL = 'official'
CUSTOM = 'custom'
OFFICIAL_ROOT = '/content/drive/MyDrive'
CUSTOM_ROOT = '/content/mydrive'


def validate_drive_mode(value: object) -> str:
    if value not in {OFFICIAL, CUSTOM}:
        raise ValueError('不支持的网盘模式')
    return str(value)


def root_for_mode(mode: str) -> str:
    return OFFICIAL_ROOT if validate_drive_mode(mode) == OFFICIAL else CUSTOM_ROOT


def mount_point_for_mode(mode: str) -> str:
    return '/content/drive' if validate_drive_mode(mode) == OFFICIAL else CUSTOM_ROOT
