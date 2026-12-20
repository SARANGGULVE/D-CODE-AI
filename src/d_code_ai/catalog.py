"""Catalog repository: our indexed designs (data/catalog_index.json) - load, save, build.

load_catalog() keeps the parsed index in memory and re-reads the file only when it changes (modified time + size).
The index holds a 2048-number description vector per design, so parsing it on every API request was the slowest
part of the web UI. Entries are shared read-only objects: callers must not modify them.
"""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import agents
from .catalog_api import load_metadata
from .config import settings
from .imaging import fingerprint, list_images, sha256_file
from .tiers import HIDDEN_TIERS
from .logs import console
from .schemas import CatalogEntry
from .textsim import embed_text, profile_text

CATALOG_FACT_KEYS = ("subCategory", "colour", "fabric", "neck", "sleeve", "embroidery", "dupattaType", "dupattaEmbroidery")

_lock = threading.Lock()
_cache: tuple[tuple[str, int, int], list[CatalogEntry]] | None = None  # ((path, mtime_ns, size), entries)


def load_catalog(required: bool = False) -> list[CatalogEntry]:
    global _cache
    path = settings.catalog_index_path
    catalog: list[CatalogEntry] = []
    if path.exists():
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
        with _lock:
            if _cache is None or _cache[0] != key:
                _cache = (key, [CatalogEntry.model_validate(e) for e in json.loads(path.read_text("utf-8"))])
            catalog = list(_cache[1])
    if required and not catalog:
        raise SystemExit("Catalog index is empty - run `d-code-ai index` successfully before scanning.")
    return catalog


def _save_catalog(entries: list[CatalogEntry]) -> None:
    path = settings.catalog_index_path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps([e.model_dump() for e in entries]), encoding="utf-8")
    tmp.replace(path)  # atomic: an interrupted run never corrupts the index


def _merged(by_sha: dict[str, CatalogEntry]) -> dict[str, CatalogEntry]:
    """Profiles on disk + ours: another process (the server's sync, a CLI `index`) may have saved new ones meanwhile."""
    return {**{e.sha256: e for e in load_catalog()}, **by_sha}


def build_catalog(folder: Path, workers: int = 4, limit: int | None = None,
                  only: set[str] | None = None) -> list[CatalogEntry]:
    """Profile every design once. Cached by SHA-256, so re-runs resume where they stopped and styles sharing an
    identical image are analysed once. `only`: analyse just these design ids; `limit`: analyse at most N new images.
    Either way every design already profiled stays in the index."""
    metadata = load_metadata(folder)
    by_sha = {e.sha256: e for e in load_catalog()}
    hashed = [(img, sha256_file(img)) for img in list_images(folder)]
    todo: dict[str, Path] = {}  # hash -> first image with that content still needing analysis
    for img, d in hashed:
        if d not in by_sha and (only is None or img.stem in only) and                 metadata.get(img.stem, {}).get("tier") not in HIDDEN_TIERS:  # T11/T12 are never analysed
            todo.setdefault(d, img)
    todo = dict(list(todo.items())[:limit])  # a trial run analyses fewer images; it never shrinks the index
    console.print(f"{len(hashed)} images, {len({d for _, d in hashed})} unique, {len(todo)} need AI analysis")

    def analyse(img: Path, digest: str) -> CatalogEntry:
        meta = metadata.get(img.stem, {})
        profile = agents.analyse_design(img, {k: meta[k] for k in CATALOG_FACT_KEYS if meta.get(k)})
        return CatalogEntry(design_id=img.stem, path=str(img), sha256=digest, fingerprint=fingerprint(img),
                            profile=profile, embedding=embed_text(profile_text(profile)), metadata=meta)

    failed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(analyse, img, d): img for d, img in todo.items()}
        for i, fut in enumerate(as_completed(futures), 1):
            try:
                entry = fut.result()
                by_sha[entry.sha256] = entry
                console.print(f"[cyan]{i}/{len(todo)}[/] {futures[fut].name}: {entry.profile.summary[:80]}")
            except Exception as exc:
                failed += 1
                console.print(f"[red]failed[/] {futures[fut].name}: {exc}")
            if i % 25 == 0:
                by_sha = _merged(by_sha)
                _save_catalog(list(by_sha.values()))  # checkpoint

    by_sha = _merged(by_sha)
    entries = [by_sha[d].model_copy(update={"design_id": img.stem, "path": str(img), "metadata": metadata.get(img.stem, {})})
               for img, d in hashed if d in by_sha and img.exists()]  # a photo deleted meanwhile drops out
    _save_catalog(entries)
    console.print(f"[green]Indexed {len(entries)} designs[/] ({failed} failed - re-run to retry) -> {settings.catalog_index_path}")
    return entries
