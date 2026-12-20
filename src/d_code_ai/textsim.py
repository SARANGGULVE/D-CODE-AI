"""Text similarity for the shortlist: design descriptions compared with a local hashed bag of words (+ word pairs).

Free and deterministic, good enough for the shortlist - the Similarity Judge makes the real decision.
(Not an AI call, so it lives here rather than in agents.py.)
"""

from __future__ import annotations

import hashlib
import re

import numpy as np

from .schemas import DesignProfile

EMBED_DIM = 2048
_STOPWORDS = set("the a an and or of with in on at to is are for its it this that none".split())


def embed_text(text: str) -> list[float]:
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOPWORDS and len(w) > 1]
    vec = np.zeros(EMBED_DIM)
    for tok in words + [f"{a}_{b}" for a, b in zip(words, words[1:])]:
        h = int.from_bytes(hashlib.md5(tok.encode()).digest()[:8], "little")
        vec[h % EMBED_DIM] += 1.0 if h >> 63 == 0 else -1.0
    norm = np.linalg.norm(vec)
    return (vec / norm).round(5).tolist() if norm else vec.tolist()


def profile_text(p: DesignProfile) -> str:
    return " | ".join([p.summary, p.garment_type, p.pattern_type, p.layout_and_placement, p.typography,
                       *p.primary_motifs, *p.color_palette, *p.distinctive_elements])
