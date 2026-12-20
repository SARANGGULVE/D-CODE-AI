"""Image I/O and deterministic visual fingerprints (no AI, fully reproducible)."""

from __future__ import annotations

import hashlib
import io
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
import imagehash
import numpy as np
from PIL import Image, ImageOps

from .http_middleware import polite_client

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
MAX_DOWNLOAD_BYTES = 15 * 1024 * 1024
_HASH_FUNCS = {"phash": imagehash.phash, "dhash": imagehash.dhash, "whash": imagehash.whash}


def list_images(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*") if p.suffix.lower() in IMAGE_EXTS)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def open_rgb(path: Path) -> Image.Image:
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# Sites that refuse automated downloads (403 / robots.txt) are skipped, not worked around: see http_middleware.
_OG_IMAGE = re.compile(r"""<meta[^>]+(?:property|name)=["'](?:og:image(?::secure_url)?|twitter:image)["'][^>]*>""", re.I)
_CONTENT = re.compile(r"""content=["']([^"']+)["']""", re.I)


def _fetch(client: httpx.Client, url: str) -> tuple[bytes, str]:
    with client.stream("GET", url) as resp:
        resp.raise_for_status()
        chunks, size = [], 0
        for chunk in resp.iter_bytes():
            size += len(chunk)
            if size > MAX_DOWNLOAD_BYTES:
                raise ValueError(f"Too large: {url}")
            chunks.append(chunk)
    return b"".join(chunks), resp.headers.get("content-type", "")


def download_image(url: str, dest_dir: Path) -> Path:
    """Download an image, verify it decodes, and save it under its SHA-256 (evidence-friendly).
    If the URL is a product page rather than an image, its og:image (the shop's main product photo) is used."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    with polite_client() as client:
        data, ctype = _fetch(client, url)
        if "html" in ctype:
            tag = _OG_IMAGE.search(data.decode("utf-8", "ignore"))
            src = tag and _CONTENT.search(tag.group(0))
            if not src:
                raise ValueError(f"Product page has no og:image: {url}")
            url = urljoin(url, src.group(1).replace("&amp;", "&"))
            data, ctype = _fetch(client, url)
    try:
        Image.open(io.BytesIO(data)).verify()
    except Exception as exc:
        raise ValueError(f"URL did not return a valid image: {url}") from exc
    suffix = Path(urlparse(url).path).suffix.lower()
    path = dest_dir / f"{hashlib.sha256(data).hexdigest()[:16]}{suffix if suffix in IMAGE_EXTS else '.jpg'}"
    path.write_bytes(data)
    return path


# ---------------- fingerprints ----------------
def fingerprint(path: Path) -> dict:
    img = open_rgb(path)
    fp = {name: str(fn(img)) for name, fn in _HASH_FUNCS.items()}
    fp["phash_mirror"] = str(imagehash.phash(ImageOps.mirror(img)))
    fp["colorhash"] = str(imagehash.colorhash(img, binbits=3))
    fp["hsv_hist"] = _hsv_histogram(img).tolist()
    return fp


def _hsv_histogram(img: Image.Image, bins: tuple[int, int, int] = (12, 4, 4)) -> np.ndarray:
    hsv = np.asarray(img.resize((128, 128)).convert("HSV")).reshape(-1, 3)
    hist, _ = np.histogramdd(hsv, bins=bins, range=((0, 256), (0, 256), (0, 256)))
    hist = hist.flatten()
    return hist / (hist.sum() or 1)


def _hash_sim(a: str, b: str, color: bool = False) -> float:
    decode = (lambda h: imagehash.hex_to_flathash(h, 3)) if color else imagehash.hex_to_hash
    ha, hb = decode(a), decode(b)
    return 1.0 - (ha - hb) / ha.hash.size


def fingerprint_similarity(a: dict, b: dict) -> float:
    """0..1 similarity from perceptual hashes + colour histogram. Robust to resize/compression/mirroring,
    weak against heavy crops or on-model photos - which is why the AI judge has the final say."""
    structural = max(
        np.mean([_hash_sim(a[k], b[k]) for k in _HASH_FUNCS]),
        _hash_sim(a["phash"], b["phash_mirror"]),
    )
    color_hist = float(np.minimum(np.asarray(a["hsv_hist"]), np.asarray(b["hsv_hist"])).sum())
    color_hash = _hash_sim(a["colorhash"], b["colorhash"], color=True)
    return float(0.6 * structural + 0.25 * color_hist + 0.15 * color_hash)


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b:
        return 0.0
    va, vb = np.asarray(a), np.asarray(b)
    denom = np.linalg.norm(va) * np.linalg.norm(vb)
    return float(va @ vb / denom) if denom else 0.0
