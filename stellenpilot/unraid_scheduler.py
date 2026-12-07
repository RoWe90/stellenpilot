"""Optional Docker sidecar: one daily search at a configured local wall-clock time.

The daily marker persists in /data so a container restart cannot trigger duplicate
runs that day. The sidecar holds its own lifetime lock. Each CLI invocation also
uses the dashboard search lock and signals contention with a dedicated exit code.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .search_lock import BUSY_EXIT


def parse_time(value: str) -> tuple[int, int]:
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
        raise ValueError("STELLENPILOT_DAILY_TIME must be HH:MM in 24-hour time")
    hour, minute = value.split(":")
    return int(hour), int(minute)


def due(now: datetime, scheduled: tuple[int, int], last_day: str) -> bool:
    return (now.hour, now.minute) >= scheduled and now.date().isoformat() != last_day


def status(home: Path) -> dict:
    """Only a sidecar still holding the lock counts as active, even after a crash."""
    inactive = {"enabled": False, "time": ""}
    if os.name != "posix":
        return inactive
    import fcntl
    try:
        with (home / ".unraid-scheduler.lock").open("r", encoding="ascii") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                value = lock.read(6).strip()
                parse_time(value)
                return {"enabled": True, "time": value}
    except (OSError, ValueError):
        pass
    return inactive


def main() -> None:
    import fcntl  # Linux container only; keep module importable on Windows for tests.
    home = Path("/data")
    scheduled = parse_time(os.environ.get("STELLENPILOT_DAILY_TIME", "08:45"))
    timezone = ZoneInfo(os.environ.get("TZ", "Europe/Berlin"))
    marker = home / ".unraid-scheduler-last-run"
    lockpath = home / ".unraid-scheduler.lock"
    print(f"Daily search enabled at {scheduled[0]:02d}:{scheduled[1]:02d} ({timezone.key})", flush=True)
    with lockpath.open("a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another scheduler has the lock; stopping to prevent duplicates")
        lock.seek(0)
        lock.truncate()
        lock.write(f"{scheduled[0]:02d}:{scheduled[1]:02d}\n")
        lock.flush()
        while True:
            now = datetime.now(timezone)
            last_day = marker.read_text(encoding="ascii").strip() if marker.exists() else ""
            if due(now, scheduled, last_day):
                # Mark before executing, preventing retries on restart in the same day.
                marker.write_text(now.date().isoformat() + "\n", encoding="ascii")
                marker.chmod(0o600)
                print(f"Starting Stellenpilot job search at {now.isoformat()}", flush=True)
                try:
                    result = subprocess.run(["stellenpilot", "--home", str(home), "run"], check=False)
                    if result.returncode == BUSY_EXIT:
                        marker.unlink(missing_ok=True)  # no work started, try again on the next tick
                        print("Another search is active. Retrying in 30 seconds.", flush=True)
                    else:
                        print(f"Search exited with code {result.returncode}", flush=True)
                except Exception as exc:
                    print(f"Search failed to start: {exc}", flush=True)
            time.sleep(30)


if __name__ == "__main__":
    main()
