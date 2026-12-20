# D-CODE AI — Apparel Design Copy Detection

Multi-agent system (built with [Agno](https://docs.agno.com) on Google Gemini) that finds products copying our
apparel designs, scores how similar they are, and prepares an evidence pack for the legal team when similarity is **90–100%**.

## Agents

| Agent | What it does |
|---|---|
| **Design Analyst** | Looks at a design image (Gemini vision) and extracts a structured profile: motifs, colours, layout, typography, distinctive elements. |
| **Google Lens (RPA)** | Not an agent: Playwright drives a visible Edge window through a Google Lens search on OUR design photo and collects the listings it shows (exact matches first, then visually similar ones; women's wear only). Each listing becomes a suspect for that design. |
| **Similarity Judge** | Compares OUR design and a SUSPECT image side by side and scores 6 aspects (0–100). It ignores photo differences (on-model vs flat-lay, lighting, angle). |
| **Legal Evidence Officer** | For legal-action candidates: writes an evidence summary, a list of evidence to preserve, a draft takedown notice and a cease-and-desist outline. |

A Python pipeline ([pipeline.py](src/d_code_ai/pipeline.py)) runs the agents. It calculates the score in code so the threshold is applied the same way every time:

```
suspect image ─► fingerprint pre-screen (pHash/dHash/wHash + colour) ─┐
              └► Design Analyst profile ► description similarity (local) ┴► top-K catalog designs
                                                                          │
                                       Similarity Judge (per aspect) ◄────┘
                                                   │
             final score = weighted aspects, capped if overlap is generic only
                                                   │
        ≥ 90  legal_action_candidate ─► Legal Evidence Officer ─► case folder
        75–90 manual_review
        < 75  no_match
```

## Setup

```bash
uv sync                      # or: pip install -r requirements.txt && pip install -e .
cp .env.example .env         # then put your GOOGLE_API_KEY in .env
```

## Usage

```bash
# 1. Index our company's designs (cached by SHA-256; re-run when you add designs)
uv run d-code-ai index data/company_designs

# 2a. Check images you already collected (screenshots, test purchases)
uv run d-code-ai scan --folder data/suspects

# 2b. Check image URLs (one per line; optionally followed by the product page URL)
uv run d-code-ai scan --urls suspects.txt

# 2c. Hunt: Google Lens on each design's photo -> Similarity Judge -> Legal Evidence Officer -> report
uv run d-code-ai hunt                 # all designs
uv run d-code-ai hunt --design tiger_tee_2024
```

A report is saved only for matches at **90% or more** (the legal-action threshold). Matches below 90% are shown in the run's output but not saved, and a run without any 90%+ match saves no report. Each saved report goes to `reports/<timestamp>/`:

- `report.md` — table of every suspect with its scores, plus a full section for each case
- `results.json` — all data in machine-readable form
- `case_NNN_<design>/` — one folder per legal-action candidate: both images, `case.json`, `case.md` (evidence pack + draft notices)

Downloaded suspect images are saved under their SHA-256, together with the source URL and the UTC time they were retrieved, so the evidence can be traced.

For every legal-action candidate, **Playwright** opens the suspect's listing page in Microsoft Edge and saves a full-page screenshot, the rendered HTML and `capture.json` (URL, final URL, HTTP status, UTC time, SHA-256 of each file) in the case folder.

### Assisted Google Lens (free, no API key)

You run the Google Lens search yourself and the tool does the rest, so no automated queries go to Google:

```bash
uv run d-code-ai lens --design 009-04 012-02    # opens Lens per design, then asks you to paste the links
uv run d-code-ai lens --design 009-04 --links found.txt
```

In the web UI, open **Google Lens (assisted)** and follow these steps:

1. Pick a design and click **Open in Google Lens**. Lens opens already showing that design's results, because catalog images have public URLs. For designs without a public URL, the image is copied to your clipboard so you can press Ctrl+V on the Lens page.
2. Paste the links of listings that look like copies. Any text works: links are picked out, Google redirect links are unwrapped, and Google's own pages are ignored.
3. Click **Check**. Each listing is downloaded and always judged against *that* design. Legal-action candidates get an evidence pack and a Playwright capture of the listing page.

### RPA Google Lens (inside `hunt`)

`hunt` opens `lens.google.com/uploadbyurl?url=<design photo>` in a **visible** Edge window, using its own browser profile in `data/rpa_profile`. It reads the "Exact matches" tab and then the visual matches, and saves a screenshot of the results in `data/rpa/`.

- It runs at a human pace: one search at a time, at least `RPA_MIN_INTERVAL` seconds apart (default 20), and results are reused for 6 hours.
- If Google shows a consent page, CAPTCHA or "unusual traffic" page, the hunt **pauses** so you can complete the check in the window (`RPA_WAIT_FOR_USER` seconds). It is never bypassed. If the check isn't completed, that design is skipped and the hunt continues with the next one; use the assisted mode above for it.
- Every listing found is judged once, against the design it was found for. Your own shop domains (`OWN_DOMAINS`), listings whose title or URL carries one of your brand names (`OWN_BRANDS`, so your own Myntra or Amazon listings are not flagged) and Google's own pages are never returned.
- Next to each results screenshot, `data/rpa/lens_<design>_<time>.json` lists every link that was kept, which is useful when a hunt finds less than expected.
- Google Lens result cards link through an opaque `google.com/goto` address, so listings are read from the result data embedded in the Lens page: listing URL, title, Google's thumbnail, and the full-size product image on the shop's image CDN (for example assets.myntassets.com or m.media-amazon.com). The full-size image is downloaded from the CDN, not the shop page.
- If the CDN refuses the download (403, or robots.txt, as with Meesho), Google's Lens thumbnail of the result is judged instead. The report marks it "Lens thumbnail", and the evidence pack says the full-size image still has to be preserved.
- Automated Google searches are against Google's terms of service. Keep volumes low, and for important cases confirm the finding with the assisted mode or a manual search before relying on it as evidence.

## Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the layers, module responsibilities, the hunt data flow, key design decisions and recommended next steps.

## Middleware

| Layer | File | What it does |
|---|---|---|
| **Agent harness** (Agno hooks, wraps every agent) | [harness.py](src/d_code_ai/harness.py) | *Input guardrails:* prompt-injection check and prompt-size limit. *Untrusted web text:* Google Lens result titles are cleaned of instruction-like phrases before they reach an agent. *Output checks:* contradictory Judge verdicts are flagged. *Tracing:* one line per agent run in `data/traces/agent_runs.jsonl` (model, status, seconds, tokens, warnings), also at `GET /api/traces`. |
| **Outbound HTTP** | [http_middleware.py](src/d_code_ai/http_middleware.py) | Every download: robots.txt is respected (disallowed sites are skipped), at most one request per `HTTP_MIN_INTERVAL` seconds per domain, retries with backoff on network errors, 429 and 5xx (follows `Retry-After`), and a disk cache (`HTTP_CACHE_HOURS`). |
| **API server** (FastAPI) | [middleware.py](src/d_code_ai/middleware.py) | Trusted-host check, CORS limited to the React app, `X-Request-ID` and `X-Response-Time` headers, access log, security headers, JSON 500 errors that include the request id, per-IP rate limits (`RATE_LIMIT_PER_MIN`, `JOB_RATE_LIMIT_PER_MIN` for starting scans/hunts), an upload size limit (`MAX_UPLOAD_MB`) and gzip. |

## Measuring accuracy

```bash
uv run d-code-ai eval --pairs 10                 # synthetic benchmark from the indexed catalog (~25 judge calls)
uv run d-code-ai eval --labels cases.csv         # your own labelled real cases
```

Reports accuracy, precision, recall and the **false-positive rate** (original designs wrongly flagged at the 90% line, which is the costly mistake) and saves every pair's scores to `reports/eval-<timestamp>/eval.json`.

- **Synthetic pairs:** each test design is used for a disguised copy (crop, rotate, recolour, mirror, JPEG; should be flagged) and a design from another style family (should not be flagged). Same-style other colourways are reported separately. These copies are re-edits of our own photo, so they are **easier than real copies**; treat the result as an upper bound.
- **Labelled real cases** are the trustworthy measure. `cases.csv`:
  ```csv
  design_id,suspect_path,label
  009-04,data/suspects/libas_purple.jpg,copy
  002-01,data/suspects/random_kurta.jpg,not_copy
  ```
- Use the same `--seed` to compare models or settings on an identical test set.

## Web interface (React)

A browser UI for the same features: dashboard, catalog browser, upload-and-scan, web hunt and side-by-side match reports with the evidence pack.

Run two terminals from the project folder:

```bash
# Terminal 1 - API server (FastAPI) on http://127.0.0.1:8100  (API docs at /docs)
uv run d-code-ai serve

# Terminal 2 - React app on http://localhost:5173
cd frontend
npm install        # first time only
npm run dev
```

Open http://localhost:5173. The React dev server forwards `/api` calls to the API server.
Scans and hunts run as background jobs, one at a time; the page shows their live log and links to the report when done.
Indexing the catalog stays a terminal command (`uv run d-code-ai index`).

## Tuning (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `LEGAL_THRESHOLD` | 90 | Final % at or above which a match becomes a legal-action candidate |
| `REVIEW_THRESHOLD` | 75 | Final % at or above which a match is sent for manual review |
| `JUDGE_TOP_K` | 3 | Number of catalog designs the AI judge compares against each suspect |
| `GEMINI_JUDGE_MODEL` | gemini-3.5-flash | Use a stronger model here for higher-stakes judging |
| `COMPANY_NAME`, `LEGAL_JURISDICTION` | | Used to phrase the evidence pack |
| `RPA_LENS`, `RPA_MIN_INTERVAL`, `RPA_WAIT_FOR_USER` | true, 20, 180 | RPA Google Lens for `hunt`: on/off, seconds between searches, seconds to wait for you to clear a Google check |
| `CAPTURE_PAGES`, `CAPTURE_BROWSER_CHANNEL` | true, msedge | Playwright capture of listing pages for legal-action candidates (`chrome` or `chromium` also work; `chromium` needs `uv run playwright install chromium`) |

## Important

- The score is a **screening tool, not proof**. Every case needs a qualified IP lawyer to review it before any notice is sent.
- Copyright in a design depends on originality. Overlap that is only generic features (plain colours, basic stripes, common silhouettes) is capped at 60%.
- Respect each website's terms of service when collecting suspect images. For strong evidence, use marketplace screenshots, archived pages and test purchases.
#   D - C O D E - A I  
 