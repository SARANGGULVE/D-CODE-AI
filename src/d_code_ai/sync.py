"""Catalog sync: new designs launched in the company catalog are downloaded and indexed automatically.

    sync_catalog()  1. reads the live catalog API (CATALOG_API_URL, /api/style-tiers) and downloads styles we don't have
                    2. AI-indexes those new styles (only them - older never-indexed designs stay a manual `index` job,
                       so a sync never burns through the Gemini quota)
                    3. remembers styles it could not index yet (e.g. Gemini unavailable) and retries them next time

The API server runs it every AUTO_SYNC_HOURS (and shortly after start); `d-code-ai sync` runs it once.
"""

from __future__ import annotations

import json
from datetime import datetime

from . import tiers
from .catalog import build_catalog, load_catalog
from .catalog_api import fetch_catalog
from .config import settings
from .logs import console


def _state_path():
    return settings.data_dir / "catalog_sync.json"


def last_sync() -> dict:
    p = _state_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def sync_catalog() -> dict:
    state = last_sync()
    new = fetch_catalog(settings.catalog_api_url, settings.designs_dir)
    style_tier = tiers.style_tiers()
    pending = sorted(s for s in set(state.get("pending", [])) | set(new)  # downloaded by a sync, not indexed yet
                     if style_tier.get(s) not in tiers.HIDDEN_TIERS)  # a style moved to T11/T12 is dropped
    indexed = []
    if pending and settings.google_api_key:
        console.print(f"Indexing {len(pending)} new design(s): {', '.join(pending[:20])}{' ...' if len(pending) > 20 else ''}")
        build_catalog(settings.designs_dir, workers=2, only=set(pending))
        done = {e.design_id for e in load_catalog()}
        indexed = [s for s in pending if s in done]
    elif pending:
        console.print("[yellow]GOOGLE_API_KEY is not set - new designs will be indexed on a later sync[/]")
    tiers.refresh()
    state = {"time": datetime.now().isoformat(timespec="seconds"), "new": new, "indexed": indexed,
             "pending": [s for s in pending if s not in indexed]}
    _state_path().parent.mkdir(parents=True, exist_ok=True)
    _state_path().write_text(json.dumps(state, indent=2), encoding="utf-8")
    console.print(f"[green]Catalog sync done[/]: {len(new)} new design(s), {len(indexed)} indexed"
                  + (f", {len(state['pending'])} waiting to be indexed" if state["pending"] else ""))
    return state
