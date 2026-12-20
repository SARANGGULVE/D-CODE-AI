# D-CODE AI — Architecture

How the system is put together, the rules that keep it maintainable, and what to improve next.
For setup and usage, see [README.md](README.md).

## 1. What the system does

It finds online listings that copy our apparel designs, scores the similarity, and prepares legal evidence for matches of 90% or more.

```
 our catalog API ──fetch──► design images + metadata ──index (Design Analyst)──► catalog_index.json
                                                                                     │
 suspects ◄── Google Lens RPA (hunt) │ assisted Lens links │ folder │ URL list ──────┤
     │                                                                               ▼
     └──► pre-screen ──► Similarity Judge ──► scoring policy ──► Legal Evidence Officer ──► report + case folders
                                                  (90 / 75)          (≥ 90 only)          + Playwright page capture
```

## 2. Layers and modules

Dependencies point **downward only**. A module may import from its own layer or the layers below it, never from above.

| Layer | Modules | Responsibility |
|---|---|---|
| **Interfaces** | `__init__.py` (CLI), `server.py` + `middleware.py` (HTTP API), `frontend/` (React) | Parse input, start work, present results. No business rules. |
| **Application** | `pipeline.py` (scan orchestration), `report.py`, `evaluate.py`, `assisted.py` (interactive Lens helpers) | Wire the domain steps into workflows. |
| **Domain** | `scoring.py` (the 90/75 policy), `sources.py` (where suspects come from), `catalog.py` (catalog repository), `textsim.py`, `schemas.py` | The rules and records. `scoring.py` is pure: no I/O and no AI. |
| **AI** | `agents.py` (Design Analyst, Similarity Judge, Legal Evidence Officer) inside `harness.py` (guardrails, output checks, tracing) | Every Gemini call goes through `agents._run`, which goes through `harness.traced_run`. |
| **Infrastructure** | `rpa_lens.py` (Playwright Google Lens), `capture.py` (Playwright evidence capture), `http_middleware.py` (polite downloads), `imaging.py` (download, hash, fingerprint), `catalog_api.py`, `config.py`, `logs.py` | Talking to the outside world: browsers, HTTP, files, settings and console. |

Rules:
- **Scoring is code, not a prompt.** The model scores six aspects. `scoring.py` turns them into the final % and the decision, so the legal threshold is applied the same way every time and can be tested without AI.
- **The domain never depends on interactive code.** `sources.py` owns `public_image_url` and `targeted`. `assisted.py`, which opens a browser and the clipboard, only re-exports them.
- **One console, routed per job.** Everything prints through `logs.console`. The API server wraps each job in `logs.log_to(...)`, so its output reaches that job's log without replacing module globals.
- **`pipeline` is a stable facade.** It re-exports the catalog, source and scoring functions, so `pipeline.<name>` keeps working for the CLI, the server and the eval.
- **Untrusted web text is cleaned before it reaches an agent.** Lens titles go through `harness.clean_web_text`. All agent inputs pass the prompt-injection guardrail.

## 3. The hunt, step by step

1. `sources.hunt` takes the design's public image URL (catalog metadata) and calls `rpa_lens.lens_search`.
2. `rpa_lens` opens a visible Edge window at a human pace. Consent and CAPTCHA pages pause for the person and are never bypassed. It reads the **result data embedded in the Lens page**: listing URL, title, Google thumbnail, and the full-size image on the shop's CDN. Result cards only link through an opaque `google.com/goto`. It drops own domains (`OWN_DOMAINS`), own brands (`OWN_BRANDS`), Google's pages and men's-wear visual matches. It saves a screenshot and `lens_<design>_<time>.json` as a record.
3. `sources.suspects_from_urls` downloads each image through `http_middleware`: robots.txt, per-domain pacing, retries and a disk cache. If the CDN refuses, it uses the Lens thumbnail (`image_from = google_lens_thumbnail`).
4. `pipeline.scan` judges each suspect **once, against the design it was found for**. A verdict for the same image is reused across listings.
5. `scoring.score` and `scoring.decide` produce the final % and decision. At 90% or more, the Legal Evidence Officer writes the evidence pack.
6. `report.write_report` writes `report.md`, `results.json` and one case folder per legal candidate. `capture.py` saves a full-page screenshot and the HTML of the listing, with SHA-256 hashes.

