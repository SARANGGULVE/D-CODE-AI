"""Suspect sources: where suspect images come from (a folder, a URL list, pasted links, or a Google Lens hunt).

Every source produces SuspectImage records (downloaded, hashed, with provenance), which pipeline.scan() judges.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from . import rpa_lens
from .config import settings
from .imaging import download_image, list_images, sha256_file, utc_now
from .logs import console
from .schemas import CatalogEntry, SuspectImage


def public_image_url(entry: CatalogEntry) -> str | None:
    url = str(entry.metadata.get("image") or "")
    host = urlparse(url).hostname or ""
    return url if url.startswith("https://") and host not in ("localhost", "127.0.0.1") else None


def targeted(suspects: list[SuspectImage], design_id: str) -> list[SuspectImage]:
    """Make the judge always compare these suspects with the design they were found for."""
    return [s.model_copy(update={"target_design": design_id}) for s in suspects]


def suspects_from_folder(folder: Path) -> list[SuspectImage]:
    return [SuspectImage(suspect_id=p.stem, path=str(p), sha256=sha256_file(p), retrieved_at=utc_now())
            for p in list_images(folder)]


def suspects_from_urls(rows: list[dict]) -> list[SuspectImage]:
    """rows: [{"image_url", "page_url", "title", "thumbnail"?}] - downloads and hashes each image once.
    If the website refuses the download (403, robots.txt, ...) but Google Lens showed a thumbnail of the result,
    that thumbnail is used instead - the website itself is not contacted again."""
    out = []
    for url, row in {r["image_url"]: r for r in rows if r.get("image_url")}.items():
        image_from = "listing"
        try:
            path = download_image(url, settings.downloads_dir)
        except Exception as exc:
            if not (thumb := row.get("thumbnail")) or not Path(thumb).exists():
                console.print(f"[yellow]skip[/] {url}: {exc}")
                continue
            path, image_from = Path(thumb), "google_lens_thumbnail"
            console.print(f"[yellow]site refused the download[/] ({str(exc)[:80]}) - using Google Lens' thumbnail of {url}")
        out.append(SuspectImage(suspect_id=path.stem, path=str(path), sha256=sha256_file(path), source_url=url,
                                page_url=row.get("page_url", ""), title=row.get("title", ""),
                                found_by=row.get("source", ""), image_from=image_from, retrieved_at=utc_now()))
    return out


def read_url_file(path: Path) -> list[dict]:
    """One image URL per line, optionally followed by the product page URL."""
    lines = [ln.split() for ln in path.read_text(encoding="utf-8").splitlines()]
    return [{"image_url": p[0], "page_url": p[1] if len(p) > 1 else ""} for p in lines if p and not p[0].startswith("#")]


def hunt(catalog: list[CatalogEntry], design_ids: list[str] | None = None) -> list[SuspectImage]:
    """Google Lens (RPA, visible Edge window) on each chosen design's photo -> the listings it shows are downloaded
    as suspects, each always judged against the design it was found for."""
    suspects = []
    for entry in (e for e in catalog if not design_ids or e.design_id in design_ids):
        if not (image_url := public_image_url(entry)):
            console.print(f"[yellow]skip {entry.design_id}[/]: no public image URL - use `d-code-ai lens` (assisted)")
            continue
        console.print(f"[cyan]google lens[/] searching with {entry.design_id}'s photo")
        try:
            rows = rpa_lens.lens_search(image_url, entry.design_id, log=lambda m: console.print(f"  {m}"))
        except Exception as exc:
            console.print(f"  [red]google lens failed[/]: {exc}")
            continue
        exact = sum(r["source"].endswith("exact") for r in rows)
        console.print(f"  {exact} exact + {len(rows) - exact} visual matches")
        suspects += targeted(suspects_from_urls(rows), entry.design_id)
    return suspects
