"""RPA Google Lens: Playwright drives a visible Microsoft Edge window through a Google Lens search,
exactly as a person would, and reads the result links off the page.

Ground rules (kept on purpose):
  - visible browser, normal browser identity, no stealth / anti-detection tricks
  - human pace: at least RPA_MIN_INTERVAL seconds between searches, results cached by the agent harness
  - if Google shows a consent page, CAPTCHA or "unusual traffic" page, the run PAUSES so you can deal with it
    in the window yourself (up to RPA_WAIT_FOR_USER seconds); it is never bypassed. If it isn't cleared,
    that design is skipped and the hunt carries on with the next one. `d-code-ai lens` (assisted mode)
    is the manual fallback.

A screenshot of every Lens results page is saved in data/rpa/ as a record of what was found and when.
"""

from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, quote, urljoin, urlparse

from PIL import Image as PILImage

from .config import settings
from .harness import clean_web_text
from .imaging import IMAGE_EXTS

_GOOGLE = re.compile(r"(^|\.)(google\.[a-z.]+|gstatic\.com|googleusercontent\.com|googleapis\.com|youtube\.com|"
                     r"googleadservices\.com|doubleclick\.net|blogger\.com)$")
_BLOCKED = re.compile(r"/sorry/|consent\.google\.|unusual traffic|recaptcha", re.I)
# Women's wear only: visual matches marked as men's/boys' wear are dropped (exact copies of our photo are kept).
_MALE = re.compile(r"\b(men|mens|men's|boys?|boy's|gents?|male|groom|sherwani|kurta pajama)\b", re.I)
_EXACT_TAB = re.compile(r"^\s*(exact matches|find image source)\s*$", re.I)
_lock = threading.Lock()
_last_search = 0.0
_paused_until = 0.0  # after a missed Google check, Lens searches pause until this time
_cache: dict[str, tuple[float, list[dict]]] = {}  # image URL -> (time, rows): no repeat Google searches
CACHE_SECONDS = 6 * 3600


def lens_url(image_url: str) -> str:
    return f"https://lens.google.com/uploadbyurl?url={quote(image_url, safe='')}"


def _unwrap(href: str) -> str:
    p = urlparse(href)
    if _GOOGLE.search(p.hostname or "") and p.path == "/url":
        return (parse_qs(p.query).get("q") or parse_qs(p.query).get("url") or [href])[0]
    return href


def _excluded(url: str) -> bool:
    host = urlparse(url).hostname or ""
    return bool(_GOOGLE.search(host)) or any(host == d or host.endswith("." + d) for d in settings.own_domains)


def _own_brand(row: dict) -> bool:
    """Our own listing on a marketplace (brand name in its title or URL) is not a copy."""
    norm = lambda s: f" {re.sub('[^a-z0-9]+', ' ', s.lower())} "  # noqa: E731  ("Orlin-Apparel" == "orlin apparel")
    text = norm(f"{row['title']} {row['image_url']} {row['page_url']}")
    return any(norm(b) in text for b in settings.own_brands)


def _blocked(page) -> bool:
    try:
        return bool(_BLOCKED.search(page.url)) or bool(_BLOCKED.search(page.inner_text("body", timeout=3000)[:4000]))
    except Exception:
        return False


def _alert_user(page) -> None:
    """Make the waiting check hard to miss: Edge window to the front + the Windows alert sound."""
    try:
        page.bring_to_front()
    except Exception:
        pass
    try:
        import winsound  # Windows only

        for _ in range(3):
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            time.sleep(0.4)
    except Exception:
        pass


def _wait_for_user(page, log) -> bool:
    """Consent / CAPTCHA page: let the person clear it in the visible window. Never bypassed."""
    shots = settings.data_dir / "rpa"
    shots.mkdir(parents=True, exist_ok=True)
    try:  # record what Google showed
        page.screenshot(path=str(shots / f"google_check_{datetime.now():%Y%m%d-%H%M%S}.png"))
    except Exception:
        pass
    if settings.rpa_headless:
        return False
    _alert_user(page)
    log(f"ACTION NEEDED: Google is asking for a check in the Edge window - please complete it there "
        f"(waiting up to {settings.rpa_wait_for_user}s)")
    deadline = time.time() + settings.rpa_wait_for_user
    while time.time() < deadline:
        page.wait_for_timeout(2000)
        if not _blocked(page):
            page.wait_for_timeout(3000)
            return True
    return False


