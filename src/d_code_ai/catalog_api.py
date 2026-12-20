"""Import the company design catalog from the company API.

Two response formats are understood:
  /api/style-tiers (live):  {"tiers": [{"tier": "T0", "styles": [{"name": "084-01", "tier": "T0", "imageUrl": url}]}]}
  /api/designs (older):     {"snapshot", "count", "designs": [{"image": url, "style": "001-01", ...metadata}]}

Only styles in the tiers we work with are downloaded (T0-T3; tiers.HIDDEN_TIERS = T11/T12 are skipped).
Images are saved as <out>/<style>.<ext>; metadata goes to <out>/_metadata.json. Nothing is ever removed: styles that
are no longer listed keep their image and metadata, and details we already have (colour, fabric, ...) are kept.
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import httpx

from .imaging import IMAGE_EXTS
from .tiers import HIDDEN_TIERS
from .logs import console

METADATA_FILE = "_metadata.json"


def _download(url: str, dest: Path) -> str:
    if dest.exists() and dest.stat().st_size:
        return "cached"
    resp = httpx.get(url, follow_redirects=True, timeout=30)
    resp.raise_for_status()
    if not resp.headers.get("content-type", "").startswith("image/"):
        raise ValueError(f"not an image ({resp.headers.get('content-type')})")
    dest.write_bytes(resp.content)
    return "downloaded"


def _designs(payload: dict) -> list[dict]:
    """Normalise either API format to [{"style", "image", ...metadata}]."""
    if "tiers" in payload:
        return [{"style": s["name"], "image": s.get("imageUrl", ""), "tier": s.get("tier") or t.get("tier", "")}
                for t in payload["tiers"] for s in t.get("styles", []) if s.get("name")]
    return payload.get("designs", [])


def fetch_catalog(api_url: str, out_dir: Path, workers: int = 8, limit: int | None = None) -> list[str]:
    """Download T0-T3 designs not present yet. Returns the style ids that are new to us: newly downloaded, or
    already stored but just moved from T11/T12 into T0-T3."""
    payload = httpx.get(api_url, timeout=60).raise_for_status().json()
    designs = _designs(payload)
    console.print(f"Catalog API ({urlparse(api_url).netloc}): {len(designs)} designs")
    out_dir.mkdir(parents=True, exist_ok=True)
    existing = {p.stem: p for p in out_dir.iterdir() if p.suffix.lower() in IMAGE_EXTS}
    metadata = load_metadata(out_dir)

    jobs, hidden = {}, {}  # file stem -> (url, dest, metadata)
    for d in designs:
        if d.get("image") and d.get("style"):
            stem = re.sub(r"[^A-Za-z0-9._-]+", "_", d["style"])
            if d.get("tier") in HIDDEN_TIERS:
                hidden[stem] = d
                continue
            ext = Path(urlparse(d["image"]).path).suffix.lower()
            dest = existing.get(stem) or out_dir / f"{stem}{ext if ext in IMAGE_EXTS else '.jpg'}"  # never re-download
            jobs[stem] = (d["image"], dest, d)
    jobs = dict(list(jobs.items())[:limit])

    counts = {"downloaded": 0, "cached": 0, "failed": 0}
    new = [s for s, (_, dest, d) in jobs.items()  # stored while in T11/T12, now T0-T3
           if dest.exists() and metadata.get(s, {}).get("tier") in HIDDEN_TIERS]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for stem, outcome in zip(jobs, pool.map(lambda j: _safe_download(*j[:2]), jobs.values())):
            counts["failed" if isinstance(outcome, Exception) else outcome] += 1
            if isinstance(outcome, Exception):
                console.print(f"[yellow]failed[/] {stem}: {outcome}")
            elif outcome == "downloaded":
                new.append(stem)

    # merge: keep every style and every detail we already know; keep tiers current (also of stored T11/T12 styles)
    current = {s: (dest, d) for s, (_, dest, d) in jobs.items()} | {s: (existing.get(s), d) for s, d in hidden.items()}
    for stem, (dest, meta) in current.items():
        if dest is not None and dest.exists():
            known = metadata.get(stem, {})
            metadata[stem] = {**meta, **known, **({"tier": meta["tier"]} if meta.get("tier") else {})}
    (out_dir / METADATA_FILE).write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    console.print(f"[green]Done[/]: {counts['downloaded']} new, {counts['cached']} already present, "
                  f"{counts['failed']} failed, {len(hidden)} skipped (T11/T12), "
                  f"{len(designs) - len(jobs) - len(hidden)} without an image.")
    return new


def _safe_download(url: str, dest: Path) -> str | Exception:
    try:
        return _download(url, dest)
    except Exception as exc:
        return exc


def load_metadata(folder: Path) -> dict[str, dict]:
    path = folder / METADATA_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
