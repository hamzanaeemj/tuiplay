"""Colour helpers shared by the UI layers."""
from __future__ import annotations

import colorsys
from functools import lru_cache

import numpy as np
from rich.color import Color
from rich.style import Style

RGB = tuple


def mix(a: RGB, b: RGB, t: float) -> RGB:
    t = max(0.0, min(1.0, t))
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def hsv2rgb(h: float, s: float, v: float) -> RGB:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0, min(1, s)), max(0, min(1, v)))
    return (int(r * 255), int(g * 255), int(b * 255))


@lru_cache(maxsize=16384)
def sty(fg: RGB | None, bg: RGB | None = None, bold: bool = False, italic: bool = False) -> Style:
    """Cached rich Style from plain RGB tuples."""
    return Style(
        color=Color.from_rgb(*fg) if fg else None,
        bgcolor=Color.from_rgb(*bg) if bg else None,
        bold=True if bold else None,
        italic=True if italic else None,
    )


def ramp_lut(stops, n: int = 256) -> np.ndarray:
    """Piecewise-linear colour ramp through `stops` -> (n, 3) uint8 lookup table."""
    arr = np.asarray(stops, dtype=float)
    xs = np.linspace(0, 1, len(arr))
    t = np.linspace(0, 1, n)
    return np.stack([np.interp(t, xs, arr[:, c]) for c in range(3)], axis=1).astype(np.uint8)
