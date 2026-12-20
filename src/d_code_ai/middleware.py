"""API server middleware, applied by install(app). Request order (outermost first):

  TrustedHost   reject requests whose Host header isn't ALLOWED_HOSTS (DNS-rebinding protection)
  CORS          browsers may call the API only from CORS_ORIGINS (the React app)
  request ctx   X-Request-ID + X-Response-Time headers, one access-log line per request,
                security headers, JSON error body (with the request id) for unhandled exceptions
  rate limit    per client IP: RATE_LIMIT_PER_MIN for everything, JOB_RATE_LIMIT_PER_MIN for starting scans/hunts
  upload limit  413 when the body is larger than MAX_UPLOAD_MB
  GZip          compress JSON responses over 1 KB
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse

from .config import settings

log = logging.getLogger("d_code_ai.api")
JOB_PATHS = {"/api/scan", "/api/hunt", "/api/lens", "/api/catalog/sync"}
QUIET_PATHS = ("/api/jobs/", "/api/file")  # polled / image requests: logged at DEBUG only
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class SlidingWindowLimiter:
    """Allow `limit` hits per key in any 60-second window."""

    def __init__(self, limit: int):
        self.limit, self.hits, self.lock = limit, defaultdict(deque), threading.Lock()

    def retry_after(self, key: str) -> int:
        """0 if allowed (and counted), else seconds until the next hit is allowed."""
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.limit:
                return int(60 - (now - q[0])) + 1
            q.append(now)
            return 0


def install(app: FastAPI) -> None:
    general = SlidingWindowLimiter(settings.rate_limit_per_min)
    jobs = SlidingWindowLimiter(settings.job_rate_limit_per_min)
    max_body = settings.max_upload_mb * 1024 * 1024

    # Starlette runs the LAST added middleware first, so add innermost first.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def limits(request: Request, call_next):
        ip = request.client.host if request.client else "unknown"
        # images (a catalog page shows ~60) and job polling are cheap reads: not counted
        wait = 0 if request.method == "GET" and request.url.path.startswith(QUIET_PATHS) else general.retry_after(ip)
        if not wait and request.method == "POST" and request.url.path in JOB_PATHS:
            wait = jobs.retry_after(ip)
        if wait:
            return JSONResponse({"detail": "Too many requests - slow down."}, 429, {"Retry-After": str(wait)})
        if int(request.headers.get("content-length") or 0) > max_body:
            return JSONResponse({"detail": f"Upload larger than {settings.max_upload_mb} MB."}, 413)
        return await call_next(request)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id", "")[:64] or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:  # unhandled bug: log it with the request id, don't leak a stack trace to the client
            log.exception("request %s %s %s failed", rid, request.method, request.url.path)
            response = JSONResponse({"detail": "Internal server error", "request_id": rid}, 500)
        ms = (time.perf_counter() - start) * 1000
        response.headers.update({"X-Request-ID": rid, "X-Response-Time": f"{ms:.0f}ms", **SECURITY_HEADERS})
        level = logging.DEBUG if request.url.path.startswith(QUIET_PATHS) and response.status_code < 400 else logging.INFO
        log.log(level, "%s %s %s -> %s in %.0fms", rid, request.method, request.url.path, response.status_code, ms)
        return response

    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["GET", "POST"],
                       allow_headers=["*"], expose_headers=["X-Request-ID", "X-Response-Time"])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
