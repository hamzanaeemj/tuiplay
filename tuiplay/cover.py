"""Cover-art sources other than embedded tags."""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from PIL import Image

from .colors import hsv2rgb

_FOLDER_NAMES = {"cover", "folder", "front", "album", "artwork"}
_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def folder_cover(audio_path: Path) -> Image.Image | None:
    """cover.jpg / folder.png / ... next to the audio file."""
    try:
        for p in audio_path.parent.iterdir():
            if p.stem.lower() in _FOLDER_NAMES and p.suffix.lower() in _IMAGE_EXTS:
                return Image.open(p).convert("RGB")
    except Exception:
        pass
    return None


def generated_cover(seed: str, n: int = 256) -> Image.Image:
    """Deterministic abstract 'vinyl' artwork for files with no cover."""
    rnd = random.Random(seed)
    h = rnd.random()
    y, x = np.mgrid[0:n, 0:n] / (n - 1)
    r = np.hypot(x - 0.5, y - 0.5)
    ang = np.arctan2(y - 0.5, x - 0.5)
    t = 0.5 + 0.5 * np.sin(r * rnd.uniform(14, 26) + np.sin(ang * rnd.randint(2, 6)) * 1.3)
    c1 = np.array(hsv2rgb(h, 0.75, 0.95), dtype=float)
    c2 = np.array(hsv2rgb(h + rnd.uniform(0.08, 0.2), 0.85, 0.32), dtype=float)
    img = c2 * (1 - t[..., None]) + c1 * t[..., None]
    img *= (1 - 1.3 * r[..., None] ** 2)
    img[r < 0.05] = (12, 12, 12)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))
