"""Scoring policy: how the Similarity Judge's verdict becomes a final % and a decision. Pure functions, no I/O.

Done in code (not by the model) so the legal threshold is applied the same way every time:
  ai_score    = weighted mean of the Similarity Judge's aspect scores
  final_score = ai_score, capped at 60 if the overlap is generic only, capped below the legal threshold unless
                the judge confirms the design is reproduced, raised to the pixel score for near-duplicates (>= 92%).
"""

from __future__ import annotations

from .config import settings
from .schemas import Decision, SimilarityVerdict

ASPECT_WEIGHTS = {"motif_and_artwork": 0.35, "composition_and_placement": 0.15, "color_palette": 0.10,
                  "pattern_and_texture": 0.15, "typography": 0.05, "distinctive_details": 0.20}
NEAR_DUPLICATE_FP = 0.92


def score(verdict: SimilarityVerdict, fp_sim: float) -> tuple[float, float]:
    aspects = verdict.aspect_scores.model_dump()
    ai_score = final = sum(aspects[k] * w for k, w in ASPECT_WEIGHTS.items())
    if verdict.generic_elements_only:
        final = min(final, 60.0)
    if not verdict.is_same_design_reproduced:
        final = min(final, settings.legal_threshold - 1)
    if fp_sim >= NEAR_DUPLICATE_FP:
        final = max(final, fp_sim * 100)
    return round(ai_score, 1), round(final, 1)


def decide(final_score: float) -> Decision:
    if final_score >= settings.legal_threshold:
        return Decision.LEGAL_ACTION
    return Decision.MANUAL_REVIEW if final_score >= settings.review_threshold else Decision.NO_MATCH
