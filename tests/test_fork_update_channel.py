import json
import tempfile
import unittest
from pathlib import Path

from stellenpilot import update


class ForkChannelTests(unittest.TestCase):
    def test_git_python_and_numeric_order(self):
        self.assertEqual(update.parse("v1.0.0-rw.1"), update.parse("1.0.0+rw.1"))
        self.assertLess(update.parse("v1.0.0-rw.1-rc.2"), update.parse("1.0.0+rw.1"))
        self.assertLess(update.parse("1.0.0+rw.2"), update.parse("1.0.0+rw.10"))
        self.assertIsNone(update.parse("1.0.0-rw.2;bad"))

    def test_only_stable_fork_updates_and_no_inherited_urls(self):
        self.assertEqual(update.API, "https://api.github.com/repos/RoWe90/stellenpilot/releases/latest")
        for tag, flag, expected in [("v1.0.0-rw.2", False, True), ("v1.1.0", False, False),
                                    ("v1.0.0-rw.2-rc.1", False, False), ("v1.0.0-rw.3", True, False)]:
            with self.subTest(tag=tag), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                old = {"checked": 1, "version": "9.9.9", "page": "https://github.com/srvskr1/stellenpilot"}
                (home / ".update.json").write_text(json.dumps(old))
                result = update.status(home, current="1.0.0+rw.1", now=10,
                                       fetch=lambda: {"tag_name": tag, "prerelease": flag, "html_url": old["page"]})
                self.assertEqual(result["available"], expected)
                self.assertNotIn("srvskr1", json.dumps(result))
                self.assertNotIn("pip install -U stellenpilot", json.dumps(result))
                if expected:
                    self.assertEqual(result["page"], update.PAGE_PREFIX + "tag/" + tag)
