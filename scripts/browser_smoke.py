"""Playwright against the real HTTP handlers with only synthetic records and offline sources."""
from __future__ import annotations

import os
import tempfile
import threading
import zipfile
from contextlib import closing, contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from stellenpilot import demo, pipeline, progress, schedule
from stellenpilot.config import Settings
from stellenpilot.db import DB
from stellenpilot.server import make_handler


@contextmanager
def dashboard(settings):
    handler = make_handler(settings)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()
            handler.close()


def exercise(browser, language: str, width: int) -> None:
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"OPENCODE_API_KEY": ""}), \
            patch.object(schedule, "in_docker", return_value=True):
        home = Path(tmp)
        (home / "config.toml").write_text(f'[ui]\nlanguage="{language}"\ncheck_updates=false\n')
        settings = Settings(home)
        settings["tailor"]["max_per_run"] = 0
        settings.profile = {"person": {"name": "Test Person"}, "skills": {"Tools": ["Python"]}}
        errors = []
        page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))
        with dashboard(settings) as url:
            page.goto(url)
            expect(page.locator("#hKpis [data-hm=matches] b")).to_have_text("0")
            expect(page.locator("#swSec")).to_be_hidden()
            demo.load_demo(settings)
            folder = home / "Stellenpilot" / "Sample"
            (folder / "edit").mkdir(parents=True)
            (folder / "Test_CV.pdf").write_bytes(b"synthetic-pdf")
            (folder / "edit/Test_CV.docx").write_bytes(b"synthetic-docx")
            db = DB(settings.db_path)
            with closing(db.conn):
                db.update_job("demo-1", {"folder": str(folder)})
            page.reload()
            expect(page.locator("#swSec")).to_be_visible()
            expect(page.locator("#hKpis [data-hm=matches] b")).not_to_have_text("0")
            card = page.locator("#swDeck .sw-card").last
            card.scroll_into_view_if_needed()
            box = card.bounding_box()
            x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            with page.expect_response(lambda r: r.request.method == "PATCH" and "/api/jobs/" in r.url) as rating:
                page.mouse.move(x, y)
                page.mouse.down()
                page.mouse.move(x + 120, y, steps=8)
                page.mouse.up()
            assert rating.value.ok and rating.value.request.post_data_json["rating"] == 1
            page.goto(url + "/#jobs")
            page.locator('[data-pick="demo-1"]').click()
            with page.expect_download() as download:
                page.locator('#detail [data-open-folder="demo-1"]').click()
            with zipfile.ZipFile(download.value.path()) as archive:
                assert set(archive.namelist()) == {"edit/Test_CV.docx", "Test_CV.pdf"}
            with page.expect_download() as word:
                page.locator('#detail [data-doc="cv-docx"]').click()
            assert word.value.path().read_bytes() == b"synthetic-docx"
            page.goto(url + "/#home")
            release = threading.Event()

            def collect(*args):
                progress.emit("start", sources=["arbeitnow"])
                release.wait(15)
                return [], []

            with patch.object(pipeline, "collect", side_effect=collect), patch.object(pipeline, "check_closed", return_value=0):
                try:
                    with page.expect_response(lambda r: "/api/events?" in r.url, timeout=12000):
                        page.locator("#runBtn").click()
                    expect(page.locator("#lvSrc .lv-card").first).to_be_attached(timeout=10000)
                finally:
                    release.set()
                expect(page.locator("#runBtn")).to_be_enabled(timeout=12000)
            page.goto(url + "/#settings")
            expect(page.locator("#forkInfo")).to_contain_text("RoWe90")
            page.locator('#setNav [data-tab="ai"]').click()
            form = page.locator("#setForm")
            form.locator("[name=provider]").select_option("opencode")
            form.locator("[name=model]").fill("synthetic-model")
            form.locator("[name=base_url]").fill("https://example.org/v1")
            form.locator("[name=OPENCODE_API_KEY]").fill("synthetic-only")
            with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "POST") as saved:
                form.locator("[name=OPENCODE_API_KEY]").blur()
            assert saved.value.ok
            expect(form.locator('[data-key="OPENCODE_API_KEY"] button')).to_be_visible()
            page.locator('#setNav [data-tab="docs"]').click()
            form.locator("[name=cv_style]").select_option("lebenslauf")
            form.locator("[name=cv_focus]").select_option("concise")
            with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "POST") as saved:
                form.locator("[name=cv_education]").select_option("essential")
            assert saved.value.ok
            page.reload()
            expect(page.locator("#forkInfo")).to_contain_text("RoWe90")
            page.locator('#setNav [data-tab="docs"]').click()
            for name, value in {"provider": "opencode", "cv_style": "lebenslauf", "cv_focus": "concise",
                                "cv_education": "essential", "model": "synthetic-model",
                                "base_url": "https://example.org/v1", "OPENCODE_API_KEY": ""}.items():
                expect(form.locator(f"[name={name}]")).to_have_value(value)
            expect(form.locator("[name=cv_focus] option:checked")).to_have_text("Kurzfassung" if language == "de" else "Concise")
            assert not errors, errors
            page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            for lang, width in (("en", 1366), ("de", 390)):
                exercise(browser, lang, width)
        finally:
            browser.close()
