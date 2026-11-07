"""Small, bounded, read-only remote probe via the existing `colab exec`.

Remote sampling is enabled by default, and skipped when the official CLI
reports that the selected session is busy. It touches the Python kernel,
so the user can disable it under Settings when running sensitive workloads.
"""
PROBE_CODE = r'''
import json as _j, os as _os, platform as _pl, shutil as _sh, subprocess as _sp
import importlib.metadata as _md
_d = {}
def _gib(_b):
    return round(_b / (1024 ** 3), 3)
try:
    import psutil as _ps
    _v = _ps.virtual_memory()
    _d.update(cpu_percent=_ps.cpu_percent(interval=0.15),
              ram_used_gib=_gib(_v.used), ram_total_gib=_gib(_v.total))
except Exception:
    try:
        _pages = _os.sysconf('SC_PHYS_PAGES')
        _size = _os.sysconf('SC_PAGE_SIZE')
        _d['ram_total_gib'] = _gib(_pages * _size)
    except Exception: pass
try:
    _du = _sh.disk_usage('/content')
    _d.update(disk_used_gib=_gib(_du.used), disk_total_gib=_gib(_du.total))
except Exception: pass
try:
    _d['drive_mounted'] = (_os.path.ismount('/content/mydrive') and
                          _os.path.isdir('/content/mydrive'))
except Exception: pass
try:
    _p = _sp.run(['nvidia-smi', '--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu',
                  '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=5)
    if _p.returncode == 0 and _p.stdout.strip():
        _a = [x.strip() for x in _p.stdout.splitlines()[0].split(',')]
        _d['gpu_name'] = _a[0]
        for _key, _value in zip(('gpu_percent', 'vram_used_mib', 'vram_total_mib', 'gpu_temp_c'), _a[1:]):
            try: _d[_key] = float(_value)
            except (ValueError, TypeError): pass
except Exception: pass
try: _d['python_version'] = _pl.python_version()
except Exception: pass
for _package, _key in [('torch','torch_version'), ('nvidia-cuda-runtime-cu12','cuda_version')]:
    try: _d[_key] = _md.version(_package)
    except Exception: pass
print('COLAB_MONITOR_JSON:' + _j.dumps(_d, ensure_ascii=True))
'''.strip()
