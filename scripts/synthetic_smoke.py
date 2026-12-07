"""End-to-end smoke test with a synthetic application, no network and no real home."""
from __future__ import annotations

import tempfile
from pathlib import Path

from smoke_application_flow import run
from stellenpilot.config import dump_toml
from stellenpilot.db import DB


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        profile = {
            "person": {"name": "Test Person", "email": "developer@example.org", "location": "Berlin",
                       "languages": ["Deutsch (C2)", "English (B2)"], "headlines": ["Software Developer"],
                       "summary": "Softwareentwickler mit Erfahrung in Python und Datenverarbeitung."},
            "skills": {"Programming": ["Python", "SQL"]},
            "experience": [{"title": "Software Developer", "company": "Beispiel GmbH",
                            "dates": "2021 - heute", "bullets": ["Entwicklung von Python-Werkzeugen zur Datenaufbereitung.",
                                                                "Automatisierung von Tests mit Python."]}],
            "education": [{"degree": "B.Sc. Informatik", "school": "Beispiel Hochschule", "dates": "2021"}],
        }
        (home / "profile.toml").write_text(dump_toml(profile), encoding="utf-8")
        (home / "config.toml").write_text('[tailor]\nletter_language = "de"\n[llm]\nprovider = "none"\n', encoding="utf-8")
        db = DB(home / "jobhunt.db")
        try:
            db.insert_job({"id": "smoke", "source": "test", "company": "Test AG", "title": "Software Developer",
                           "description": "Entwicklung mit Python und SQL.", "match": 85})
            before = db.job("smoke")
            for style in ("lebenslauf", "modern"):
                if run(home, "smoke", no_llm=True, cv_style=style):
                    raise SystemExit(f"Document check failed for {style}")
                if db.job("smoke") != before:
                    raise SystemExit("The smoke test changed the job")
        finally:
            db.conn.close()


if __name__ == "__main__":
    main()
