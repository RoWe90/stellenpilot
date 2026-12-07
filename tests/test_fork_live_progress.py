import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from stellenpilot import manual, progress, pipeline
from stellenpilot.config import Settings
from stellenpilot.db import DB
from stellenpilot.llm import LLM, HttpError
from test_application_quality import JOB, PROFILE


class IntegrationTests(unittest.TestCase):
    def test_pdf_failure_keeps_status_and_existing_documents_then_retry_succeeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(Path(tmp))
            settings.profile = PROFILE
            settings["tailor"].update(cv_style="lebenslauf", cv_focus="concise", cv_education="essential")
            db = DB(settings.db_path)
            with closing(db.conn), progress.events_to(db.event), progress.track("docs:test"):
                db.insert_job({**JOB, "id": "test", "source": "Test", "match": 84})
                with mock.patch("stellenpilot.tailor.to_pdf", return_value=[]), self.assertRaises(manual.AddError):
                    manual.make_docs(settings, db, "test")
                self.assertEqual(db.job("test")["status"], "new")
                self.assertFalse(db.events()[-1]["ok"])
                settings["tailor"]["make_pdf"] = False
                from stellenpilot.tailor import tailor_job
                with mock.patch("stellenpilot.tailor.tailor_job", wraps=tailor_job) as render:
                    first = manual.make_docs(settings, db, "test")
                    self.assertEqual(render.call_args.args[-3:], ("lebenslauf", "concise", "essential"))
                self.assertEqual(db.job("test")["status"], "ready")
                self.assertTrue(db.events()[-1]["ok"])
                self.assertEqual(progress.snapshot("docs:test")["stage"], "Checking the documents")
                previous = {f: Path(f).read_bytes() for f in first["files"]}
                settings["tailor"]["make_pdf"] = True
                with mock.patch("stellenpilot.tailor.to_pdf", return_value=[]), self.assertRaises(manual.AddError):
                    manual.make_docs(settings, db, "test")
                self.assertEqual(db.job("test")["folder"], first["folder"])
                self.assertEqual(previous, {f: Path(f).read_bytes() for f in previous})

    def test_search_persists_quality_before_ready_for_other_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(Path(tmp))
            settings.profile = PROFILE
            settings["tailor"].update(make_pdf=False, cv_style="lebenslauf")
            db = DB(settings.db_path)
            with closing(db.conn):
                db.insert_job({**JOB, "id": "test", "source": "Test", "match": 84, "lang": "English"})
                with mock.patch.object(pipeline, "collect", return_value=([], [])), \
                        mock.patch.object(pipeline, "check_closed", return_value=0):
                    pipeline.run(settings)
                self.assertEqual(db.job("test")["status"], "ready")
                self.assertEqual([e["kind"] for e in db.events()], ["writing", "quality", "docs", "done"])
                self.assertEqual(db.events()[0]["jobId"], "test")
                self.assertIsInstance(db.events()[0]["id"], int)
                self.assertEqual(len(db.events(db.events()[0]["id"])), 3)

    def test_no_billable_replay_on_error_or_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"OPENCODE_API_KEY": "dummy"}):
            settings = Settings(Path(tmp))
            settings["llm"].update(provider="opencode", model="synthetic")
            llm = LLM(settings)
            for response in (HttpError(500, "error"), {"choices": [{"message": {"content": "invalid"}}]}):
                with mock.patch("stellenpilot.llm.request_json", side_effect=[response]) as send:
                    with self.assertRaises((HttpError, ValueError)):
                        llm.complete_json("system", "user")
                    send.assert_called_once()
                    self.assertEqual(send.call_args.kwargs["retries"], 0)
