import os
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from contextlib import closing
from pathlib import Path
from unittest import mock

from helpers import fetch_json, http_error, running
from stellenpilot import search_lock, unraid_scheduler
from stellenpilot.config import Settings
from stellenpilot.server import make_handler


class SharedLockTests(unittest.TestCase):
    def test_cli_and_dashboard_cannot_start_or_clear_events_while_reserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with running(make_handler(Settings(home))) as srv, closing(search_lock.acquire(home)):
                proc = subprocess.run([sys.executable, "-m", "stellenpilot", "--home", tmp, "run"],
                                      capture_output=True, text=True, timeout=20)
                self.assertEqual(proc.returncode, search_lock.BUSY_EXIT, proc.stderr)
                self.assertTrue(fetch_json(srv.base + "/api/state")["run"]["running"])
                req = urllib.request.Request(srv.base + "/api/run", data=b"{}", headers={"X-Jobhunt": "1"})
                self.assertEqual(http_error(req)[0], 409)
            self.assertFalse(search_lock.running(home))
            with closing(search_lock.acquire(home)):
                self.assertTrue(search_lock.running(home))

    def test_abrupt_exit_releases_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = ("import os,sys; from pathlib import Path; from stellenpilot.search_lock import acquire; "
                    "conn=acquire(Path(sys.argv[1])); os._exit(0)")
            subprocess.run([sys.executable, "-c", code, tmp], check=True, timeout=20)
            self.assertFalse(search_lock.running(Path(tmp)))

    @unittest.skipUnless(os.name == "posix", "Linux sidecar")
    def test_lifetime_lock_distinguishes_active_and_stale_schedules(self):
        import fcntl
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with (home / ".unraid-scheduler.lock").open("w") as f:
                f.write("08:45\n")
                f.flush()
                fcntl.flock(f, fcntl.LOCK_EX)
                self.assertEqual(unraid_scheduler.status(home), {"enabled": True, "time": "08:45"})
            self.assertFalse(unraid_scheduler.status(home)["enabled"])

    @unittest.skipUnless(os.name == "posix", "Linux sidecar")
    def test_busy_is_retried_but_started_search_is_not_replayed(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(unraid_scheduler, "Path", return_value=Path(tmp)), \
                mock.patch.object(unraid_scheduler, "due", return_value=True), \
                mock.patch.object(unraid_scheduler.time, "sleep", side_effect=InterruptedError), \
                mock.patch.object(unraid_scheduler.subprocess, "run") as run:
            for code in (search_lock.BUSY_EXIT, 1, 0):
                run.return_value.returncode = code
                with self.assertRaises(InterruptedError):
                    unraid_scheduler.main()
                self.assertEqual((Path(tmp) / ".unraid-scheduler-last-run").exists(), code != search_lock.BUSY_EXIT)