# Per result link: absolute URL (e.href resolves Google's relative "/url?q=..." redirects), its visible text, and
# the result's thumbnail = the largest image (>= 60 px, so not a site favicon) in the smallest block around the link.
# The search stops at any block that also links to ANOTHER website, so a result never borrows a neighbour's image.
_LINKS_JS = """els => els.map(e => {
  const big = i => i.naturalWidth >= 60 && i.naturalHeight >= 60;
  const target = a => {
    try {
      const u = new URL(a.href);
      return u.pathname === '/url' ? (u.searchParams.get('q') || u.searchParams.get('url') || a.href) : a.href;
    } catch (_) { return a.href; }
  };
  const outbound = a => { try { return new URL(target(a)).hostname !== location.hostname; } catch (_) { return false; } };
  const mine = target(e);
  let box = e, src = '';
  for (let n = 0; n < 7 && box; n++, box = box.parentElement) {
    if ([...box.querySelectorAll('a[href]')].some(a => outbound(a) && target(a) !== mine)) break;
    const imgs = [...box.querySelectorAll('img')].filter(big);
    if (imgs.length) {
      imgs.sort((a, b) => b.naturalWidth * b.naturalHeight - a.naturalWidth * a.naturalHeight);
      src = imgs[0].currentSrc || imgs[0].src;
      break;
    }
  }
  return [e.href, (e.innerText || e.getAttribute('aria-label') || '').slice(0, 300), src];
})"""


def _save_thumbnail(src: str, loaded: dict) -> str:
    """Google's thumbnail of a result, from what the browser already loaded (no extra request to anyone)."""
    try:
        if src.startswith("data:image/"):
            data = base64.b64decode(src.split(",", 1)[1])
        elif src in loaded:
            data = loaded[src].body()
        else:
            return ""
        img = PILImage.open(io.BytesIO(data))
        img.load()
    except Exception:
        return ""
    if min(img.size) < 60:
        return ""
    path = settings.data_dir / "rpa" / "thumbs" / f"{hashlib.sha256(data).hexdigest()[:16]}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(path, "JPEG", quality=92)
    return str(path)


# Google Lens embeds each result as data: [thumbnail, w, h], [full-size image on the shop's CDN, w, h], ...,
# {"2003": [null, id, listing page URL, title, ...]}. Result cards themselves link to an opaque google.com/goto?url=...
_RESULT = re.compile(
    r'\["(https?://[^"]+)",\d+,\d+\],\["(https?://[^"]+)",\d+,\d+\](?:.{0,2000}?)'
    r'\{"2003":\[null,"[^"]*","(https?://[^"]+)","((?:[^"\\]|\\.)*)"', re.S)


def _js_str(s: str) -> str:
    """Decode JSON string escapes such as \\u003d."""
    try:
        return json.loads(f'"{s}"')
    except ValueError:
        return s


def _parse_results(page_html: str, kind: str, loaded: dict) -> dict[str, dict]:
    """Listings from the result data embedded in a Google Lens page (listing page, full-size image, title)."""
    rows: dict[str, dict] = {}
    for thumb, image, page_url, title in _RESULT.findall(html.unescape(page_html)):
        thumb, image, page_url = _js_str(thumb), _js_str(image), _js_str(page_url)
        if page_url in rows or _excluded(page_url) or _excluded(image):
            continue
        rows[page_url] = {"image_url": image, "page_url": page_url, "title": clean_web_text(_js_str(title)),
                          "source": f"google_lens_rpa:{kind}", "thumbnail": _save_thumbnail(thumb, loaded)}
    return rows


def _collect(page, kind: str, loaded: dict) -> dict[str, dict]:
    """Every result on the page = a website showing this (or a similar) image."""
    for _ in range(3):  # results load as you scroll
        page.mouse.wheel(0, 2500)
        page.wait_for_timeout(1200)
    if rows := _parse_results(page.content(), kind, loaded):
        return rows
    rows = {}  # fallback for page layouts with plain result links
    for href, text, thumb_src in page.eval_on_selector_all("a[href]", _LINKS_JS):
        href = _unwrap(href or "")
        if not href.startswith("http") or _excluded(href):
            continue
        title = clean_web_text(text)
        if href not in rows:
            is_image = Path(urlparse(href).path).suffix.lower() in IMAGE_EXTS
            rows[href] = {"image_url": href, "page_url": "" if is_image else href, "title": "",
                          "source": f"google_lens_rpa:{kind}", "thumbnail": ""}
        row = rows[href]  # several links per result (image, title): keep the most descriptive text
        row["title"] = max(row["title"], title, key=len)
        if not row["thumbnail"] and thumb_src:
            row["thumbnail"] = _save_thumbnail(thumb_src, loaded)
    return rows


