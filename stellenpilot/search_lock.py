"""A crash-safe search lease shared by dashboard, CLI and scheduler on the same volume."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from .progress import Busy

LOCK_FILE = ".search-lock.db"
BUSY_EXIT = 75


def acquire(home: Path) -> sqlite3.Connection:
    """Reserve before launching a worker. Closing the connection releases the lease.

    A separate SQLite file keeps the jobs database readable and writable during a
    search. No stale PID or timestamp needs to be deleted after an abrupt exit.
    """
    conn = sqlite3.connect(home / LOCK_FILE, timeout=0, check_same_thread=False)
    try:
        conn.execute("BEGIN EXCLUSIVE")
    except sqlite3.Error as exc:
        conn.close()
        if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_BUSY:
            raise Busy("A search is already running.") from exc
        raise
    return conn


def running(home: Path) -> bool:
    path = home / LOCK_FILE
    if not path.exists():
        return False
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0)) as conn:
            conn.execute("PRAGMA schema_version").fetchone()
    except sqlite3.OperationalError as exc:
        if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_BUSY:
            return True
        raise
    return False
