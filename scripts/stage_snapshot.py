"""Create an isolated staging home from a consistent, read-only Unraid snapshot."""
from __future__ import annotations

import argparse
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import tomllib

from stellenpilot.config import dump_toml
from stellenpilot.db import DB


def verify(conn: sqlite3.Connection) -> None:
    if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite integrity check failed")


def stage(source: Path, dest: Path) -> None:
    source, dest = source.resolve(), dest.resolve()
    if dest == source or source in dest.parents or dest in source.parents or dest.exists():
        raise ValueError("Use a new, separate staging directory")
    for name in ("jobhunt.db", "config.toml", "profile.toml"):
        if (source / name).is_symlink() or not (source / name).is_file():
            raise ValueError(f"Missing or symlinked {name}")
    cfg = tomllib.loads((source / "config.toml").read_text(encoding="utf-8"))
    output = Path(cfg.get("tailor", {}).get("output_dir", "Stellenpilot"))
    if output.is_absolute():
        output = output.relative_to("/data")
    if len(output.parts) != 1 or output.name.startswith(".") or output.name in {"caddy", "ai", "data"}:
        raise ValueError("Review non-standard output directory before migration")
    dest.mkdir(mode=0o700)
    # Providers requiring a production API key cannot be checked in offline staging.
    cfg.setdefault("sources", {}).update(adzuna=False, theirstack=False)
    cfg.update(gmail={"enabled": False}, notify={"email": False, "telegram": False},
               schedule={"enabled": False}, llm={"provider": "none", "model": "", "base_url": ""})
    cfg.setdefault("ui", {})["check_updates"] = False
    (dest / "config.toml").write_text(dump_toml(cfg), encoding="utf-8")
    shutil.copyfile(source / "profile.toml", dest / "profile.toml")
    for root in {output.name, "output"}:
        folder = source / root
        if folder.is_symlink():
            raise ValueError("Refusing symlinked output root")
        if folder.is_dir():
            def ignore(directory, names):
                return [n for n in names if (Path(directory) / n).is_symlink()]
            shutil.copytree(folder, dest / root, ignore=ignore)
    with closing(sqlite3.connect((source / "jobhunt.db").as_uri() + "?mode=ro", uri=True)) as old:
        verify(old)
        with closing(sqlite3.connect(dest / "jobhunt.db")) as copy:
            old.backup(copy)
        db = DB(dest / "jobhunt.db")
        with closing(db.conn) as new:
            new.row_factory = None
            verify(new)
            for table, order in (("jobs", "id"), ("runs", "date"), ("run_log", "id")):
                cols = [r[1] for r in old.execute(f"PRAGMA table_info({table})")]
                if not cols or not all(name.isidentifier() for name in cols):
                    raise ValueError(f"Unexpected table layout for {table}")
                query = f"SELECT {','.join(cols)} FROM {table} ORDER BY {order}"
                if old.execute(query).fetchall() != new.execute(query).fetchall():
                    raise ValueError(f"Migration changed existing {table} data")
                print(table, new.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
            for row in new.execute("SELECT status, COUNT(*), SUM(applied_at != '') FROM jobs GROUP BY status ORDER BY status"):
                print("status / jobs / dated", *row)
            for (folder,) in new.execute("SELECT folder FROM jobs WHERE folder != ''"):
                rel = Path(folder).relative_to("/data")
                if ".." in rel.parts or not rel.parts or rel.parts[0] not in {output.name, "output"} or not (dest / rel).is_dir():
                    raise ValueError("Missing or unsupported application folder. Review the snapshot.")
    (dest / ".staging-verified").write_text("1.0.0+rw.1\n", encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    stage(args.snapshot, args.destination)
