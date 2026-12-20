"""Writes the report of a run - only for matches at or above the manual-review threshold (REVIEW_THRESHOLD):
results.json, a Markdown report.md, and one case folder (with evidence) per legal-action match.
Runs without such a match save nothing."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from .capture import capture_pages
from .config import settings
from .logs import console
from .schemas import Decision, MatchResult


def write_report(results: list[MatchResult]) -> Path | None:
    """Saves legal-action and manual-review matches; returns the report folder, or None when there were none."""
    results = [r for r in results if r.decision in (Decision.LEGAL_ACTION, Decision.MANUAL_REVIEW)]
    if not results:
        return None
    run_dir = settings.reports_dir / datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "results.json").write_text(json.dumps([r.model_dump(mode="json") for r in results], indent=2), "utf-8")

    lines = [
        "# Design Infringement Scan Report", "",
        f"- Generated: {datetime.now().isoformat(timespec='seconds')}",
        f"- Legal action: {settings.legal_threshold}% or more  |  Manual review: {settings.review_threshold}% to below "
        f"{settings.legal_threshold}%  |  lower matches are not saved",
        "", "> Automated assessment. Not legal advice - every case must be reviewed by a qualified IP lawyer.", "",
        "| Suspect | Our design | Final % | AI % | Fingerprint % | Decision | Listing |",
        "|---|---|---|---|---|---|---|",
    ]
    lines += [f"| {r.suspect.suspect_id} | {r.design_id} | **{r.final_score}** | {r.ai_score} | {r.fingerprint_similarity} "
              f"| {r.decision.value} | {_link(r.suspect.page_url or r.suspect.source_url) or r.suspect.path} |" for r in results]

    cases = [(n, r, run_dir / f"case_{n:03d}_{r.design_id}")
             for n, r in enumerate((r for r in results if r.decision == Decision.LEGAL_ACTION), 1)]
    # Playwright: screenshot + HTML of each suspect listing page, saved in its case folder as evidence
    captures = {c["url"]: c for c in capture_pages([(r.suspect.page_url, d) for _, r, d in cases], log=_log)}
    for n, r, case_dir in cases:
        case_dir.mkdir(exist_ok=True)
        shutil.copy2(r.design_path, case_dir / f"OURS_{Path(r.design_path).name}")
        shutil.copy2(r.suspect.path, case_dir / f"SUSPECT_{Path(r.suspect.path).name}")
        (case_dir / "case.json").write_text(r.model_dump_json(indent=2), encoding="utf-8")
        case = _case_markdown(n, r, captures.get(r.suspect.page_url))
        (case_dir / "case.md").write_text("\n".join(case), encoding="utf-8")
        lines += case

    (run_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
    return run_dir


def _bullets(items: list[str]) -> list[str]:
    return [f"- {x}" for x in items] or ["- (none)"]


def _link(url: str | None) -> str:
    """A web address as a Markdown link (clickable in every Markdown viewer); "" when there is none."""
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        return url
    return f"[{url}]({url.replace(' ', '%20').replace(')', '%29')})"


def _log(msg: str) -> None:
    console.print(msg)  # routed to the job log when run from the web UI


def _case_markdown(n: int, r: MatchResult, capture: dict | None = None) -> list[str]:
    s, v, e = r.suspect, r.verdict, r.evidence
    out = [
        "", f"## Case {n}: {r.design_id} vs {s.suspect_id} — {r.final_score}%", "",
        f"- Suspect image URL: {_link(s.source_url) or '(local file)'}",
        f"- Listing page: {_link(s.page_url) or '[UNKNOWN]'}",
        f"- Found by: {s.found_by or 'manual upload / URL list'}",
        *(["- Suspect image: **Google Lens thumbnail** (the website refused the download) - "
           "save the full-size listing image or a test purchase before acting"]
          if s.image_from == "google_lens_thumbnail" else []),
        f"- Suspect image SHA-256: `{s.sha256}`",
        f"- Retrieved (UTC): {s.retrieved_at}",
        "", "### Aspect scores", *[f"- {k}: {x}" for k, x in v.aspect_scores.model_dump().items()],
        "", "### Copied elements", *_bullets(v.copied_elements),
        "", "### Differences", *_bullets(v.differences),
        "", f"**Examiner reasoning:** {v.reasoning}",
    ]
    if capture:
        out += ["", "### Listing page capture (Playwright)"]
        out += [f"- Failed: {capture['error']}"] if "error" in capture else [
            f"- `{capture['screenshot']}` (SHA-256 `{capture['screenshot_sha256']}`)",
            f"- `{capture['html']}` (SHA-256 `{capture['html_sha256']}`)",
            f"- Captured {capture['captured_at_utc']} UTC with {capture['browser']}, HTTP {capture['http_status']}, "
            f"final URL {_link(capture['final_url'])}"]
    if e:
        out += [
            "", f"### Evidence pack: {e.case_title}", "", e.executive_summary,
            "", "**Evidence to preserve**", *_bullets(e.evidence_to_preserve),
            "", "**Recommended actions**", *_bullets(e.recommended_actions),
            "", "**Draft platform takedown notice**", "", "```", e.platform_takedown_draft, "```",
            "", "**Cease-and-desist outline**", "", e.cease_and_desist_outline,
            "", "**Caveats**", *_bullets(e.caveats),
        ]
    return out
