"""Forecast tiers (T0, T1, T2, T3, T11, T12) of our catalog styles, from the company API's /api/style-tiers.

The tier is the externally maintained forecastStatus of each style (the same tiers as the Sales Forecasting
dashboard). Read live and cached for a few minutes; if the API is unreachable the last good copy is used, and with
none at all every style is simply untiered (the UI then hides the tier tabs).
"""

from __future__ import annotations

import os
import re
import threading
import time

import httpx

TIER_ORDER = ("T0", "T1", "T2", "T3", "T11", "T12")
HIDDEN_TIERS = frozenset({"T11", "T12"})  # left out of the catalog / hunt lists and the tier tabs
CACHE_SECONDS = 300

_lock = threading.Lock()
_cache: tuple[float, dict[str, str]] = (0.0, {})


def tiers_api_url() -> str:
    if url := os.getenv("TIERS_API_URL"):
        return url
    catalog = os.getenv("CATALOG_API_URL", "https://demand-forecasting-api-174773483931.asia-south1.run.app/api/style-tiers")
    return re.sub(r"/api/designs/?$", "/api/style-tiers", catalog)  # the live catalog URL already is style-tiers


def refresh() -> None:
    """Forget the cached tiers (called after a catalog sync)."""
    global _cache
    with _lock:
        _cache = (0.0, _cache[1])


def style_tiers() -> dict[str, str]:
    """style id -> tier, e.g. {"009-03": "T3"}."""
    global _cache
    with _lock:
        if time.time() - _cache[0] < CACHE_SECONDS:
            return _cache[1]
        try:
            data = httpx.get(tiers_api_url(), timeout=15).raise_for_status().json()
            mapping = {s["name"]: s.get("tier") or t["tier"] for t in data.get("tiers", []) for s in t.get("styles", [])}
            _cache = (time.time(), mapping)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            _cache = (time.time() - CACHE_SECONDS + 30, _cache[1])  # keep the last good copy, retry in 30 s
        return _cache[1]


def tier_sort_key(tier: str) -> tuple[int, str]:
    return (TIER_ORDER.index(tier), tier) if tier in TIER_ORDER else (len(TIER_ORDER), tier)
