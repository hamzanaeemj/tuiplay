"""Decoding + playback engine (miniaudio). Knows nothing about the UI."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import numpy as np

try:
    import miniaudio
except ImportError:  # pragma: no cover
    sys.exit("Missing dependency: pip install miniaudio")

from .config import SAMPLE_RATE


class Player:
    SR = SAMPLE_RATE

    def __init__(self, volume: float = 0.8, open_device: bool = True):
        self.lock = threading.Lock()
        self.data: np.ndarray | None = None   # (frames, 2) int16
        self.pos = 0                          # frames
        self.paused = False
        self.muted = False
        self.ended = False                    # set by the audio thread at EOF
        self.volume = volume
        self.device = None
        self.dsp = None                       # optional stage with .active/.process()/.reset()
        # one-slot background decode cache for the *next* track
        self._pre_lock = threading.Lock()
        self._pre: tuple | None = None        # (path, samples)
        self._pre_path: Path | None = None    # path currently being decoded
        self._pre_thread: threading.Thread | None = None
        if open_device:
            try:
                self.device = miniaudio.PlaybackDevice(
                    output_format=miniaudio.SampleFormat.SIGNED16, nchannels=2,
                    sample_rate=self.SR, buffersize_msec=70)
            except Exception as e:
                sys.exit(f"Could not open an audio output device: {e}")
            gen = self._stream()
            next(gen)  # miniaudio wants a primed generator
            self.device.start(gen)

    # ---- audio thread ---------------------------------------------------- #
    def _stream(self):
        required = yield b""
        while True:
            n = required
            with self.lock:
                d = self.data
                if d is None or self.paused or self.pos >= len(d):
                    if d is not None and not self.paused and self.pos >= len(d):
                        self.ended = True
                    out = np.zeros((n, 2), dtype=np.int16)
                else:
                    end = min(self.pos + n, len(d))
                    chunk = d[self.pos:end]
                    if self.dsp is not None and self.dsp.active:
                        chunk = self.dsp.process(chunk)
                    gain = 0.0 if self.muted else self.volume ** 2
                    if gain < 0.999:
                        chunk = (chunk * gain).astype(np.int16)
                    if len(chunk) < n:
                        chunk = np.vstack([chunk, np.zeros((n - len(chunk), 2), dtype=np.int16)])
                    out = chunk
                    self.pos = end
            required = yield out

    # ---- loading --------------------------------------------------------- #
    @classmethod
    def _decode(cls, path: Path) -> np.ndarray:
        dec = miniaudio.decode_file(str(path), output_format=miniaudio.SampleFormat.SIGNED16,
                                    nchannels=2, sample_rate=cls.SR)
        return np.frombuffer(dec.samples, dtype=np.int16).reshape(-1, 2)

    def preload(self, path: Path):
        """Decode `path` on a background thread so the next load() of it is instant."""
        with self._pre_lock:
            if self._pre_path == path or (self._pre is not None and self._pre[0] == path):
                return
            self._pre, self._pre_path = None, path

        def work():
            try:
                arr = self._decode(path)
            except Exception:
                arr = None
            with self._pre_lock:
                if self._pre_path == path:        # not superseded meanwhile
                    self._pre = (path, arr) if arr is not None else None
                    self._pre_path = None

        t = threading.Thread(target=work, daemon=True)
        self._pre_thread = t
        t.start()

    def is_preloaded(self, path: Path) -> bool:
        with self._pre_lock:
            return self._pre is not None and self._pre[0] == path

    def load(self, path: Path):
        with self._pre_lock:
            pending = self._pre_thread if self._pre_path == path else None
        if pending:
            pending.join()                         # already decoding it: wait, don't decode twice
        arr = None
        with self._pre_lock:
            if self._pre is not None and self._pre[0] == path:
                arr, self._pre = self._pre[1], None
        if arr is None:
            arr = self._decode(path)
        with self.lock:
            self.data, self.pos, self.ended = arr, 0, False
            if self.dsp is not None:
                self.dsp.reset()

    # ---- transport ------------------------------------------------------- #
    @property
    def duration(self) -> float:
        return 0.0 if self.data is None else len(self.data) / self.SR

    @property
    def position(self) -> float:
        return self.pos / self.SR

    def seek(self, delta: float):
        with self.lock:
            if self.data is not None:
                self.pos = int(max(0, min(len(self.data) - 1, self.pos + delta * self.SR)))
                self.ended = False
                if self.dsp is not None:
                    self.dsp.reset()

    def restart(self):
        self.seek(-self.position)

    def recent(self, n: int, latency: float = 0.07) -> np.ndarray:
        """The last n frames (int16, shape (n, 2)) that are being heard right now. Zero-padded at
        the start of the track; all zeros if nothing is loaded."""
        d = self.data
        if d is None:
            return np.zeros((n, 2), dtype=np.int16)
        end = max(0, min(len(d), self.pos - int(latency * self.SR)))
        start = end - n
        if start < 0:
            return np.vstack([np.zeros((-start, 2), dtype=np.int16), d[:end]])
        return d[start:end]
