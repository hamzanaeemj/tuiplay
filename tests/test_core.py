import random
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image
from rich.cells import cell_len

from tuiplay import settings
from tuiplay.art import ART_MODES, render_art
from tuiplay.audio import Player
from tuiplay.colors import DEFAULT_THEME, extract_theme, hsv2rgb, mix
from tuiplay.cover import generated_cover
from tuiplay.library import LibraryIndex, collect
from tuiplay.metadata import Track, read_summary, read_track
from tuiplay.playlist import Playlist
from tuiplay.queueview import QueueCursor
from tuiplay.spectrum import Spectrum
from tuiplay.terminal import parse_keys
from tuiplay.ui import QueueRow, QueueState, Renderer, ViewState, fmt_time


def make_wav(path: Path, seconds=3, sr=44100, freq=440):
    t = np.arange(sr * seconds) / sr
    sig = (np.sin(2 * np.pi * freq * t) * 12000).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(sig.tobytes())


# ------------------------------------------------------------------ colours / input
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
    assert parse_keys("\x1b[1;2B\x1b[1;2A") == ["shift-down", "shift-up"]
    assert parse_keys("\x1b[6~\x1b[5~\x1b[H\x1b[F\x1b[3~") == ["pgdn", "pgup", "home", "end", "delete"]
    assert parse_keys("\t\x7f") == ["tab", "backspace"]


# ------------------------------------------------------------------ playlist
def names(pl):
    return [e.path.name for e in pl.order]


def make_pl(n=6, **kw):
    return Playlist([f"{i}.mp3" for i in range(n)], rng=random.Random(1), **kw)


def test_playlist_linear_and_repeat_modes():
    pl = make_pl(3)
    assert [pl.next().path.name, pl.next().path.name, pl.next()] == ["1.mp3", "2.mp3", None]
    pl.repeat = "all"
    assert pl.next().path.name == "0.mp3"
    pl.repeat = "one"
    assert pl.next().path.name == "0.mp3"                   # natural end: same track
    assert pl.next(manual=True).path.name == "1.mp3"        # user pressed next: moves on
    assert [pl.cycle_repeat() for _ in range(3)] == ["off", "all", "one"]
    assert pl.prev().path.name == "0.mp3" and pl.prev() is None


def test_shuffle_keeps_current_first_and_every_track_once():
    pl = make_pl(8)
    pl.next(); pl.next()
    cur = pl.current
    pl.set_shuffle(True)
    assert pl.current is cur and pl.pos == 0 and sorted(names(pl)) == sorted(f"{i}.mp3" for i in range(8))
    assert names(pl) != [f"{i}.mp3" for i in range(8)]
    pl.set_shuffle(False)                                   # back to original, continuing from current
    assert names(pl) == [f"{i}.mp3" for i in range(8)] and pl.current is cur and pl.pos == 2


def test_shuffle_wrap_never_repeats_same_track_back_to_back():
    for seed in range(40):
        pl = Playlist([f"{i}.mp3" for i in range(4)], shuffle=True, repeat="all", rng=random.Random(seed))
        for _ in range(3):
            pl.next()
        last = pl.current
        assert pl.next() is not last and pl.pos == 0


def test_play_next_move_remove_keep_current_stable():
    pl = make_pl(6)
    pl.jump(2)
    cur = pl.current
    assert pl.play_next(5) == 3 and names(pl)[3] == "5.mp3" and pl.current is cur
    assert pl.play_next(0) == 2 and pl.current is cur and pl.pos == 1   # moving a played track forward
    assert pl.move(pl.pos, 1) == 2 and pl.current is cur and pl.pos == 2
    assert not pl.remove(pl.pos)                                        # can't remove the playing track
    n, victim = len(pl), names(pl)[0]
    assert pl.remove(0) and len(pl) == n - 1 and pl.current is cur
    pl.set_shuffle(True); pl.set_shuffle(False)          # a removed track must stay removed
    assert len(pl.order) == n - 1 and victim not in names(pl) and pl.current is cur


def test_peek_next_matches_next():
    pl = make_pl(3, repeat="all")
    for _ in range(5):
        peek = pl.peek_next()
        assert pl.next() is peek


def test_queue_cursor_scrolls():
    c = QueueCursor()
    assert c.window(50, 10) == (0, 10)
    c.to(25, 50)
    lo, hi = c.window(50, 10)
    assert lo <= 25 < hi and hi - lo == 10
    c.to(999, 50); assert c.cursor == 49 and c.window(50, 10) == (40, 50)
    c.to(0, 50); assert c.window(50, 10)[0] == 0
    assert c.window(3, 10) == (0, 3)


# ------------------------------------------------------------------ spectrum / audio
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


