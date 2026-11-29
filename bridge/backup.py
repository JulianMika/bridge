"""Automatic SQLite backups (online backup API, safe while the server runs).
Layout: <dir>/hourly/bridge-YYYYmmdd-HHMMSS.db (keep KEEP_HOURLY) and <dir>/daily/bridge-YYYYmmdd.db (keep KEEP_DAILY)."""
import os
import sqlite3
import threading
import time
from datetime import datetime

KEEP_HOURLY = int(os.environ.get("BRIDGE_BACKUP_KEEP_HOURLY", "24"))
KEEP_DAILY = int(os.environ.get("BRIDGE_BACKUP_KEEP_DAILY", "7"))


def backup_once(db_path, backup_dir, now=None, keep_hourly=KEEP_HOURLY, keep_daily=KEEP_DAILY):
    now = now or datetime.now()
    hourly = os.path.join(backup_dir, "hourly")
    daily = os.path.join(backup_dir, "daily")
    os.makedirs(hourly, exist_ok=True)
    os.makedirs(daily, exist_ok=True)
    dest = os.path.join(hourly, "bridge-%s.db" % now.strftime("%Y%m%d-%H%M%S"))
    tmp = dest + ".part"
    src = sqlite3.connect(db_path, timeout=30)
    try:
        dst = sqlite3.connect(tmp)
        with dst:
            src.backup(dst)
        # The copy inherits WAL mode; switch it to a single self-contained file.
        dst.execute("PRAGMA journal_mode=DELETE")
        ok = dst.execute("PRAGMA quick_check").fetchone()[0]
        dst.close()
        for x in ("-wal", "-shm"):
            if os.path.exists(tmp + x):
                os.remove(tmp + x)
    finally:
        src.close()
    if ok != "ok":
        os.remove(tmp)
        raise RuntimeError("backup failed integrity check: %s" % ok)
    os.replace(tmp, dest)
    os.chmod(dest, 0o600)
    day = os.path.join(daily, "bridge-%s.db" % now.strftime("%Y%m%d"))
    if not os.path.exists(day):
        with open(dest, "rb") as f, open(day, "wb") as g:
            g.write(f.read())
        os.chmod(day, 0o600)
    removed = _prune(hourly, keep_hourly) + _prune(daily, keep_daily)
    return {"file": dest, "daily": day, "removed": removed}


def _prune(folder, keep):
    for f in os.listdir(folder):  # leftovers of an interrupted backup
        if ".part" in f:
            try:
                if time.time() - os.path.getmtime(os.path.join(folder, f)) > 600:
                    os.remove(os.path.join(folder, f))
            except OSError:
                pass
    files = sorted(f for f in os.listdir(folder) if f.startswith("bridge-") and f.endswith(".db"))
    old = files[:-keep] if keep > 0 else files
    for f in old:
        os.remove(os.path.join(folder, f))
    return len(old)


def list_backups(backup_dir):
    out = []
    for kind in ("hourly", "daily"):
        d = os.path.join(backup_dir, kind)
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith(".db"):
                    p = os.path.join(d, f)
                    out.append({"kind": kind, "file": p, "bytes": os.path.getsize(p)})
    return out


class BackupScheduler:
    def __init__(self, db_path, backup_dir, interval):
        self.db_path, self.dir, self.interval = db_path, backup_dir, interval
        self.last = None
        self.last_error = None
        self.lock = threading.Lock()

    def run_now(self):
        with self.lock:
            try:
                r = backup_once(self.db_path, self.dir)
                self.last, self.last_error = time.time(), None
                return r
            except Exception as e:
                self.last_error = repr(e)
                raise

    def _newest_age(self):
        files = [b for b in list_backups(self.dir) if b["kind"] == "hourly"]
        if not files:
            return None
        return time.time() - os.path.getmtime(files[-1]["file"])

    def start(self):
        if self.interval <= 0:
            return

        def loop():
            age = self._newest_age()
            wait = 5 if age is None or age >= self.interval else self.interval - age
            while True:
                time.sleep(wait)
                try:
                    r = self.run_now()
                    print("%s backup written: %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), r["file"]), flush=True)
                except Exception as e:
                    print("%s BACKUP FAILED: %r" % (time.strftime("%Y-%m-%d %H:%M:%S"), e), flush=True)
                wait = self.interval

        threading.Thread(target=loop, name="backup", daemon=True).start()
