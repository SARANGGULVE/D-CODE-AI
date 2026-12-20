"""Orchestration: suspects -> pre-screen -> Similarity Judge -> scoring policy -> Legal Evidence Officer.

The building blocks live in their own modules; this module wires them together (scan) and re-exports them, so
`pipeline.<name>` keeps working for the CLI, the API server and the evaluation:
  catalog.py  - catalog repository (load / save / build the index)
  sources.py  - where suspects come from (folder, URLs, Google Lens hunt)
  scoring.py  - verdict -> final % -> decision (the legal threshold policy)
  logs.py     - the console (routable per job)
"""

from __future__ import annotations

from pathlib import Path

from . import agents
from .catalog import CATALOG_FACT_KEYS, _save_catalog, build_catalog, load_catalog  # noqa: F401  (re-exported)
from .config import settings
from .imaging import cosine, fingerprint, fingerprint_similarity
from .logs import console
from .schemas import CatalogEntry, Decision, MatchResult, SuspectImage
from .scoring import ASPECT_WEIGHTS, NEAR_DUPLICATE_FP, decide, score  # noqa: F401  (re-exported)
from .sources import hunt, read_url_file, suspects_from_folder, suspects_from_urls  # noqa: F401  (re-exported)
from .textsim import embed_text, profile_text

_profile_text = profile_text  # old private name, kept for compatibility


def _shortlist(catalog: list[CatalogEntry], suspect: SuspectImage, s_fp: dict) -> list[tuple[CatalogEntry, float, float]]:
    """Cheap pre-screen so only the most likely catalog designs go to the AI judge."""
    if target := next((e for e in catalog if e.design_id == suspect.target_design), None):
        # Found by a Google Lens search for this design: judge it against that design only (1 AI call, not 1 + top-K)
        return [(target, fingerprint_similarity(target.fingerprint, s_fp), 0.0)]
    fp_scores = [fingerprint_similarity(e.fingerprint, s_fp) for e in catalog]
    desc_scores = [0.0] * len(catalog)
    if len(catalog) > settings.judge_top_k:  # profile the suspect once and compare descriptions
        s_emb = embed_text(profile_text(agents.analyse_design(Path(suspect.path))))
        desc_scores = [cosine(e.embedding, s_emb) for e in catalog]
    ranked = sorted(zip(catalog, fp_scores, desc_scores), key=lambda t: 0.4 * t[1] + 0.6 * t[2], reverse=True)
    unique = {}  # several styles can share one identical image: judge each distinct image once
    for item in ranked:
        unique.setdefault(item[0].sha256, item)
    return list(unique.values())[: settings.judge_top_k]


def scan(catalog: list[CatalogEntry], suspects: list[SuspectImage], with_evidence: bool = True) -> list[MatchResult]:
    own_hashes = {e.sha256 for e in catalog}
    results, verdicts = [], {}  # (image sha, design) -> verdict: the same image on several listings is judged once
    for suspect in suspects:
        if suspect.sha256 in own_hashes and not suspect.source_url:
            # a local copy of our own file; on a third-party website the same file is the strongest copy evidence
            console.print(f"[dim]skip {suspect.suspect_id}: identical file is in our own catalog[/]")
            continue
        console.print(f"[cyan]checking[/] {suspect.suspect_id} {suspect.title[:60]}")
        try:
            matches = []
            for entry, fp_sim, desc_sim in _shortlist(catalog, suspect, fingerprint(Path(suspect.path))):
                key = (suspect.sha256, entry.design_id)
                if key not in verdicts:
                    verdicts[key] = agents.judge_similarity(Path(entry.path), entry.profile, Path(suspect.path))
                verdict = verdicts[key]
                ai_score, final = score(verdict, fp_sim)
                matches.append(MatchResult(
                    suspect=suspect, design_id=entry.design_id, design_path=entry.path, verdict=verdict,
                    fingerprint_similarity=round(fp_sim * 100, 1), description_similarity=round(desc_sim * 100, 1),
                    ai_score=ai_score, final_score=final, decision=decide(final)))
        except Exception as exc:
            console.print(f"[red]error[/] on {suspect.suspect_id}: {exc}")
            continue
        if not matches:
            continue
        best = max(matches, key=lambda m: m.final_score)
        colour = {"legal_action_candidate": "red", "manual_review": "yellow"}.get(best.decision.value, "green")
        console.print(f"  -> {best.design_id}: [bold {colour}]{best.final_score}% {best.decision.value}[/]")

        if with_evidence and best.decision == Decision.LEGAL_ACTION:
            meta = next((e.metadata for e in catalog if e.design_id == best.design_id), {})
            try:
                best.evidence = agents.build_evidence(_case_facts(best, meta), Path(best.design_path), Path(suspect.path))
            except Exception as exc:  # keep the match: the report still shows scores and copied elements
                console.print(f"[red]evidence pack failed[/] for {suspect.suspect_id}: {exc}")
        results.append(best)
    return sorted(results, key=lambda r: r.final_score, reverse=True)


def _case_facts(m: MatchResult, meta: dict) -> dict:
    v = m.verdict
    return {
        "company": settings.company_name, "jurisdiction": settings.jurisdiction,
        "our_design_id": m.design_id, "our_design_file": m.design_path, "our_design_catalog_record": meta,
        "our_design_launch_date": meta.get("launchDate", "[UNKNOWN - attach design creation records]"),
        "suspect_image_url": m.suspect.source_url or "(local file - source unknown)",
        "suspect_listing_page": m.suspect.page_url or "[UNKNOWN]",
        "suspect_listing_title": m.suspect.title or "[UNKNOWN]",
        "suspect_image_sha256": m.suspect.sha256, "retrieved_at_utc": m.suspect.retrieved_at,
        "suspect_image_source": ("Google Lens thumbnail of the listing (the website refused the download; "
                                 "full-size image still to be preserved)")
        if m.suspect.image_from == "google_lens_thumbnail" else "downloaded from the listing",
        "final_similarity_percent": m.final_score, "ai_visual_similarity_percent": m.ai_score,
        "pixel_fingerprint_similarity_percent": m.fingerprint_similarity,
        "aspect_scores": v.aspect_scores.model_dump(), "copied_elements": v.copied_elements,
        "differences": v.differences, "examiner_reasoning": v.reasoning,
    }
