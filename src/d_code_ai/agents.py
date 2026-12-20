"""The three Agno agents (Google Gemini) and the calls the pipeline makes to them.

Design Analyst -> profiles a design image      Similarity Judge -> scores ours vs a suspect
Legal Evidence Officer -> evidence pack for legal-action matches
(Finding suspects is not an agent: Google Lens is run directly on our design photo, see rpa_lens.py.)
"""

from __future__ import annotations

import io
import json
from pathlib import Path

from agno.agent import Agent
from agno.media import Image
from agno.models.google import Gemini
from agno.run.base import RunStatus
from PIL import Image as PILImage
from PIL import ImageOps

from . import harness
from .config import settings
from .schemas import DesignProfile, EvidencePack, SimilarityVerdict
from .textsim import embed_text  # noqa: F401  (kept importable as agents.embed_text)


def _model(model_id: str) -> Gemini:
    return Gemini(id=model_id, api_key=settings.google_api_key, temperature=0)


def _agent(name: str, model_id: str, schema, instructions: list[str], **extra) -> Agent:
    """Gemini agent with structured output, retries with backoff, fallback models for 503/429 errors,
    and the harness middleware (input guardrails, output checks, tracing - see harness.py)."""
    return Agent(
        name=name,
        model=_model(model_id),
        fallback_models=[_model(m) for m in settings.fallback_models if m != model_id],
        retries=settings.retries,
        delay_between_retries=5,
        exponential_backoff=True,
        output_schema=schema,
        markdown=True,
        instructions=instructions,
        pre_hooks=harness.PRE_HOOKS,
        post_hooks=harness.POST_HOOKS,
        **extra,
    )


def design_analyst() -> Agent:
    # Terse on purpose: this runs once per catalog image, so prompt tokens add up.
    return _agent("Design Analyst", settings.vision_model, DesignProfile, [
        "You are an apparel design analyst. Describe only the garment's design (not model, background or photo). "
        "Be concrete: motifs, colours, placement, embroidery. "
        "distinctive_elements = what makes this design identifiable, not generic features.",
    ])


def similarity_judge() -> Agent:
    return _agent("Similarity Judge", settings.judge_model, SimilarityVerdict, [
        "You are a forensic apparel-design examiner preparing findings for a possible copyright case. "
        "Be strict, objective and evidence-based. IMAGE 1 is OUR original design, IMAGE 2 the SUSPECT product.",
        "Ignore differences caused only by photography: model vs flat-lay, angle, lighting, folds, resolution, "
        "watermarks, cropping, background.",
        "Score each aspect 0-100: 100 = identical, 90+ = same design with trivial changes, 50 = similar style but "
        "clearly different artwork, 0 = unrelated.",
        "Shared GENERIC features (plain colours, basic stripes, common silhouettes, public-domain motifs) must NOT "
        "raise scores; set generic_elements_only=true when that is all that overlaps.",
        "If neither design has text, score typography 100; if only one has text, score it low.",
    ])


def legal_evidence_agent() -> Agent:
    return _agent("Legal Evidence Officer", settings.text_model, EvidencePack, [
        f"You prepare evidence packs for {settings.company_name}'s legal team about suspected copying of its "
        f"apparel designs. Jurisdiction: {settings.jurisdiction}.",
        "Use ONLY the facts provided; never invent facts, dates, registrations or infringer names. "
        "Use [PLACEHOLDERS] for anything missing.",
        "Recommended actions: preserve evidence (screenshots, archived pages, test purchase), confirm ownership proof "
        "(design files, creation dates, registrations), platform takedown, cease-and-desist via counsel.",
        "Always state this is an automated assessment, not legal advice, to be reviewed by a qualified IP lawyer.",
    ])


def _img(path: str | Path) -> Image:
    """Oriented, downscaled JPEG to keep requests small."""
    img = ImageOps.exif_transpose(PILImage.open(path)).convert("RGB")
    img.thumbnail((settings.image_max_side, settings.image_max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return Image(content=buf.getvalue(), format="jpeg", mime_type="image/jpeg")


def _run(agent: Agent, prompt: str, schema, images: list[Image] | None = None):
    resp = harness.traced_run(agent, prompt, images)
    if resp.status == RunStatus.error or resp.content is None:
        raise RuntimeError(f"{agent.name} failed: {str(resp.content)[:300]}")
    c = resp.content
    return c if isinstance(c, schema) else schema.model_validate_json(c) if isinstance(c, str) else schema.model_validate(c)


def analyse_design(path: Path, known_facts: dict | None = None) -> DesignProfile:
    hints = f" Catalog hints: {'; '.join(map(str, known_facts.values()))}" if known_facts else ""
    return _run(design_analyst(), "Profile this apparel design." + hints, DesignProfile, [_img(path)])


def judge_similarity(ours: Path, our_profile: DesignProfile, suspect: Path) -> SimilarityVerdict:
    prompt = f"Reference profile of OUR design (image 1):\n{our_profile.model_dump_json(indent=2)}\nCompare with the SUSPECT (image 2)."
    return _run(similarity_judge(), prompt, SimilarityVerdict, [_img(ours), _img(suspect)])


def build_evidence(case_facts: dict, ours: Path, suspect: Path) -> EvidencePack:
    prompt = "Prepare the evidence pack for this case. Facts:\n" + json.dumps(case_facts, indent=2)
    return _run(legal_evidence_agent(), prompt, EvidencePack, [_img(ours), _img(suspect)])
