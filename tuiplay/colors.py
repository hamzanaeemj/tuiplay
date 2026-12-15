"""Colour helpers, the Theme dataclass and palette extraction from an image."""
from __future__ import annotations

import colorsys
import dataclasses
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image
from rich.color import Color
from rich.style import Style

RGB = tuple


def mix(a: RGB, b: RGB, t: float) -> RGB:
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def hsv2rgb(h: float, s: float, v: float) -> RGB:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0, min(1, s)), max(0, min(1, v)))
    return (int(r * 255), int(g * 255), int(b * 255))


def rgb2hsv(c: RGB):
    return colorsys.rgb_to_hsv(c[0] / 255, c[1] / 255, c[2] / 255)


@lru_cache(maxsize=8192)
def sty(fg: RGB | None, bg: RGB | None = None, bold: bool = False, italic: bool = False) -> Style:
    """Cached rich Style from plain RGB tuples."""
    return Style(
        color=Color.from_rgb(*fg) if fg else None,
        bgcolor=Color.from_rgb(*bg) if bg else None,
        bold=True if bold else None,
        italic=True if italic else None,
    )


@dataclass(frozen=True)
class Theme:
    accent: RGB   # bright highlight (title / artist / progress / EQ top)
    accent2: RGB  # secondary (EQ bottom, gradients)
    bg: RGB       # very dark tint of the cover's dominant colour
    fg: RGB       # primary text
    dim: RGB      # labels / secondary text
    border: RGB

    @staticmethod
    def build(accent: RGB, accent2: RGB, bg: RGB) -> "Theme":
        fg = mix((246, 246, 246), accent, 0.12)
        return Theme(accent, accent2, bg, fg, mix(fg, bg, 0.55), mix(accent, bg, 0.55))

    def lerp(self, other: "Theme", t: float) -> "Theme":
        return Theme(**{f.name: mix(getattr(self, f.name), getattr(other, f.name), t)
                        for f in dataclasses.fields(self)})


DEFAULT_THEME = Theme.build((30, 215, 96), (16, 120, 110), (12, 20, 16))  # spotify green


def extract_theme(img: Image.Image) -> Theme:
    """Pick accent / secondary / background colours from a cover image."""
    small = img.convert("RGB").resize((80, 80), Image.Resampling.BILINEAR)
    q = small.quantize(colors=12, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    total = 80 * 80
    cands = []
    for count, idx in q.getcolors():
        rgb = tuple(pal[idx * 3: idx * 3 + 3])
        h, s, v = rgb2hsv(rgb)
        cands.append(dict(rgb=rgb, frac=count / total, h=h, s=s, v=v))

    def score(c):
        if c["v"] < 0.2:
            return 0.0
        return (c["frac"] ** 0.4) * (0.15 + c["s"]) * (0.25 + c["v"])

    ranked = sorted(cands, key=score, reverse=True)
    a = ranked[0] if score(ranked[0]) > 0 else max(cands, key=lambda c: c["v"])
    ah, as_, av = a["h"], a["s"], a["v"]
    if as_ > 0.2:
        as_ = max(0.45, min(0.95, as_))
    accent = hsv2rgb(ah, as_, max(av, 0.82))

    def hue_dist(x, y):
        d = abs(x - y)
        return min(d, 1 - d)

    sec, best = None, 0.0
    for c in ranked[1:]:
        d = hue_dist(c["h"], ah)
        if c["s"] > 0.2 and c["v"] > 0.2 and d > 0.06:
            sc = score(c) * (0.5 + d)
            if sc > best:
                best, sec = sc, c
    if sec:
        accent2 = hsv2rgb(sec["h"], max(sec["s"], 0.45), max(0.5, min(sec["v"], 0.85)))
    else:  # analogous fallback
        accent2 = hsv2rgb(ah + 0.08, as_, max(0.45, av * 0.7))

    dom = max(cands, key=lambda c: c["frac"])
    bg = hsv2rgb(dom["h"], min(dom["s"], 0.65) * 0.8, 0.06 + 0.07 * dom["v"])
    return Theme.build(accent, accent2, bg)
