import tempfile
import unittest
import urllib.request
from pathlib import Path

from helpers import running, fetch_json, http_error
from stellenpilot.config import Settings
from stellenpilot.server import make_handler


class GatewayTests(unittest.TestCase):
    def test_untrusted_host_origin_and_missing_custom_header_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, running(make_handler(Settings(Path(tmp)))) as srv:
            self.assertEqual(fetch_json(srv.base + "/healthz"), {"ok": True})
            for host in ("attacker.invalid", "localhost:evil", "[::1].invalid"):
                req = urllib.request.Request(srv.base + "/api/state", headers={"Host": host})
                self.assertEqual(http_error(req)[0], 403)
            for headers in ({}, {"X-Jobhunt": "1", "Origin": "https://example.org"},
                            {"X-Jobhunt": "1", "Origin": "http://localhost:7777"}):
                req = urllib.request.Request(srv.base + "/api/settings", data=b"{}", headers=headers)
                self.assertEqual(http_error(req)[0], 403)
            req = urllib.request.Request(srv.base + "/api/settings", data=b"{}",
                                         headers={"X-Jobhunt": "1", "Origin": srv.base})
            self.assertTrue(fetch_json(req)["ok"])
