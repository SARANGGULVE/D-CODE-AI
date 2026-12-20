"""Structured data passed between agents and the pipeline."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


# ---------- Design Analyst agent output ----------
class DesignProfile(BaseModel):
    """Visual description of one apparel design, as extracted by the Design Analyst agent."""

    # Short descriptions on purpose: they are sent with every Design Analyst call (once per catalog image).
    garment_type: str = Field(description="e.g. kurta set, anarkali, saree")
    primary_motifs: list[str]
    pattern_type: str = Field(description="e.g. embroidery, print, solid")
    color_palette: list[str] = Field(description="most prominent first")
    layout_and_placement: str
    typography: str = Field(description="'none' if no text")
    distinctive_elements: list[str] = Field(description="details unique to THIS design")
    summary: str = Field(description="2-3 sentences")


# ---------- Similarity Judge agent output ----------
class AspectScores(BaseModel):
    motif_and_artwork: float = Field(ge=0, le=100, description="Same artwork / motifs / illustration")
    composition_and_placement: float = Field(ge=0, le=100, description="Same layout, scale, placement")
    color_palette: float = Field(ge=0, le=100, description="Same colours and colour arrangement")
    pattern_and_texture: float = Field(ge=0, le=100, description="Same repeat pattern / print technique")
    typography: float = Field(ge=0, le=100, description="Same text/lettering; 100 if neither has text")
    distinctive_details: float = Field(ge=0, le=100, description="Our distinctive elements reproduced")


class SimilarityVerdict(BaseModel):
    aspect_scores: AspectScores
    copied_elements: list[str] = Field(description="Specific elements that appear copied")
    differences: list[str] = Field(description="Meaningful differences between the two designs")
    is_same_design_reproduced: bool = Field(
        description="True only if the suspect reproduces our design (exact or with trivial changes)"
    )
    generic_elements_only: bool = Field(
        description="True if the overlap is only generic/common features (plain colour, basic stripes, etc.)"
    )
    reasoning: str = Field(description="Concise, evidence-based explanation of the judgement")


# ---------- Legal Evidence agent output ----------
class EvidencePack(BaseModel):
    case_title: str
    executive_summary: str
    similarity_findings: list[str]
    copied_elements_table: list[str] = Field(description="'Our element -> their reproduction' lines")
    evidence_to_preserve: list[str]
    recommended_actions: list[str]
    platform_takedown_draft: str = Field(description="Draft IP-infringement / takedown notice text")
    cease_and_desist_outline: str
    caveats: list[str]


# ---------- Pipeline records ----------
class Decision(str, Enum):
    LEGAL_ACTION = "legal_action_candidate"
    MANUAL_REVIEW = "manual_review"
    NO_MATCH = "no_match"


class CatalogEntry(BaseModel):
    design_id: str
    path: str
    sha256: str
    fingerprint: dict
    profile: DesignProfile
    embedding: list[float] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)  # from the catalog API: launchDate, fabric, colour, ...


class SuspectImage(BaseModel):
    suspect_id: str
    path: str
    sha256: str
    source_url: str = ""
    page_url: str = ""
    title: str = ""
    target_design: str = ""  # assisted Lens: the design this suspect was found for (always judged against it)
    found_by: str = ""  # google_lens_rpa:exact / google_lens_rpa:visual / google_lens:assisted
    image_from: str = ""  # listing = downloaded from the website; google_lens_thumbnail = site refused, Lens thumbnail used
    retrieved_at: str = ""


class MatchResult(BaseModel):
    suspect: SuspectImage
    design_id: str
    design_path: str
    fingerprint_similarity: float
    description_similarity: float
    ai_score: float
    final_score: float
    decision: Decision
    verdict: SimilarityVerdict
    evidence: EvidencePack | None = None
