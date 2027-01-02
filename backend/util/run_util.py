import fcntl
import json
import os
import struct
import subprocess
import sys
import time
from datetime import datetime, timedelta

from settings.config import config, BASE_DIR

def get_cron() -> str:
    '''Schedule from the runs page, or from the template if it was never saved'''
    if not config.RUN_EVERY_HOURS:
        return config.BACKEND_CRON
    hour, minute = config.RUN_START.split(":")
    hours = sorted((int(hour) + h) % 24 for h in range(0, 24, config.RUN_EVERY_HOURS))
    return f"{int(minute)} {','.join(str(h) for h in hours)} * * *"

def update_cron() -> None:
    '''cron sees the change by itself, no restart needed'''
    job = f"{get_cron()} cd {BASE_DIR} && {sys.executable} -m backend.clearerr > /proc/1/fd/1 2>&1\n"
    subprocess.run(["crontab", "-"], input=job, text=True, check=True)

def get_next_run() -> datetime | None:
    if not config.RUN_EVERY_HOURS:
        return None
    now = datetime.now()
    hour, minute = config.RUN_START.split(":")
    next_run = now.replace(hour=int(hour), minute=int(minute), second=0, microsecond=0) - timedelta(days=1)
    while next_run <= now:
        next_run += timedelta(hours=config.RUN_EVERY_HOURS)
    return next_run

def start_run() -> None:
    subprocess.Popen([sys.executable, "-m", "backend.clearerr"], cwd=BASE_DIR)

def lock_run():
    '''Only one run at a time, None if there already is one. The lock is gone when the process ends'''
    lock = open(config._LOCK_PATH, "w")
    try:
        fcntl.lockf(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return None
    return lock

def is_running() -> bool:
    if not os.path.exists(config._LOCK_PATH):
        return False
    # only ask about the lock. taking it here could make a scheduled run skip
    with open(config._LOCK_PATH) as f:
        lock = struct.pack("hhqqi", fcntl.F_WRLCK, os.SEEK_SET, 0, 0, 0)
        lock = fcntl.fcntl(f, fcntl.F_GETLK, lock)
    return struct.unpack("hhqqi", lock)[0] != fcntl.F_UNLCK

def save_last_run(started_at: float, failed: bool) -> None:
    with open(config._LAST_RUN_PATH, "w") as f:
        json.dump({"started_at": started_at, "finished_at": time.time(), "failed": failed}, f)

def get_last_run() -> dict | None:
    if not os.path.exists(config._LAST_RUN_PATH):
        return None
    with open(config._LAST_RUN_PATH) as f:
        return json.load(f)
