"""Frozen schema from RoWe90/stellenpilot at d0d5e58e, including the original indexes."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from stellenpilot.db import DB


class UpgradeTests(unittest.TestCase):
    def test_legacy_rows_runs_and_notes_survive_reopening_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobhunt.db"
            backup = path.with_suffix(".backup")
            with closing(sqlite3.connect(path)) as old, closing(sqlite3.connect(backup)) as bak:
                old.executescript((Path(__file__).parent / "fixtures/schema-0.12.3.sql").read_text())
                for status in ("new", "ready", "applied", "interview", "offer", "rejected"):
                    reached = {"rejected": "interview", "new": "", "ready": ""}.get(status, status)
                    old.execute("INSERT INTO jobs (id, source, title, found_at, status_updated_at, status, reached, notes, folder) "
                                "VALUES (?, 'test', 'Job', '2026-09-19', ?, ?, ?, 'Prüfung', ?)",
                                (status, "" if status == "offer" else "2026-09-20", status, reached, "/data/output/" + status))
                old.execute("INSERT INTO runs (date, found) VALUES ('2026-09-19', 6)")
                old.execute("INSERT INTO run_log (date, finished_at, notes) VALUES ('2026-09-19','2026-09-20','kept')")
                old.commit()
                old.backup(bak)
                self.assertEqual(old.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                columns = ",".join(r[1] for r in old.execute("PRAGMA table_info(jobs)"))
                queries = [f"SELECT {columns} FROM jobs ORDER BY id", "SELECT * FROM runs", "SELECT * FROM run_log",
                           "SELECT status, count(*) FROM jobs GROUP BY status ORDER BY status"]
                before = [old.execute(sql).fetchall() for sql in queries]
            for _ in range(2):
                db = DB(path)
                with closing(db.conn) as conn:
                    self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    self.assertEqual([[tuple(row) for row in conn.execute(sql)] for sql in queries], before)
                    self.assertEqual(db.job("ready")["applied_at"], "")
                    self.assertEqual(db.job("new")["applied_at"], "")
                    self.assertEqual(db.job("offer")["applied_at"], "2026-09-19")
                    for key in ("applied", "interview", "rejected"):
                        self.assertEqual(db.job(key)["applied_at"], "2026-09-20")
                    self.assertEqual(db.job("new")["rating_reason"], "")
            db = DB(path)
            with closing(db.conn):
                db.set_status("ready", "applied", source="manual")
                sent = db.job("ready")["applied_at"]
                self.assertTrue(sent)
                for status in ("interview", "offer", "rejected"):
                    db.set_status("ready", status, source="manual")
                    self.assertEqual(db.job("ready")["applied_at"], sent)
                db.set_status("ready", "new", source="manual")
                self.assertEqual(db.job("ready")["applied_at"], "")
            with closing(sqlite3.connect(backup)) as bak, closing(sqlite3.connect(path)) as restored:
                bak.backup(restored)
                self.assertNotIn("applied_at", [r[1] for r in restored.execute("PRAGMA table_info(jobs)")])
                self.assertEqual([restored.execute(sql).fetchall() for sql in queries], before)
                self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
