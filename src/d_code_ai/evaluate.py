"""Measure how accurate the Similarity Judge + scoring rules are, on pairs whose correct answer is known.

  uv run d-code-ai eval --pairs 10            # synthetic benchmark built from the indexed catalog
  uv run d-code-ai eval --labels cases.csv    # your own labelled real cases (design_id,suspect_path,label)

Synthetic pairs:
  copy       - one of our images disguised like a copier's photo (crop, rotate, recolour, mirror, JPEG, padding)
  different  - two designs from different style families (e.g. 001-xx vs 002-xx)
  colourway  - same style family, another colour (reported separately: whether that is a copy is a legal call)

A pair counts as "flagged" when its final score reaches the legal-action threshold.
"""

from __future__ import annotations

import csv
import json
import random
from datetime import datetime
from pathlib import Path

from PIL import ImageEnhance, ImageOps

from . import agents
from .catalog import load_catalog
from .config import settings
from .imaging import fingerprint, fingerprint_similarity, open_rgb
from .logs import console
from .schemas import CatalogEntry
from .scoring import decide, score


def disguise(src: Path, dest: Path, rng: random.Random) -> Path:
    """Simulate a copier's product photo of our design."""
    img = open_rgb(src)
    w, h = img.size
    c = rng.uniform(0.80, 0.95)  # crop
    x, y = rng.uniform(0, w * (1 - c)), rng.uniform(0, h * (1 - c))
    img = img.crop((int(x), int(y), int(x + w * c), int(y + h * c)))
    img = img.rotate(rng.uniform(-8, 8), expand=True, fillcolor=(245, 245, 245))
    for enhancer in (ImageEnhance.Brightness, ImageEnhance.Contrast, ImageEnhance.Color):
        img = enhancer(img).enhance(rng.uniform(0.8, 1.2))
    if rng.random() < 0.5:
        img = ImageOps.mirror(img)
    img = ImageOps.expand(img, border=int(min(img.size) * rng.uniform(0, 0.08)), fill=(250, 250, 250))
    img.thumbnail((int(img.width * rng.uniform(0.5, 0.9)),) * 2)
    img.save(dest, "JPEG", quality=rng.randint(45, 75))
    return dest


def synthetic_pairs(catalog: list[CatalogEntry], n: int, out: Path, seed: int) -> list[dict]:
    rng = random.Random(seed)
    unique = list({e.sha256: e for e in catalog}.values())  # styles sharing one image count once
    family = lambda e: e.design_id.split("-")[0]  # noqa: E731
    pairs = []
    for e in rng.sample(unique, min(n, len(unique))):
        pairs.append({"kind": "copy", "label": True, "design": e,
                      "suspect": disguise(Path(e.path), out / f"copy_{e.design_id}.jpg", rng)})
        other = rng.choice([o for o in unique if family(o) != family(e)])
        pairs.append({"kind": "different", "label": False, "design": e, "suspect": Path(other.path),
                      "suspect_id": other.design_id})
        if siblings := [o for o in unique if family(o) == family(e) and o.sha256 != e.sha256]:
            sib = rng.choice(siblings)
            pairs.append({"kind": "colourway", "label": None, "design": e, "suspect": Path(sib.path),
                          "suspect_id": sib.design_id})
    return pairs


def labelled_pairs(catalog: list[CatalogEntry], csv_path: Path) -> list[dict]:
    """CSV columns: design_id,suspect_path,label  (label: copy / not_copy)."""
    by_id = {e.design_id: e for e in catalog}
    pairs = []
    for row in csv.DictReader(csv_path.open(encoding="utf-8")):
        if row["design_id"] not in by_id:
            console.print(f"[yellow]skip[/] {row['design_id']}: not indexed")
            continue
        label = row["label"].strip().lower() in ("copy", "yes", "1", "true")
        pairs.append({"kind": "labelled", "label": label, "design": by_id[row["design_id"]],
                      "suspect": Path(row["suspect_path"])})
    return pairs