def test_player_engine_mute_seek_end(tmp_path):
    wav = tmp_path / "a.wav"; make_wav(wav)
    p = Player(0.8, open_device=False)
    p.load(wav)
    g = p._stream(); next(g)
    assert g.send(1024).shape == (1024, 2) and p.pos == 1024
    p.muted = True
    assert not g.send(512).any(); p.muted = False
    p.paused = True
    assert not g.send(512).any() and p.pos == 1536
    p.paused = False
    p.seek(1); assert abs(p.position - (1536 / 44100 + 1)) < 1e-6
    p.pos = len(p.data) - 100
    assert g.send(1024).shape == (1024, 2)
    g.send(1024); assert p.ended
    p.restart(); assert p.pos == 0 and not p.ended


def test_player_preload_is_used(tmp_path):
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    make_wav(a, freq=300); make_wav(b, freq=900)
    p = Player(0.8, open_device=False)
    p.load(a)
    p.preload(b)
    for _ in range(100):
        if p.is_preloaded(b):
            break
        time.sleep(0.05)
    assert p.is_preloaded(b)
    p.load(b)
    assert not p.is_preloaded(b) and p.duration > 2.9
    p.preload(a); p.load(a)                    # loading while still decoding must not hang/duplicate
    assert p.duration > 2.9


# ------------------------------------------------------------------ files / metadata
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
    s = read_summary(wav)
    assert s.title == "No Tags" and abs(s.duration - 3) < 0.1


def test_library_index_background_and_placeholder(tmp_path):
    wav = tmp_path / "Song.wav"; make_wav(wav)
    idx = LibraryIndex()
    assert idx.get(wav).title == "Song" and idx.get(wav).duration is None   # placeholder before scan
    idx.start([wav])
    for _ in range(100):
        if idx.get(wav).duration is not None:
            break
        time.sleep(0.05)
    assert abs(idx.get(wav).duration - 3) < 0.1


def test_collect(tmp_path):
    (tmp_path / "d").mkdir()
    for n in ("track10.mp3", "track2.mp3", "x.txt"):
        (tmp_path / "d" / n).write_bytes(b"")
    names_ = [p.name for p in collect([str(tmp_path / "d")])]
    assert names_ == ["track2.mp3", "track10.mp3"]


def test_settings_roundtrip(tmp_path):
    p = tmp_path / "x" / "s.json"
    assert settings.load(p) == {}
    settings.save({"volume": 0.4, "shuffle": True}, p)
    assert settings.load(p) == {"volume": 0.4, "shuffle": True}
    p.write_text("not json"); assert settings.load(p) == {}


# ------------------------------------------------------------------ rendering
def _track():
    return Track(Path("x.mp3"), "A very long title " * 6, "Artist", "Album",
                 [("Year", "2024"), ("Genre", "Pop")] * 3, 100.0, generated_cover("t"), False, DEFAULT_THEME)


def _state(trk, spec, view="player", queue=None, **kw):
    d = dict(track=trk, theme=DEFAULT_THEME, theme_target=DEFAULT_THEME, index=1, count=40, mode="ascii",
             shuffle=True, repeat="all", position=12.0, duration=100.0, paused=False, volume=0.8,
             muted=False, notice="hi", spectrum=spec, view=view, queue=queue)
    d.update(kw)
    return ViewState(**d)


def test_renderer_frames_have_exact_size_in_both_views():
    trk, r, spec = _track(), Renderer(), Spectrum()
    for W, H in [(120, 38), (80, 24), (64, 16), (46, 13)]:
        lay = r.layout(W, H, trk)
        spec.step(None, 44100, lay.nbands, 1 / 30)
        rows = tuple(QueueRow(i, f"Track number {i} " * 4, "Some Artist", 200.0 + i if i % 3 else None,
                              "playing" if i == 1 else "next" if i == 2 else "played" if i < 1 else "queued")
                     for i in range(lay.queue_rows))
        q = QueueState(rows, 0, 3, 40)
        for view, queue in (("player", None), ("queue", q)):
            lines = r.frame(_state(trk, spec, view, queue), lay)
            assert len(lines) == H
            assert all(sum(cell_len(s.text) for s in ln) == W for ln in lines), (W, H, view)
    assert r.layout(30, 8, trk) is None
    assert fmt_time(3725) == "1:02:05"


def test_queue_page_shows_selection_and_empty_queue():
    trk, r, spec = _track(), Renderer(), Spectrum()
    lay = r.layout(100, 30, trk)
    spec.step(None, 44100, lay.nbands, 1 / 30)
    rows = (QueueRow(0, "First", "A", 60.0, "playing"), QueueRow(1, "Second", "B", 61.0, "next"))
    text = lambda lines: "\n".join("".join(s.text for s in ln) for ln in lines)
    out = text(r.frame(_state(trk, spec, "queue", QueueState(rows, 0, 1, 2), muted=True), lay))
    assert "Queue" in out and "First" in out and "» " in out and "2/2" in out and "mute" in out
    out = text(r.frame(_state(trk, spec, "queue", QueueState((), 0, 0, 0)), lay))
    assert "Queue is empty" in out
