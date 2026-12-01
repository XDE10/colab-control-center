"""Optional, bounded remote GPU collector installed once per live runtime.

Runs independently of the Jupyter kernel, writes metrics ONLY to temporary /content,
never touches Google Drive, and runs until the VM is terminated. The UI reads JSON with
`colab download` (Contents API) so sampling remains responsive during training.
"""
from __future__ import annotations

AGENT_FILE = '/content/.colab-control/metrics.json'
AGENT_MAX_BYTES = 16 * 1024
AGENT_CODE = r'''
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

root = Path('/content/.colab-control')
root.mkdir(parents=True, exist_ok=True)
lock_file = (root / 'monitor.lock').open('w')
try:
    fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    raise SystemExit(0)

while True:
    data = {'sampled_at': time.time()}
    try:
        import psutil
        mem = psutil.virtual_memory()
        data.update(cpu_percent=psutil.cpu_percent(interval=0.1),
                    ram_used_gib=round(mem.used / 1073741824, 2),
                    ram_total_gib=round(mem.total / 1073741824, 2))
    except Exception:
        pass
    try:
        disk = shutil.disk_usage('/content')
        data.update(disk_used_gib=round(disk.used / 1073741824, 2),
                    disk_total_gib=round(disk.total / 1073741824, 2))
    except Exception:
        pass
    try:
        result = subprocess.run(['nvidia-smi','--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu',
                                 '--format=csv,noheader,nounits'], timeout=3, text=True, capture_output=True)
        if result.returncode == 0 and result.stdout.strip():
            row = [x.strip() for x in result.stdout.splitlines()[0].split(',')]
            if len(row) >= 5:
                data['gpu_name'] = row[0]
                for key, value in zip(('gpu_percent','vram_used_mib','vram_total_mib','gpu_temp_c'), row[1:5]):
                    try: data[key] = float(value)
                    except ValueError: pass
    except Exception:
        pass
    try:
        tmp = root / ('metrics.' + str(os.getpid()) + '.tmp')
        tmp.write_text(json.dumps(data), encoding='utf-8')
        os.replace(tmp, root / 'metrics.json')
    except Exception:
        pass
    time.sleep(3)
'''.strip()

# Script creation is invoked only when the kernel is IDLE and the user opened
# the monitoring dashboard. A separate Python process keeps sampling afterwards.
AGENT_BOOTSTRAP = f'''import os, subprocess, sys
from pathlib import Path
root=Path('/content/.colab-control')
root.mkdir(parents=True, exist_ok=True)
script=root/'monitor_agent.py'
script.write_text({AGENT_CODE!r},encoding='utf-8')
subprocess.Popen([sys.executable,str(script)], stdin=subprocess.DEVNULL,
                 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                 close_fds=True,start_new_session=True,cwd='/content')
print('CCC_MONITOR_STARTED')
'''
