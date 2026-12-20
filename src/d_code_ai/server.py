"""HTTP API for the React frontend:  uv run d-code-ai serve  (http://127.0.0.1:8100, docs at /docs).

Scans and hunts take minutes, so they run as background jobs, one at a time (so they never compete for the
same API quota); the UI polls /api/jobs/{id} for the live log and the report it produced.
"""

from __future__ import annotations

import json
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from rich.console import Console

from . import assisted, middleware, pipeline, sync, tiers
from .catalog_api import load_metadata
from .config import PROJECT_ROOT, settings
from .imaging import IMAGE_EXTS, list_images
from .logs import log_to
from .report import write_report

app = FastAPI(title="D-CODE AI - Design Copy Detection API")
middleware.install(app)  # trusted host, CORS, request id + access log, security headers, rate limit, gzip
SERVABLE = [settings.data_dir.resolve(), settings.reports_dir.resolve()]  # the only folders /api/file may read


# ------------------------------------------------------------------ background jobs
class Job(BaseModel):
    id: str
    kind: Literal["scan", "hunt", "lens", "sync"]
    status: Literal["queued", "running", "done", "failed"] = "queued"
    created_at: str
    finished_at: str | None = None
    log: list[str] = []
    report_id: str | None = None
    error: str | None = None
    summary: dict = {}


jobs: dict[str, Job] = {}
executor = ThreadPoolExecutor(max_workers=1)


class _JobLog:
    """File-like sink that turns the pipeline's console output into job log lines."""

    def __init__(self, job: Job):
        self.job, self.buf = job, ""

    def write(self, text: str) -> int:
        *lines, self.buf = (self.buf + text).split("\n")
        self.job.log = (self.job.log + [ln for ln in lines if ln.strip()])[-500:]
        return len(text)

    def flush(self) -> None:
        pass


def _start(kind: str, work) -> Job:
    job = jobs[uid] = Job(id=(uid := uuid.uuid4().hex[:12]), kind=kind, created_at=_now())

    def run():
        job.status = "running"
        with log_to(Console(file=_JobLog(job), width=200, color_system=None)):  # this job's output -> its log
            try:
                results = work()
                run_dir = write_report(results)  # legal-action + manual-review matches; None when there were none
                job.report_id = run_dir.name if run_dir else None
                job.summary = _counts(r.decision.value for r in results)
                job.status = "done"
            except BaseException as exc:  # SystemExit from the pipeline is a user-facing error too
                job.error, job.status = str(exc) or type(exc).__name__, "failed"
            finally:
                job.finished_at = _now()

    executor.submit(run)
    return job


def _counts(decisions) -> dict:
    counts = {"checked": 0, "legal_action_candidate": 0, "manual_review": 0, "no_match": 0}
    for d in decisions:
        counts["checked"] += 1
        counts[d] += 1
    return counts


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# ------------------------------------------------------------------ endpoints
@app.get("/api/stats")
def stats():
    # counts leave out hidden tiers (T11/T12), like the catalog and hunt lists
    style_tier = tiers.style_tiers()
    shown = {p.stem for p in (list_images(settings.designs_dir) if settings.designs_dir.exists() else [])
             if style_tier.get(p.stem) not in tiers.HIDDEN_TIERS}
    return {
        "designs_total": len(shown),
        "designs_indexed": len({e.design_id for e in pipeline.load_catalog()} & shown),
        "reports": len(_report_dirs()),
        "legal_threshold": settings.legal_threshold,
        "review_threshold": settings.review_threshold,
        "models": {"analyst": settings.vision_model, "judge": settings.judge_model, "text": settings.text_model},
        "company": settings.company_name,
        "api_key_set": bool(settings.google_api_key),
        "catalog_sync": {**sync.last_sync(), "every_hours": settings.auto_sync_hours},
        "rpa_lens": settings.rpa_lens,
    }


@app.get("/api/catalog")
def catalog(q: str = "", indexed: Literal["all", "indexed", "pending"] = "all", tier: str = "",
            offset: int = 0, limit: int = 60):
    """All company designs, with their AI profile when indexed and their forecast tier (T0...T12)."""
    profiles = {e.design_id: e.profile.model_dump() for e in pipeline.load_catalog()}
    metadata = load_metadata(settings.designs_dir)
    style_tier = tiers.style_tiers()
    items = []
    for path in list_images(settings.designs_dir) if settings.designs_dir.exists() else []:
        if style_tier.get(path.stem) in tiers.HIDDEN_TIERS:
            continue
        profile = profiles.get(path.stem)
        item = {"design_id": path.stem, "image": _file_url(path), "indexed": profile is not None,
                "tier": style_tier.get(path.stem, ""), "metadata": metadata.get(path.stem, {}), "profile": profile}
        if (indexed == "all" or (indexed == "indexed") == item["indexed"]) and (not tier or item["tier"] == tier) and \
                q.lower() in json.dumps(item, ensure_ascii=False).lower():
            items.append(item)
    return {"total": len(items), "items": items[offset : offset + min(limit, 200)]}


