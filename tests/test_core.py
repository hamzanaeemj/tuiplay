import wave
from pathlib import Path

import numpy as np
from PIL import Image
from rich.cells import cell_len

from tuiplay.art import ART_MODES, render_art
from tuiplay.audio import Player
from tuiplay.colors import DEFAULT_THEME, extract_theme, hsv2rgb, mix
from tuiplay.cover import generated_cover
from tuiplay.library import collect
from tuiplay.metadata import Track, read_track
from tuiplay.spectrum import Spectrum
from tuiplay.terminal import parse_keys
from tuiplay.ui import Renderer, ViewState, fmt_time


def make_wav(path: Path, seconds=3, sr=44100):
    t = np.arange(sr * seconds) / sr
    sig = (np.sin(2 * np.pi * 440 * t) * 12000).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(sig.tobytes())


def test_theme_follows_image_hue():
    red = Image.new("RGB", (64, 64), (200, 20, 20))
    h = extract_theme(red).accent
    assert h[0] > h[1] and h[0] > h[2]
    assert mix((0, 0, 0), (100, 100, 100), 0.5) == (50, 50, 50)
    assert hsv2rgb(0, 1, 1) == (255, 0, 0)


def test_key_parser():
    assert parse_keys("\x1b[A") == ["up"]
    assert parse_keys("\x1b[1;5C") == ["right"]
    assert parse_keys("\x1bODq") == ["left", "q"]
    assert parse_keys("\x1b") == ["esc"]


def test_spectrum_peaks_at_tone_band():
    t = np.arange(Spectrum.N) / 44100
    tone = (np.sin(2 * np.pi * 1000 * t) * 12000).astype(np.int16)[:, None].repeat(2, 1)
    s = Spectrum()
    for _ in range(10):
        s.step(tone, 44100, 32, 1 / 30)
    edges = np.geomspace(35, 16000, 33)
    band = int(s.levels.argmax())
    assert edges[band] <= 1000 <= edges[band + 1] * 1.1
    rows = s.rows(8, 1, 1)
    assert len(rows) == 8 and all(len(r) == 63 for r in rows)
    for _ in range(60):            # silence -> bars fall
        s.step(None, 44100, 32, 1 / 30)
    assert s.levels.max() < 0.05


def test_player_engine(tmp_path):
    wav = tmp_path / "a.wav"; make_wav(wav)
    p = Player(0.8, open_device=False)
    p.load(wav)
    g = p._stream(); next(g)
    assert g.send(1024).shape == (1024, 2) and p.pos == 1024
    p.paused = True
    assert not g.send(512).any() and p.pos == 1024
    p.paused = False
    p.seek(1); assert abs(p.position - (1024 / 44100 + 1)) < 1e-6
    p.pos = len(p.data) - 100
    assert g.send(1024).shape == (1024, 2)
    g.send(1024); assert p.ended
    p.restart(); assert p.pos == 0 and not p.ended


def test_art_modes_dimensions():
    img = generated_cover("x")
    for mode in ART_MODES:
        rows = render_art(img, 40, 20, mode, DEFAULT_THEME)
        assert len(rows) == 20 and all(len(r) == 40 for r in rows)


def test_read_track_fallbacks(tmp_path):
    wav = tmp_path / "No Tags.wav"; make_wav(wav)
    trk = read_track(wav)
    assert trk.title == "No Tags" and trk.artist == "Unknown Artist"
    assert not trk.has_art and trk.cover is not None
    assert any(k == "Format" for k, _ in trk.meta)


def test_collect(tmp_path):
    (tmp_path / "d").mkdir()
    for n in ("track10.mp3", "track2.mp3", "x.txt"):
        (tmp_path / "d" / n).write_bytes(b"")
    names = [p.name for p in collect([str(tmp_path / "d")])]
    assert names == ["track2.mp3", "track10.mp3"]


def test_renderer_frames_have_exact_size():
    trk = Track(Path("x.mp3"), "A very long title " * 6, "Artist", "Album",
                [("Year", "2024"), ("Genre", "Pop")] * 3, 100.0,
                generated_cover("t"), False, DEFAULT_THEME)
    r = Renderer(); spec = Spectrum()
    for W, H in [(120, 38), (80, 24), (64, 16), (46, 13)]:
        lay = r.layout(W, H, trk)
        spec.step(None, 44100, lay.nbands, 1 / 30)
        st = ViewState(trk, DEFAULT_THEME, DEFAULT_THEME, 0, 3, "ascii", True, 12.0, 100.0,
                       False, 0.8, "hi", spec)
        lines = r.frame(st, lay)
        assert len(lines) == H
        assert all(sum(cell_len(s.text) for s in ln) == W for ln in lines), (W, H)
    assert r.layout(30, 8, trk) is None
    assert fmt_time(3725) == "1:02:05"