def lens_search(image_url: str, label: str, log=print) -> list[dict]:
    """Run one Google Lens search for a public image URL; returns listing rows (exact matches first)."""
    global _last_search
    from playwright.sync_api import sync_playwright

    global _paused_until
    if (hit := _cache.get(image_url)) and time.time() - hit[0] < CACHE_SECONDS:
        log("google lens: reusing results from earlier in this session")
        return hit[1]
    if time.time() < _paused_until:  # a Google check was missed: don't keep knocking (that makes it worse)
        raise RuntimeError(f"Google Lens is paused until {datetime.fromtimestamp(_paused_until):%H:%M} because a "
                           f"Google check wasn't completed. Use `d-code-ai lens` (assisted mode) meanwhile.")

    with _lock:  # one Lens search at a time, at human pace
        wait = _last_search + settings.rpa_min_interval - time.time()
        if wait > 0:
            log(f"waiting {wait:.0f}s before the next Google Lens search")
            time.sleep(wait)
        try:
            with sync_playwright() as p:
                channel = None if settings.capture_browser == "chromium" else settings.capture_browser
                ctx = p.chromium.launch_persistent_context(  # own profile: remembers consent, keeps your browser separate
                    str(settings.data_dir / "rpa_profile"), channel=channel, headless=settings.rpa_headless,
                    viewport={"width": 1366, "height": 900}, locale="en-IN")
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                loaded: dict = {}  # images the page loaded (result thumbnails), url -> response
                page.on("response", lambda r: loaded.__setitem__(r.url, r) if r.request.resource_type == "image" else None)
                page.goto(lens_url(image_url), wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(4000)
                if _blocked(page) and not _wait_for_user(page, log):
                    ctx.close()
                    _paused_until = time.time() + settings.rpa_pause_after_check
                    raise RuntimeError(f"Google asked for a human check that wasn't completed - Google Lens paused for "
                                       f"{settings.rpa_pause_after_check // 60} min. Use `d-code-ai lens` (assisted mode) "
                                       f"for this design.")
                stamp = settings.data_dir / "rpa" / f"lens_{label}_{datetime.now():%Y%m%d-%H%M%S}"
                stamp.parent.mkdir(parents=True, exist_ok=True)
                visual = _collect(page, "visual", loaded)
                page.screenshot(path=f"{stamp}.png", full_page=True)
                exact: dict[str, dict] = {}
                tab = next((el for el in page.query_selector_all("a, button, [role=tab], [role=link]")
                            if _EXACT_TAB.match(el.inner_text() or "")), None)
                if tab:
                    if href := tab.get_attribute("href"):  # a plain link: open it (a fresh page, nothing mixed in)
                        page.goto(urljoin(page.url, href), wait_until="domcontentloaded", timeout=60_000)
                    else:
                        tab.click()
                    page.wait_for_timeout(3500)
                    if not (_blocked(page) and not _wait_for_user(page, log)):
                        exact = _collect(page, "exact", loaded)
                        page.screenshot(path=f"{stamp}_exact.png", full_page=True)
                ctx.close()
        finally:
            _last_search = time.time()
    rows = list(exact.values()) + [r for u, r in visual.items() if u not in exact]  # exact matches first
    rows = [r for r in rows if not _own_brand(r) and (r["source"].endswith("exact")
            or not _MALE.search(f"{r['title']} {r['page_url']} {r['image_url']}"))][: settings.rpa_max_results]
    Path(f"{stamp}.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")  # what was found, for the record
    log(f"google lens: {len(exact)} exact, {len(visual)} visual links on the page -> {len(rows)} kept, "
        f"{sum(bool(r['thumbnail']) for r in rows)} with a Lens thumbnail ({stamp.name}.json)")
    _cache[image_url] = (time.time(), rows)
    return rows