@app.get("/api/tiers")
def tier_counts(indexed: Literal["all", "indexed", "pending"] = "all"):
    """Forecast tiers with how many of our designs are in each (optionally only indexed / not indexed ones)."""
    done = {e.design_id for e in pipeline.load_catalog()}
    counts: dict[str, int] = {}
    for path in list_images(settings.designs_dir) if settings.designs_dir.exists() else []:
        t = tiers.style_tiers().get(path.stem)
        if t and t not in tiers.HIDDEN_TIERS and (indexed == "all" or (indexed == "indexed") == (path.stem in done)):
            counts[t] = counts.get(t, 0) + 1
    return [{"tier": t, "count": counts.get(t, 0)} for t in sorted(set(tiers.style_tiers().values()) - tiers.HIDDEN_TIERS, key=tiers.tier_sort_key)]


@app.post("/api/catalog/sync")
def catalog_sync():
    """Download new designs from the live catalog API and index them (also runs every AUTO_SYNC_HOURS)."""
    return _start_sync()


def _start_sync() -> Job:
    running = next((j for j in jobs.values() if j.kind == "sync" and j.status in ("queued", "running")), None)
    return running or _start("sync", lambda: (sync.sync_catalog(), [])[1])  # a sync produces no report


def _auto_sync_loop() -> None:
    """Background: first sync shortly after start, then every AUTO_SYNC_HOURS. Queued like any job (one at a time)."""
    import time

    time.sleep(60)
    while True:
        _start_sync()
        time.sleep(settings.auto_sync_hours * 3600)


@app.post("/api/scan")
def scan(files: list[UploadFile] = File(...)):
    """Upload suspect images and compare them against the indexed catalog."""
    folder = settings.data_dir / "uploads" / f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    for f in files:
        name = Path(f.filename or "upload").name
        if Path(name).suffix.lower() in IMAGE_EXTS:
            with (folder / name).open("wb") as out:
                shutil.copyfileobj(f.file, out)
    if not any(folder.iterdir()):
        raise HTTPException(400, f"No image files uploaded (allowed: {', '.join(sorted(IMAGE_EXTS))})")
    return _start("scan", lambda: pipeline.scan(pipeline.load_catalog(required=True), pipeline.suspects_from_folder(folder)))


class HuntRequest(BaseModel):
    design_ids: list[str]
    with_evidence: bool = True


@app.post("/api/hunt")
def hunt(req: HuntRequest):
    """Google Lens (RPA) finds listings showing each design, then the judge and legal agents check them."""
    if not req.design_ids:
        raise HTTPException(400, "Choose at least one design.")

    def work():
        catalog = pipeline.load_catalog(required=True)
        if missing := set(req.design_ids) - {e.design_id for e in catalog}:
            raise SystemExit(f"Not indexed yet: {', '.join(sorted(missing))}")
        return pipeline.scan(catalog, pipeline.hunt(catalog, req.design_ids), with_evidence=req.with_evidence)

    return _start("hunt", work)


@app.get("/api/lens/{design_id}")
def lens_link(design_id: str):
    """Assisted Google Lens, step 1: where to open Lens for this design."""
    entry = _indexed(design_id)
    link = assisted.lens_link(entry)
    return {"design_id": design_id, "lens_url": link, "preloaded": link != assisted.LENS_SEARCH_PAGE,
            "image": _file_url(Path(entry.path))}


class LensLeads(BaseModel):
    design_id: str
    links: str  # whatever the user pasted; links are extracted
    with_evidence: bool = True


@app.post("/api/lens")
def lens_check(req: LensLeads):
    """Assisted Google Lens, step 2: check the listing links the user found for this design."""
    _indexed(req.design_id)
    leads = assisted.leads_from_text(req.links)
    if not leads:
        raise HTTPException(400, "No listing links found in the pasted text (Google's own pages are ignored).")

    def work():
        pipeline.console.print(f"{len(leads)} link(s) to check for {req.design_id}")
        suspects = assisted.targeted(pipeline.suspects_from_urls(leads), req.design_id)
        return pipeline.scan(pipeline.load_catalog(required=True), suspects, with_evidence=req.with_evidence)

    return _start("lens", work)


