"""Playwright evidence capture: opens a suspect listing page in a real browser and saves what it showed.

For each page: full-page screenshot, the rendered HTML, and capture.json with the URL, final URL after
redirects, HTTP status, page title, UTC time and SHA-256 of both files (so the evidence can be verified later).

Uses the installed Microsoft Edge (CAPTURE_BROWSER_CHANNEL=msedge), so no browser download is needed.
The browser identifies itself normally; pages that block it or whose robots.txt disallows us are skipped.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .config import settings
from .http_middleware import robots_allows
from .imaging import utc_now


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def capture_pages(jobs: list[tuple[str, Path]], log=print) -> list[dict]:
    """jobs: [(page_url, output_folder)]. Returns one record per page (with "error" when it failed)."""
    jobs = [(url, out) for url, out in jobs if url.startswith(("http://", "https://"))]
    if not jobs or not settings.capture_pages:
        return []
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        log("page capture skipped: Playwright is not installed (uv sync)")
        return []

    records = []
    with sync_playwright() as p:
        channel = None if settings.capture_browser == "chromium" else settings.capture_browser
        try:
            browser = p.chromium.launch(channel=channel, headless=True)
        except Exception as exc:
            log(f"page capture skipped: could not start {settings.capture_browser}: {str(exc).splitlines()[0]}")
            return []
        context = browser.new_context(viewport={"width": 1366, "height": 900}, locale="en-IN")
        for url, out in jobs:
            out.mkdir(parents=True, exist_ok=True)
            record = {"url": url, "captured_at_utc": utc_now(), "browser": f"{settings.capture_browser} {browser.version}"}
            try:
                if not robots_allows(url):
                    raise PermissionError("robots.txt disallows automated access to this page")
                page = context.new_page()
                resp = page.goto(url, wait_until="domcontentloaded", timeout=45_000)
                page.wait_for_timeout(3000)  # let product images load
                shot, html = out / "listing_screenshot.png", out / "listing_page.html"
                page.screenshot(path=shot, full_page=True)
                html.write_text(page.content(), encoding="utf-8")
                record.update(final_url=page.url, http_status=resp.status if resp else None, title=page.title(),
                              user_agent=page.evaluate("navigator.userAgent"),
                              screenshot=shot.name, screenshot_sha256=_sha(shot),
                              html=html.name, html_sha256=_sha(html))
                page.close()
                log(f"captured listing page {url}")
            except Exception as exc:
                record["error"] = str(exc).splitlines()[0][:300]
                log(f"page capture failed for {url}: {record['error']}")
            (out / "capture.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
            records.append(record)
        browser.close()
    return records
