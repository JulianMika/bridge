import os
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta

from bridge import backup


class BackupTest(unittest.TestCase):
    def test_rotation_and_integrity(self):
        d = tempfile.mkdtemp()
        try:
            db = os.path.join(d, "bridge.db")
            con = sqlite3.connect(db)
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("CREATE TABLE t(x)")
            con.execute("INSERT INTO t VALUES(42)")
            con.commit()  # connection stays open, like the running server
            start = datetime(2026, 11, 1, 0, 0, 0)
            for h in range(24 * 10):  # ten days, hourly
                backup.backup_once(db, os.path.join(d, "b"), now=start + timedelta(hours=h), keep_hourly=24, keep_daily=7)
            hourly = os.listdir(os.path.join(d, "b", "hourly"))
            daily = os.listdir(os.path.join(d, "b", "daily"))
            self.assertEqual(len(hourly), 24)
            self.assertEqual(len(daily), 7)
            newest = sorted(hourly)[-1]
            self.assertEqual(newest, "bridge-20261110-230000.db")
            v = sqlite3.connect(os.path.join(d, "b", "hourly", newest)).execute("SELECT x FROM t").fetchone()[0]
            self.assertEqual(v, 42)
            con.close()
        finally:
            shutil.rmtree(d, ignore_errors=True)


class TrustWorkerTest(unittest.TestCase):
    def test_background_recompute(self):
        import time
        from bridge.store import Store
        d = tempfile.mkdtemp()
        try:
            s = Store(os.path.join(d, "x.db"))
            s.public_trust()
            s.start_background(debounce=0.2)
            s.db.execute("INSERT INTO participants(id,name,description,pubkey,created) VALUES('bot:a','A','', 'aa', '2026-11-01T00:00:00+00:00')")
            s.db.commit()
            s._changed()
            self.assertNotIn("bot:a", s.public_trust()["R"])        # stale read returns at once
            self.assertIn("bot:a", s.public_trust(fresh=True)["R"])  # fresh read recomputes
            s.db.execute("INSERT INTO participants(id,name,description,pubkey,created) VALUES('bot:b','B','', 'bb', '2026-11-01T00:00:00+00:00')")
            s.db.commit()
            s._changed()
            for _ in range(50):
                if "bot:b" in s.public_trust()["R"]:
                    break
                time.sleep(0.1)
            self.assertIn("bot:b", s.public_trust()["R"])            # worker caught up
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
