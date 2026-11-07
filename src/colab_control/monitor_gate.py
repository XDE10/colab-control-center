"""Strict telemetry requirements for starting GPU training.

Data freshness is based on the *source timestamp*, never on HTTP arrival time.
"""
from __future__ import annotations

import math
import time


def _valid_number(value, *, min_value=0, max_value=None) -> bool:
    try:
        if isinstance(value, bool):
            return False
        number = float(value)
        return math.isfinite(number) and number >= min_value and (max_value is None or number <= max_value)
    except (ValueError, TypeError):
        return False


def validate_monitor_sample(sample, timestamp: float, hardware: str, *, now: float | None = None) -> None:
    """Reject missing, stale, out-of-range and incomplete VM telemetry."""
    from .backend import CliError
    if now is None:
        now = time.time()
    if not _valid_number(timestamp, min_value=1) or now - timestamp > 12 or timestamp > now + 3:
        raise CliError('监控采样过期或时间戳异常（要求 12 秒内）')
    if not _valid_number(sample.cpu_percent, max_value=100):
        raise CliError('缺少有效 CPU 使用率')
    for prefix in ('ram', 'disk'):
        used, total = getattr(sample, prefix + '_used_gib'), getattr(sample, prefix + '_total_gib')
        if not _valid_number(total, min_value=0.01) or not _valid_number(used, max_value=total):
            raise CliError(f'{prefix.upper()} 数据不可用或异常')
    if hardware.upper() not in {'CPU', 'NONE'}:
        if not sample.gpu_name or not isinstance(sample.gpu_name, str):
            raise CliError('未读取到 GPU 型号')
        if not _valid_number(sample.gpu_percent, max_value=100):
            raise CliError('未读取到有效 GPU 利用率')
        if not _valid_number(sample.vram_total_mib, min_value=128):
            raise CliError('未读取到显存总量')
        if not _valid_number(sample.vram_used_mib, max_value=sample.vram_total_mib):
            raise CliError('显存占用异常')
        # This threshold indicates lack of room for a *new* training process.
        if sample.vram_total_mib - sample.vram_used_mib < 256:
            raise CliError('GPU 剩余显存不足 256 MiB，请检查已有进程')
