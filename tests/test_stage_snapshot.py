from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import tomllib
import unittest

from scripts.stage_snapshot import stage


class StagingTest(unittest.TestCase):
    def test_snapshot_is_unchanged_and_staging_is_isolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "snapshot"
            dest = Path(tmp) / "staging"
            folder = source / "output/Test"
            folder.mkdir(parents=True)
            (folder / "Test_CV.pdf").write_bytes(b"test")
            (source / "profile.toml").write_text("[person]\nname='Test'")
            (source / "config.toml").write_text("[gmail]\nenabled=true\n[llm]\nprovider='opencode'\n"
                                                 "[notify]\nemail=true\n[schedule]\nenabled=true\n")
            (source / ".env").write_text("OPENCODE_API_KEY=fake")
            (source / "token.json").write_text("{}")
            with closing(sqlite3.connect(source / "jobhunt.db")) as db:
                db.executescript((Path(__file__).parent / "fixtures/schema-0.12.3.sql").read_text())
                db.execute("INSERT INTO jobs (id, source, title, found_at, folder) "
                           "VALUES ('id','demo','Job','2026-09-01','/data/output/Test')")
                db.commit()
            before = (source / "jobhunt.db").read_bytes()
            with self.assertRaises(ValueError):
                stage(source, source / "sub")
            stage(source, dest)
            self.assertEqual(before, (source / "jobhunt.db").read_bytes())
            self.assertEqual((dest / "output/Test/Test_CV.pdf").read_bytes(), b"test")
            self.assertFalse((dest / ".env").exists())
            self.assertFalse((dest / "token.json").exists())
            cfg = tomllib.loads((dest / "config.toml").read_text())
            self.assertFalse(cfg["gmail"]["enabled"] or cfg["schedule"]["enabled"] or cfg["notify"]["email"])
            self.assertEqual(cfg["llm"]["provider"], "none")
            with self.assertRaises(ValueError):
                stage(source, dest)