def _indexed(design_id: str):
    entry = next((e for e in pipeline.load_catalog() if e.design_id == design_id), None)
    if not entry:
        raise HTTPException(404, f"Design {design_id} is not indexed")
    return entry


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/traces")
def traces(limit: int = 50):
    """Most recent agent runs recorded by the harness (newest first)."""
    path = settings.traces_path
    lines = path.read_text(encoding="utf-8").splitlines()[-min(limit, 500):] if path.exists() else []
    return [json.loads(ln) for ln in reversed(lines) if ln.strip()]


@app.get("/api/jobs")
def job_list(limit: int = 20):
    """Recent jobs, newest first (without their logs) - lets the UI find jobs that are still running."""
    recent = sorted(jobs.values(), key=lambda j: j.created_at, reverse=True)[: min(limit, 100)]
    return [j.model_dump(exclude={"log"}) for j in recent]


@app.get("/api/jobs/{job_id}")
def job(job_id: str):
    if job_id not in jobs:
        raise HTTPException(404, "Job not found")
    return jobs[job_id]


def _report_dirs() -> list[Path]:
    root = settings.reports_dir
    return sorted((d for d in root.iterdir() if (d / "results.json").exists()), reverse=True) if root.exists() else []


def _results(d: Path) -> list[dict]:
    return json.loads((d / "results.json").read_text(encoding="utf-8"))


@app.get("/api/export/reports.xlsx")
def export_reports():
    """All saved reports as one Excel file: Design_no, Suspect_Name, Image_URL, Listing_Page."""
    from fastapi.responses import Response

    from .export import reports_workbook

    name = f"D-CODE-AI-reports-{datetime.now():%Y%m%d-%H%M}.xlsx"
    return Response(reports_workbook(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/reports")
def reports():
    return [{"id": d.name, "created": _report_time(d.name), **_counts(r["decision"] for r in results),
             "top_score": max((r["final_score"] for r in results), default=None)}
            for d in _report_dirs() for results in [_results(d)]]


@app.get("/api/reports/{report_id}")
def report(report_id: str):
    d = settings.reports_dir / Path(report_id).name
    if not (d / "results.json").exists():
        raise HTTPException(404, "Report not found")
    results = _results(d)
    cases = _case_folders(d)
    for r in results:
        r["design_image"], r["suspect_image"] = _file_url(Path(r["design_path"])), _file_url(Path(r["suspect"]["path"]))
        folder = cases.get(_case_key(r))
        r["evidence_files"] = [{"name": f.name, "url": _file_url(f)} for f in sorted(folder.iterdir()) if f.is_file()] \
            if folder else []
    return {"id": d.name, "created": _report_time(d.name), "results": results}


def _case_key(r: dict) -> tuple:
    s = r["suspect"]
    return r["design_id"], s["sha256"], s.get("source_url", ""), s.get("page_url", "")


def _case_folders(d: Path) -> dict[tuple, Path]:
    """Case folder of each legal-action match (matched through the case.json saved in it)."""
    out = {}
    for case_json in d.glob("case_*/case.json"):
        try:
            out[_case_key(json.loads(case_json.read_text(encoding="utf-8")))] = case_json.parent
        except (ValueError, KeyError):
            continue
    return out


@app.get("/api/file")
def file(path: str):
    """Serve a file from data/ or reports/ (nothing else): images, and evidence files as read-only text."""
    target = (PROJECT_ROOT / path).resolve()
    if not target.is_file() or not any(target.is_relative_to(root) for root in SERVABLE):
        raise HTTPException(404, "File not found")
    # A saved listing page is the copier's HTML: never let it run as a page of this app - show it as plain text.
    text = target.suffix.lower() in (".html", ".htm", ".md", ".json", ".txt", ".csv")
    return FileResponse(target, media_type="text/plain; charset=utf-8" if text else None,
                        headers={"Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff"})


def _file_url(path: Path) -> str:
    target = (PROJECT_ROOT / path).resolve()
    if not any(target.is_relative_to(root) for root in SERVABLE):
        return ""
    try:
        rel = target.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:  # DATA_DIR / REPORTS_DIR set to a folder elsewhere: use the full path (still checked by /api/file)
        rel = target.as_posix()
    return f"/api/file?path={quote(rel)}"


def _report_time(name: str) -> str:
    try:
        return datetime.strptime(name, "%Y%m%d-%H%M%S").isoformat(timespec="seconds")
    except ValueError:
        return name


def serve(host: str = "127.0.0.1", port: int = 8100) -> None:
    import logging

    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if settings.auto_sync_hours > 0:
        import threading

        threading.Thread(target=_auto_sync_loop, daemon=True, name="catalog-auto-sync").start()
    uvicorn.run(app, host=host, port=port, access_log=False)  # our middleware writes the access log
