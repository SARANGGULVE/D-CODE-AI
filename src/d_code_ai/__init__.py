"""Apparel design copy-detection multi-agent system (Agno + Google Gemini).

  d-code-ai fetch | index | scan --folder DIR --urls FILE | hunt --design ID... | lens --design ID... | sync | eval | serve
"""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    from .config import settings  # loads .env before the os.getenv below

    parser = argparse.ArgumentParser(prog="d-code-ai", description="Find copies of our apparel designs.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("fetch", help="Download our catalog images + metadata from the designs API")
    p.add_argument("--api", default=settings.catalog_api_url)
    p.add_argument("--out", type=Path, default=settings.designs_dir)
    p.add_argument("--limit", type=int, help="Only the first N designs")
    p.add_argument("--workers", type=int, default=8)

    p = sub.add_parser("index", help="Profile & fingerprint our company's designs")
    p.add_argument("folder", type=Path, nargs="?", default=settings.designs_dir)
    p.add_argument("--limit", type=int, help="Analyse at most N new images (the rest of the index is kept)")
    p.add_argument("--workers", type=int, default=4, help="Parallel Gemini calls")

    p = sub.add_parser("scan", help="Compare suspect images against our catalog")
    p.add_argument("--folder", type=Path, help="Folder of suspect product images")
    p.add_argument("--urls", type=Path, help="Text file: one image URL per line (optional page URL after)")
    p.add_argument("--no-evidence", action="store_true", help="Skip legal evidence packs")

    p = sub.add_parser("hunt", help="Google Lens (RPA) finds copies of each design, then judge + evidence + report")
    p.add_argument("--design", nargs="*", help="Only these design IDs")
    p.add_argument("--no-evidence", action="store_true", help="Skip legal evidence packs")

    p = sub.add_parser("lens", help="Assisted Google Lens: you search in your browser, the tool checks what you found")
    p.add_argument("--design", nargs="+", required=True, help="Design IDs to search for")
    p.add_argument("--links", type=Path, help="Text file with the links you found (one design only) instead of pasting")
    p.add_argument("--no-evidence", action="store_true", help="Skip legal evidence packs")

    sub.add_parser("sync", help="Download new designs from the live catalog API and index them")

    p = sub.add_parser("eval", help="Measure the judge's accuracy on pairs with a known answer")
    p.add_argument("--pairs", type=int, default=10, help="Catalog designs to test (each gives 2-3 pairs)")
    p.add_argument("--labels", type=Path, help="CSV of your labelled real cases: design_id,suspect_path,label")
    p.add_argument("--seed", type=int, default=7, help="Same seed = same test set, so runs are comparable")

    p = sub.add_parser("serve", help="Start the API server used by the React frontend")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8100)

    args = parser.parse_args()

    if args.cmd == "serve":
        from .server import serve
        return serve(args.host, args.port)
    if args.cmd == "sync":
        from .sync import sync_catalog
        sync_catalog()
        return
    if args.cmd == "fetch":
        from .catalog_api import fetch_catalog
        return fetch_catalog(args.api, args.out, workers=args.workers, limit=args.limit)

    from . import pipeline
    from .report import write_report

    settings.require_key()
    if args.cmd == "eval":
        from .evaluate import evaluate
        evaluate(args.pairs, args.labels, args.seed)
        return
    if args.cmd == "index":
        pipeline.build_catalog(args.folder, workers=args.workers, limit=args.limit)
        return

    catalog = pipeline.load_catalog(required=True)
    if args.cmd == "hunt":
        suspects = pipeline.hunt(catalog, args.design)
    elif args.cmd == "lens":
        if args.links and len(args.design) > 1:
            parser.error("--links works with one --design at a time")
        suspects = _assisted_lens(pipeline, catalog, args.design, args.links)
        if not suspects:
            parser.error("no listing links to check")
    else:
        suspects = pipeline.suspects_from_folder(args.folder) if args.folder else []
        suspects += pipeline.suspects_from_urls(pipeline.read_url_file(args.urls)) if args.urls else []
        if not suspects:
            parser.error("scan needs --folder and/or --urls with at least one image")

    results = pipeline.scan(catalog, suspects, with_evidence=not args.no_evidence)
    run_dir = write_report(results)
    count = lambda d: sum(r.decision.value == d for r in results)  # noqa: E731
    saved = f"Report: {run_dir / 'report.md'}" if run_dir else \
        f"No match at or above {settings.review_threshold:g}% - no report saved."
    pipeline.console.print(
        f"\n[bold]Done.[/] {len(results)} checked | [red]{count('legal_action_candidate')} legal-action candidates[/] | "
        f"[yellow]{count('manual_review')} for manual review[/]\n{saved}"
    )


def _assisted_lens(pipeline, catalog, design_ids: list[str], links_file: Path | None) -> list:
    """Open Google Lens per design, collect the links the user pastes, download them as targeted suspects."""
    from .assisted import leads_from_text, open_lens, targeted

    by_id = {e.design_id: e for e in catalog}
    suspects = []
    for design_id in design_ids:
        if design_id not in by_id:
            pipeline.console.print(f"[yellow]skip {design_id}: not indexed[/]")
            continue
        if links_file:
            text = links_file.read_text(encoding="utf-8")
        else:
            pipeline.console.print(f"\n[bold cyan]{design_id}[/]: {open_lens(by_id[design_id])}")
            pipeline.console.print("Copy the links of listings that look like copies and paste them here "
                                   "(any text is fine). Press Enter on an empty line when done:")
            lines = []
            while (line := input()).strip():
                lines.append(line)
            text = "\n".join(lines)
        leads = leads_from_text(text)
        pipeline.console.print(f"  {len(leads)} link(s) to check for {design_id}")
        suspects += targeted(pipeline.suspects_from_urls(leads), design_id)
    return suspects