def run(pairs: list[dict]) -> list[dict]:
    rows = []
    for i, p in enumerate(pairs, 1):
        e: CatalogEntry = p["design"]
        try:
            verdict = agents.judge_similarity(Path(e.path), e.profile, p["suspect"])
        except Exception as exc:
            console.print(f"[red]{i}/{len(pairs)} failed[/] {e.design_id} vs {p['suspect'].name}: {exc}")
            continue
        fp = fingerprint_similarity(e.fingerprint, fingerprint(p["suspect"]))
        ai, final = score(verdict, fp)
        rows.append({"kind": p["kind"], "label": p["label"], "design_id": e.design_id,
                     "suspect": p.get("suspect_id") or str(p["suspect"]), "ai_score": ai, "final_score": final,
                     "fingerprint": round(fp * 100, 1), "decision": decide(final).value,
                     "flagged": final >= settings.legal_threshold, "reproduced": verdict.is_same_design_reproduced})
        console.print(f"{i}/{len(pairs)} {p['kind']:9} {e.design_id} vs {rows[-1]['suspect'][-30:]:30} -> {final}%")
    return rows


def metrics(rows: list[dict]) -> dict:
    scored = [r for r in rows if r["label"] is not None]
    tp = sum(r["flagged"] and r["label"] for r in scored)
    fp = sum(r["flagged"] and not r["label"] for r in scored)
    fn = sum(not r["flagged"] and r["label"] for r in scored)
    tn = sum(not r["flagged"] and not r["label"] for r in scored)
    div = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
    by_kind = {}
    for r in rows:
        k = by_kind.setdefault(r["kind"], {"pairs": 0, "flagged": 0, "scores": []})
        k["pairs"] += 1
        k["flagged"] += r["flagged"]
        k["scores"].append(r["final_score"])
    for k in by_kind.values():
        s = sorted(k.pop("scores"))
        k.update(min=s[0], median=s[len(s) // 2], max=s[-1])
    return {
        "threshold": settings.legal_threshold, "judge_model": settings.judge_model, "pairs_scored": len(scored),
        "accuracy": div(tp + tn, len(scored)),
        "precision": div(tp, tp + fp),  # of flagged pairs, how many really were copies
        "recall": div(tp, tp + fn),  # of real copies, how many were flagged
        "false_positive_rate": div(fp, fp + tn),  # originals wrongly flagged - the costly mistake
        "confusion": {"true_positive": tp, "false_positive": fp, "false_negative": fn, "true_negative": tn},
        "by_kind": by_kind,
    }


def evaluate(n: int = 10, labels: Path | None = None, seed: int = 7) -> Path:
    catalog = load_catalog(required=True)
    out = settings.reports_dir / f"eval-{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True)
    pairs = labelled_pairs(catalog, labels) if labels else synthetic_pairs(catalog, n, out, seed)
    console.print(f"Evaluating {len(pairs)} pairs with judge model {settings.judge_model} ...")
    rows = run(pairs)
    m = metrics(rows)
    (out / "eval.json").write_text(json.dumps({"metrics": m, "pairs": rows}, indent=2), encoding="utf-8")

    c = m["confusion"]
    console.print(f"\n[bold]Accuracy at the {m['threshold']}% legal-action line[/] ({m['pairs_scored']} pairs)")
    console.print(f"  accuracy {m['accuracy']}% | precision {m['precision']}% | recall {m['recall']}% | "
                  f"false-positive rate [bold]{m['false_positive_rate']}%[/]")
    console.print(f"  copies flagged {c['true_positive']}, missed {c['false_negative']} | "
                  f"originals wrongly flagged {c['false_positive']}, correctly cleared {c['true_negative']}")
    for kind, k in m["by_kind"].items():
        console.print(f"  {kind:9} {k['pairs']} pairs, {k['flagged']} flagged, scores {k['min']}-{k['max']} (median {k['median']})")
    console.print(f"Details: {out / 'eval.json'}")
    return out
