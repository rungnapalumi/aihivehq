"""Capture desktop (1440) and mobile (390) screenshots for AIHive Projects demo."""
from __future__ import annotations

import http.server
import socketserver
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parents[1]
ARTIFACTS = Path("/opt/cursor/artifacts")
PORT = 8765

SHOTS = [
    ("landing", "/projects/"),
    ("catalog", "/projects/catalog/"),
    ("project-detail", "/projects/project/?id=P003"),
    ("corporate-dashboard", "/projects/company/"),
    ("student-matching", "/projects/student/?apply=P003"),
    ("consultant-dashboard", "/projects/consultant/"),
    ("business-model", "/projects/business/"),
]


def main() -> None:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)

    handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(  # noqa: E731
        *a, directory=str(SITE), **k
    )
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    httpd.allow_reuse_address = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{PORT}"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for name, path in SHOTS:
                for label, width, height in (("desktop", 1440, 900), ("mobile", 390, 844)):
                    page = browser.new_page(viewport={"width": width, "height": height})
                    page.goto(base + path, wait_until="networkidle")
                    page.wait_for_timeout(400)
                    out = ARTIFACTS / f"projects-{name}-{label}.png"
                    page.screenshot(path=str(out), full_page=False)
                    print("saved", out.name)
                    page.close()

            # Thai-language landing (desktop + mobile)
            for label, width, height in (("desktop", 1440, 900), ("mobile", 390, 844)):
                page = browser.new_page(viewport={"width": width, "height": height})
                page.goto(base + "/projects/", wait_until="networkidle")
                page.evaluate("localStorage.setItem('aihive_projects_lang','th')")
                page.reload(wait_until="networkidle")
                page.wait_for_timeout(400)
                out = ARTIFACTS / f"projects-thai-landing-{label}.png"
                page.screenshot(path=str(out), full_page=False)
                print("saved", out.name)
                page.close()
            browser.close()
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    main()
