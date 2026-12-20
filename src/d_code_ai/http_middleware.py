"""Outbound HTTP middleware: every download goes through one httpx transport that

  1. checks robots.txt (sites that disallow our crawler are skipped, never worked around)
  2. throttles each domain (HTTP_MIN_INTERVAL seconds between requests)
  3. retries connection errors, 429 and 5xx with exponential backoff (honours Retry-After)
  4. caches successful GET responses on disk (HTTP_CACHE_HOURS) so re-runs don't re-download

  polite_client()  - for fetching third-party web pages / images
  api_client()     - for Google APIs: retries only (no robots, no cache)
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from urllib.robotparser import RobotFileParser

import httpx

from .config import settings

USER_AGENT = "Mozilla/5.0 (compatible; design-protection-scanner)"  # honest client identity
ROBOTS_AGENT = "design-protection-scanner"
RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_BODY_BYTES = 15 * 1024 * 1024


class RobotsDisallowed(httpx.HTTPError):
    def __init__(self, url: str):
        super().__init__(f"robots.txt disallows fetching {url}")


class PoliteTransport(httpx.BaseTransport):
    def __init__(self, robots: bool = True, cache: bool = True, throttle: bool = True):
        self.inner = httpx.HTTPTransport()
        self.robots = robots and settings.http_respect_robots
        self.cache = cache and settings.http_cache_hours > 0
        self.throttle = throttle
        self._lock = threading.Lock()
        self._last: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | None] = {}

    # ---------------------------------------------------------------- pipeline
    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self.robots and not self._allowed(request.url):
            raise RobotsDisallowed(str(request.url))
        if self.cache and request.method == "GET" and (hit := self._cache_get(request)):
            return hit
        resp = self._send_with_retry(request)
        if self.cache and request.method == "GET" and resp.status_code == 200:
            return self._cache_put(request, resp)
        return resp

    def close(self) -> None:
        pass  # shared by every client (throttle + robots state must survive), so `with client:` must not close it

    # ---------------------------------------------------------------- retry + throttle
    def _send_with_retry(self, request: httpx.Request) -> httpx.Response:
        for attempt in range(settings.http_retries + 1):
            self._wait_turn(request.url.host)
            try:
                resp = self.inner.handle_request(request)
            except (httpx.ConnectError, httpx.ReadTimeout, httpx.ConnectTimeout, httpx.RemoteProtocolError):
                if attempt == settings.http_retries:
                    raise
                time.sleep(2**attempt)
                continue
            if resp.status_code not in RETRY_STATUS or attempt == settings.http_retries:
                return resp
            delay = _retry_after(resp) or 2**attempt
            resp.close()
            time.sleep(min(delay, 30))
        raise RuntimeError("unreachable")

    def _wait_turn(self, host: str) -> None:
        if not self.throttle:
            return
        with self._lock:  # reserve the next free slot for this domain
            now = time.monotonic()
            slot = max(now, self._last.get(host, 0) + settings.http_min_interval)
            self._last[host] = slot
        time.sleep(max(0.0, slot - now))

    # ---------------------------------------------------------------- robots.txt
    def _allowed(self, url: httpx.URL) -> bool:
        origin = f"{url.scheme}://{url.netloc.decode()}"
        if origin not in self._robots:
            self._robots[origin] = self._load_robots(origin)
        parser = self._robots[origin]
        return parser is None or parser.can_fetch(ROBOTS_AGENT, str(url))

    def _load_robots(self, origin: str) -> RobotFileParser | None:
        parser = RobotFileParser()
        try:
            self._wait_turn(httpx.URL(origin).host)
            resp = self.inner.handle_request(httpx.Request("GET", f"{origin}/robots.txt", headers={"User-Agent": USER_AGENT}))
            body = b"".join(resp.stream)[:512_000]
        except httpx.HTTPError:
            return None  # robots.txt unreachable: no rules known
        if resp.status_code in (401, 403):
            parser.disallow_all = True
        elif resp.status_code >= 400:
            return None  # no robots.txt = everything allowed
        else:
            parser.parse(body.decode("utf-8", "ignore").splitlines())
        return parser

    # ---------------------------------------------------------------- disk cache
    def _cache_paths(self, request: httpx.Request):
        key = hashlib.sha256(str(request.url).encode()).hexdigest()
        return settings.http_cache_dir / f"{key}.bin", settings.http_cache_dir / f"{key}.json"

    def _cache_get(self, request: httpx.Request) -> httpx.Response | None:
        body, meta = self._cache_paths(request)
        if not meta.exists() or time.time() - meta.stat().st_mtime > settings.http_cache_hours * 3600:
            return None
        info = json.loads(meta.read_text("utf-8"))
        return httpx.Response(info["status"], headers=info["headers"], content=body.read_bytes(), request=request)

    def _cache_put(self, request: httpx.Request, resp: httpx.Response) -> httpx.Response:
        chunks, size = [], 0
        for chunk in resp.stream:  # raw (possibly compressed) bytes; httpx decodes them for the caller
            size += len(chunk)
            if size > MAX_BODY_BYTES:
                resp.close()
                raise ValueError(f"Too large: {request.url}")
            chunks.append(chunk)
        resp.close()
        data = b"".join(chunks)
        headers = [(k, v) for k, v in resp.headers.multi_items() if k.lower() not in ("content-length", "transfer-encoding")]
        body, meta = self._cache_paths(request)
        body.parent.mkdir(parents=True, exist_ok=True)
        body.write_bytes(data)
        meta.write_text(json.dumps({"url": str(request.url), "status": resp.status_code, "headers": headers}), "utf-8")
        return httpx.Response(resp.status_code, headers=headers, content=data, request=request)


def _retry_after(resp: httpx.Response) -> float | None:
    try:
        return float(resp.headers.get("retry-after", ""))
    except ValueError:
        return None


_polite = PoliteTransport()
_api = PoliteTransport(robots=False, cache=False, throttle=False)


def robots_allows(url: str) -> bool:
    return not _polite.robots or _polite._allowed(httpx.URL(url))


def polite_client(timeout: float = 20) -> httpx.Client:
    """Client for third-party sites: robots.txt, per-domain throttle, retries, disk cache. Shared transport state."""
    return httpx.Client(transport=_polite, follow_redirects=True, timeout=timeout, headers={"User-Agent": USER_AGENT})


def api_client(timeout: float = 60) -> httpx.Client:
    return httpx.Client(transport=_api, timeout=timeout, headers={"User-Agent": USER_AGENT})