## 4. Key decisions

| Decision | Why | Consequence |
|---|---|---|
| Google Lens by RPA (no API) | No paid Cloud API wanted | Breaks Google's terms of service, so volume is kept low. The Lens page layout can change (see §6). |
| No stealth or anti-detection | Evidence must be collected defensibly | Some sites stay unreachable. The fallbacks are the Lens thumbnail and the assisted mode. |
| Lens listings judged against their own design only | That is the question being asked, and it costs 1 AI call instead of 1 + top-K | Cross-design matches for Lens finds are not explored. Folder and URL scans still shortlist across the whole catalog. |
| Catalog kept as a JSON file, cached in memory | Simple and diff-able, fine for hundreds of designs | Revisit beyond about 5,000 designs (see §6). |
| One background job at a time | Jobs share the Gemini quota and the single Lens browser | Long hunts queue. Job state is in memory. |

## 5. What changed in the architecture review (behaviour unchanged)

| Change | Problem it fixes |
|---|---|
| Split `pipeline.py` into `catalog.py`, `sources.py`, `scoring.py` and `textsim.py`, with `pipeline` as a facade | One module held catalog storage, indexing, suspect collection, the scoring policy and orchestration. |
| `logs.py`: context-routed console | The server swapped `pipeline.console`, but `evaluate` and `catalog_api` had their own or imported copies, and their output escaped the job log. Not safe with more than one worker. |
| `public_image_url` and `targeted` moved to `sources.py` | The core pipeline imported `assisted.py`, which pulls in `webbrowser` and the clipboard. A layer violation. |
| One Lens-URL builder (`rpa_lens.lens_url`) | It was built in two places. |
| `embed_text` moved from `agents.py` to `textsim.py` | It isn't an AI call. `agents.embed_text` is still re-exported. |
| `report.py` no longer imports `pipeline` | It only needed the console. This removes a dependency cycle risk. |
| Catalog index cached by file modified time and size | Every API call re-parsed the 7.1 MB index (about 250 ms). `/api/stats` is now about 50 ms. |

Verified with a golden run of every workflow offline: indexing, folder scan, hunt (embedded-data and legacy link layouts, own-brand and own-domain filters, the men's-wear filter, CDN refusal falling back to the thumbnail), reports, case folders and the eval. Results, reports, console output and metrics are **byte-identical** before and after the change.

## 6. Recommended next steps (not done; each would change behaviour or needs a decision)

1. **Lens parser canary.** If a Lens page shows result cards but the parser extracts 0 listings, stop and alert instead of producing an empty report. Google changed its link format once already.
2. **Regression suite in the repo.** Move the golden run (stub agents, fake Lens pages) into `tests/` and run it in CI. It is the safety net for every future change.
3. **Persistent job store.** Jobs live in memory and are lost on restart, and the list grows without limit. A SQLite table (id, kind, status, log path, report id) fixes both.
4. **Evidence integrity.** Write a manifest per case folder (SHA-256 of every file and the UTC capture time), then sign or timestamp it, or store it write-once, so the chain of custody holds up in court.
5. **API authentication.** The API trusts anyone who reaches it. That is fine while it is bound to 127.0.0.1, but add a token before exposing it on a network.
6. **Quota budgeting.** Count Gemini calls per job, show them in the trace, and stop a hunt cleanly when a daily budget is reached instead of failing on 429 errors.
7. **Catalog at scale.** Beyond about 5,000 designs, move the index to SQLite with a vector index, so it isn't held in memory whole.
8. **Configuration validation.** Check `.env` at startup (thresholds in range, known browser channel, valid domains) and fail with a clear message.
