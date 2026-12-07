import json
import os
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from helpers import running, fetch_json
from stellenpilot.config import Settings
from stellenpilot.server import make_handler


class SettingsAPI(unittest.TestCase):
    def test_autosave_round_trip_hides_keys_and_preserves_sidecar_ownership(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ), \
                patch("stellenpilot.schedule.in_docker", return_value=True), patch("stellenpilot.schedule.enable") as enable:
            home = Path(tmp)
            body = {"llm": {"provider": "opencode", "model": "test-model", "base_url": "https://example.org/v1"},
                    "tailor": {"cv_style": "lebenslauf", "cv_focus": "concise", "cv_education": "essential"},
                    "schedule": {"enabled": True, "time": "11:11"}, "keys": {"OPENCODE_API_KEY": "synthetic-secret"}}
            with running(make_handler(Settings(home))) as srv:
                req = urllib.request.Request(srv.base + "/api/settings", data=json.dumps(body).encode(),
                                             headers={"X-Jobhunt": "1", "Content-Type": "application/json"})
                self.assertTrue(fetch_json(req)["ok"])
            enable.assert_not_called()
            with running(make_handler(Settings(home))) as srv:
                info = fetch_json(srv.base + "/api/settings")
                for group in ("llm", "tailor"):
                    for key, value in body[group].items():
                        self.assertEqual(info[group][key], value)
                self.assertIs(info["keys"]["OPENCODE_API_KEY"], True)
                self.assertNotIn("synthetic-secret", json.dumps([info, fetch_json(srv.base + "/api/state")]))
                self.assertFalse(info["schedule"]["enabled"])
                self.assertFalse(info["scheduler"]["enabled"])

    def test_new_settings_do_not_inherit_another_instances_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = Settings(Path(tmp))
            first["llm"].update(provider="opencode", model="test")
            self.assertEqual(Settings(Path(tmp))["llm"]["provider"], "none")
