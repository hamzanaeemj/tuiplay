"""Image -> terminal art. Returns rows of rich Segments (no printing here)."""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageOps
from rich.segment import Segment

from .colors import Theme, mix, sty

LANCZOS = Image.Resampling.LANCZOS
ART_MODES = ["ascii", "blocks", "mono"]
ASCII_RAMP = " .,:;-~=+*xX#%@"
MONO_RAMP = " .'`^\",:;Il!i><~+_-?][}{1)(|/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"


def render_art(img: Image.Image, w: int, h: int, mode: str, theme: Theme) -> list:
    """h rows, each a list of w Segments. A cell is ~1:2 (w:h), so pass w ~= 2*h for a square."""
    sq = ImageOps.fit(img.convert("RGB"), (320, 320), LANCZOS)

    if mode == "blocks":  # half blocks: 2 pixels per cell, truest picture
        arr = np.asarray(sq.resize((w, h * 2), LANCZOS), dtype=np.uint8).tolist()
        return [[Segment("▀", sty(tuple(arr[2 * y][x]), tuple(arr[2 * y + 1][x]))) for x in range(w)]
                for y in range(h)]

    arr = np.asarray(sq.resize((w, h), LANCZOS), dtype=np.float32)
    lum = (arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)) / 255
    lo, hi = np.percentile(lum, (2, 98))
    stretched = np.clip((lum - lo) / max(hi - lo, 1e-3), 0, 1)
    rank = lum.ravel().argsort().argsort().reshape(lum.shape) / max(1, lum.size - 1)  # histogram equalise
    lum = (0.55 * stretched + 0.45 * rank) ** 0.95
    ramp = MONO_RAMP if mode == "mono" else ASCII_RAMP
    idx = (lum * (len(ramp) - 1)).astype(int)

    rows = []
    if mode == "ascii":  # coloured characters over a darkened copy of the pixel
        fg = np.clip(arr * 1.2 + 35, 0, 255).astype(int).tolist()
        bgc = (arr * 0.28).astype(int).tolist()
        for y in range(h):
            rows.append([Segment(ramp[idx[y, x]], sty(tuple(fg[y][x]), tuple(bgc[y][x]))) for x in range(w)])
    else:  # mono: classic single-hue ASCII in the theme colour
        dark = mix(theme.bg, theme.accent2, 0.5)
        for y in range(h):
            rows.append([Segment(ramp[idx[y, x]], sty(mix(dark, theme.accent, float(lum[y, x])), theme.bg))
                         for x in range(w)])
    return rows
