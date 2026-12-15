"""FFT spectrum analyser. Pure numpy: audio frames in, bar levels / text rows out."""
from __future__ import annotations

import numpy as np

from .config import FPS

BLOCKS = np.array(list(" ▁▂▃▄▅▆▇█"))


class Spectrum:
    N = 4096  # FFT window (frames)

    def __init__(self):
        self.win = np.hanning(self.N).astype(np.float32)
        self.levels = np.zeros(0)
        self.peaks = np.zeros(0)
        self.ceil = -28.0  # adaptive loudness ceiling (dB)

    def _resize(self, n: int):
        if len(self.levels) == n:
            return
        old = self.levels
        if len(old) > 1:
            xs = np.linspace(0, 1, len(old))
            self.levels = np.interp(np.linspace(0, 1, n), xs, old)
            self.peaks = np.interp(np.linspace(0, 1, n), xs, self.peaks)
        else:
            self.levels, self.peaks = np.zeros(n), np.zeros(n)

    def step(self, frames: np.ndarray | None, sr: int, n: int, dt: float):
        """frames: (N, 2) int16 window being heard now, or None (silence -> bars fall)."""
        self._resize(n)
        k = dt * FPS
        if frames is None:
            target = np.zeros(n)
        else:
            x = frames.mean(axis=1) / 32768.0 * self.win
            spec = np.abs(np.fft.rfft(x)) * (2.0 / self.win.sum())
            freqs = np.fft.rfftfreq(self.N, 1.0 / sr)
            edges = np.geomspace(35, min(16000, sr / 2 * 0.95), n + 1)
            idx = np.searchsorted(freqs, edges)
            bands = np.array([spec[idx[i]: max(idx[i + 1], idx[i] + 1)].max() for i in range(n)])
            db = 20 * np.log10(bands + 1e-9)
            centers = np.sqrt(edges[:-1] * edges[1:])
            db += 3.0 * np.log2(centers / 1000.0)       # +3 dB/oct tilt so highs show up
            m = float(db.max())
            if m > self.ceil:
                self.ceil += (m - self.ceil) * min(1.0, 0.15 * k)
            else:
                self.ceil -= 0.02 * k
            self.ceil = max(-60.0, min(-8.0, self.ceil))
            target = np.clip((db - (self.ceil - 48)) / 48, 0, 1)
        up = 1 - (1 - 0.65) ** k
        down = 1 - (1 - 0.16) ** k
        self.levels = np.where(target > self.levels,
                               self.levels + (target - self.levels) * up,
                               self.levels + (target - self.levels) * down)
        self.peaks = np.maximum(self.levels, self.peaks - 0.012 * k)

    def rows(self, h: int, bw: int, gap: int) -> list:
        """h strings (top row first) drawn with eighth-blocks plus peak caps."""
        n = len(self.levels)
        eighths = np.clip(self.levels * h * 8, 0, h * 8)
        cap_row = h - 1 - np.minimum(h - 1, (self.peaks * h).astype(int))
        out = []
        for r in range(h):
            lvl = np.clip(eighths - (h - 1 - r) * 8, 0, 8).astype(int)
            chars = BLOCKS[lvl]
            chars = np.where((lvl == 0) & (cap_row == r) & (self.peaks > 0.03), "▔", chars)
            out.append((" " * gap).join(str(chars[i]) * bw for i in range(n)))
        return out
