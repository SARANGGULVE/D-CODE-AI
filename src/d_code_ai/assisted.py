"""Assisted Google Lens (human in the loop): YOU run the Google Lens search, the tool does everything else.

  1. lens_link(design)   - opens Google Lens on our design photo (one click when the photo has a public URL)
  2. you look at the Lens results in your own browser and copy the links of listings that look like copies
  3. leads_from_text()   - paste them (any text: links are extracted, Google redirect links unwrapped)
  4. the normal pipeline downloads each listing, judges it against THIS design, and captures the page for evidence

No automated queries are sent to Google, so nothing here breaks Google's terms.
"""

from __future__ import annotations

import re
import subprocess
import sys
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .imaging import IMAGE_EXTS
from .rpa_lens import lens_url
from .schemas import CatalogEntry
from .sources import public_image_url, targeted  # noqa: F401  (domain helpers; re-exported for callers)

LENS_SEARCH_PAGE = "https://lens.google.com/"
_URL = re.compile(r"https?://[^\s<>\"'()\[\]]+")
_GOOGLE = re.compile(r"(^|\.)(google\.[a-z.]+|gstatic\.com|googleusercontent\.com|googleapis\.com)$")


def lens_link(entry: CatalogEntry) -> str:
    """Google Lens already showing results for this design, or the Lens page to paste the image into."""
    url = public_image_url(entry)
    return lens_url(url) if url else LENS_SEARCH_PAGE


def _unwrap(url: str) -> str:
    """google.com/url?q=<real link> -> real link."""
    p = urlparse(url)
    if _GOOGLE.search(p.hostname or "") and p.path == "/url":
        return (parse_qs(p.query).get("q") or parse_qs(p.query).get("url") or [url])[0]
    return url


def leads_from_text(text: str) -> list[dict]:
    """Extract listing links from pasted text: one row per unique link, Google's own pages dropped."""
    rows: dict[str, dict] = {}
    for raw in _URL.findall(text):
        url = _unwrap(raw.rstrip(".,;"))
        if _GOOGLE.search(urlparse(url).hostname or ""):
            continue  # Lens/Google pages and Google-hosted thumbnails are not the copier's listing
        is_image = Path(urlparse(url).path).suffix.lower() in IMAGE_EXTS
        rows.setdefault(url, {"image_url": url, "page_url": "" if is_image else url, "title": "",
                              "source": "google_lens:assisted"})
    return list(rows.values())


def copy_image_to_clipboard(path: Path) -> bool:
    """Windows: put the design image on the clipboard so it can be pasted into Google Lens with Ctrl+V."""
    if sys.platform != "win32":
        return False
    quoted = str(path.resolve()).replace("'", "''")  # PowerShell single-quoted string literal
    script = ("Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
              f"[Windows.Forms.Clipboard]::SetImage([Drawing.Image]::FromFile('{quoted}'))")
    try:
        return subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script],
                              capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def open_lens(entry: CatalogEntry) -> str:
    """CLI helper: open Google Lens for this design in the default browser; returns what the user should do."""
    link = lens_link(entry)
    webbrowser.open(link)
    if link != LENS_SEARCH_PAGE:
        return "Google Lens opened with this design."
    if copy_image_to_clipboard(Path(entry.path)):
        return "Google Lens opened and the design image is on your clipboard: click the Lens page and press Ctrl+V."
    return f"Google Lens opened: upload {entry.path} there."
