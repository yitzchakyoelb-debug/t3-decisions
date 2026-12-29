"""Run: python check_live.py load|task. Read-only checks of the running tool."""
import subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen

URL = "http://127.0.0.1:47391/"


def ps(cmd):
    return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True).stdout.strip()


def cpu():
    return float(ps("[string](Get-Process -Id (Get-NetTCPConnection -LocalPort 47391 -State Listen).OwningProcess).CPU"))


def get(_):
    t = time.time()
    urlopen(URL + "api", timeout=20).read()
    return time.time() - t


if sys.argv[1] == "load":      # like 60 open tabs that ask every 5 seconds
    a, t0 = cpu(), time.time()
    with ThreadPoolExecutor(12) as pool:
        took = []
        for _ in range(12):
            t = time.time()
            took += pool.map(get, range(12))
            time.sleep(max(0, 1 - (time.time() - t)))
    used = (cpu() - a) / (time.time() - t0)
    print(f"cpu {used:.2f} of one core, slowest answer {max(took):.2f}s")
    print("LOAD OK" if used < 0.2 and max(took) < 1.5 else "LOAD HIGH")
else:                          # Windows itself starts the tool again when it stops
    state = ps("(Get-ScheduledTask -TaskName 'T3 Decisions' -ErrorAction SilentlyContinue).State")
    print("WATCHED" if state == "Running" else f"NOT WATCHED ({state or 'no task'})")
