"""Settings, read from the project's .env (or real environment variables, which take precedence)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]  # folder holding pyproject.toml
load_dotenv(PROJECT_ROOT / ".env")  # always the project's .env, whatever folder we run from


def _env(name: str, default, cast=str):
    """Setting from the environment; lists are comma-separated, relative paths resolve to the project root."""
    raw = os.getenv(name, str(default) if not isinstance(default, tuple) else ",".join(default))
    if cast is tuple:
        return tuple(x.strip() for x in raw.split(",") if x.strip())
    if cast is Path:
        return Path(raw) if Path(raw).is_absolute() else PROJECT_ROOT / raw
    return cast(raw)


def _f(name: str, default, cast=str):
    return field(default_factory=lambda: _env(name, default, cast))


@dataclass(frozen=True)
class Settings:
    google_api_key: str = _f("GOOGLE_API_KEY", "")
    # Gemini models: Design Analyst / Similarity Judge (decides the legal line) / Legal Evidence Officer
    vision_model: str = _f("GEMINI_MODEL", "gemini-3.5-flash-lite")
    judge_model: str = _f("GEMINI_JUDGE_MODEL", "gemini-3.5-flash")
    text_model: str = _f("GEMINI_TEXT_MODEL", os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    fallback_models: tuple = _f("GEMINI_FALLBACK_MODELS", ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite"), tuple)
    retries: int = _f("GEMINI_RETRIES", 3, int)
    image_max_side: int = _f("GEMINI_IMAGE_MAX_SIDE", 1024, int)  # px sent to the model

    legal_threshold: float = _f("LEGAL_THRESHOLD", 90.0, float)  # final % for a legal-action candidate
    review_threshold: float = _f("REVIEW_THRESHOLD", 75.0, float)  # final % for manual review
    judge_top_k: int = _f("JUDGE_TOP_K", 3, int)  # catalog designs the judge compares per suspect

    company_name: str = _f("COMPANY_NAME", "Our Company")
    jurisdiction: str = _f("LEGAL_JURISDICTION", "India")

    own_domains: tuple = _f("OWN_DOMAINS", (), tuple)  # our own shops: their listings are never flagged
    own_brands: tuple = _f("OWN_BRANDS", (), tuple)  # our brand names: our own marketplace listings are never flagged

    # Playwright browser (installed Edge; no browser download) for RPA Google Lens + evidence capture
    capture_browser: str = _f("CAPTURE_BROWSER_CHANNEL", "msedge")  # msedge | chrome | chromium
    capture_pages: bool = _f("CAPTURE_PAGES", "true", lambda v: v.lower() in ("1", "true", "yes"))

    # RPA Google Lens (finds suspects for `hunt`)
    rpa_lens: bool = _f("RPA_LENS", "true", lambda v: v.lower() in ("1", "true", "yes"))
    rpa_headless: bool = _f("RPA_HEADLESS", "false", lambda v: v.lower() in ("1", "true", "yes"))
    rpa_min_interval: float = _f("RPA_MIN_INTERVAL", 45, float)  # seconds between Lens searches (human pace)
    rpa_wait_for_user: int = _f("RPA_WAIT_FOR_USER", 180, int)  # seconds to wait for you to clear a Google check
    rpa_max_results: int = _f("RPA_MAX_RESULTS", 25, int)
    rpa_pause_after_check: int = _f("RPA_PAUSE_AFTER_CHECK", 900, int)  # seconds Lens pauses after a missed check

    # Agent harness
    trace_runs: bool = _f("HARNESS_TRACE", "true", lambda v: v.lower() in ("1", "true", "yes"))

    # Outbound HTTP (downloads): politeness + reliability
    http_min_interval: float = _f("HTTP_MIN_INTERVAL", 1.0, float)  # seconds between requests to one domain
    http_respect_robots: bool = _f("HTTP_RESPECT_ROBOTS", "true", lambda v: v.lower() in ("1", "true", "yes"))
    http_retries: int = _f("HTTP_RETRIES", 3, int)
    http_cache_hours: float = _f("HTTP_CACHE_HOURS", 24, float)  # 0 = no cache

    # API server
    cors_origins: tuple = _f("CORS_ORIGINS", ("http://localhost:5173", "http://127.0.0.1:5173"), tuple)
    allowed_hosts: tuple = _f("ALLOWED_HOSTS", ("localhost", "127.0.0.1"), tuple)
    rate_limit_per_min: int = _f("RATE_LIMIT_PER_MIN", 240, int)  # all requests, per client IP
    job_rate_limit_per_min: int = _f("JOB_RATE_LIMIT_PER_MIN", 6, int)  # scan/hunt starts, per client IP
    max_upload_mb: int = _f("MAX_UPLOAD_MB", 50, int)

    # Company catalog (live): new designs are downloaded + indexed automatically every AUTO_SYNC_HOURS (0 = off)
    catalog_api_url: str = _f("CATALOG_API_URL", "https://demand-forecasting-api-174773483931.asia-south1.run.app/api/style-tiers")
    auto_sync_hours: float = _f("AUTO_SYNC_HOURS", 6, float)

    data_dir: Path = _f("DATA_DIR", "data", Path)
    reports_dir: Path = _f("REPORTS_DIR", "reports", Path)

    @property
    def catalog_index_path(self) -> Path:
        return self.data_dir / "catalog_index.json"

    @property
    def downloads_dir(self) -> Path:
        return self.data_dir / "downloads"

    @property
    def designs_dir(self) -> Path:
        return self.data_dir / "company_designs"

    @property
    def traces_path(self) -> Path:
        return self.data_dir / "traces" / "agent_runs.jsonl"

    @property
    def http_cache_dir(self) -> Path:
        return self.data_dir / "http_cache"

    def require_key(self) -> None:
        if not self.google_api_key:
            raise SystemExit("GOOGLE_API_KEY is not set. Get one at https://aistudio.google.com/apikey and add it to .env.")


settings = Settings()
