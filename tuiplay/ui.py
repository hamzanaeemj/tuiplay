"""Pure rendering: (ViewState, Layout) -> list of lines of rich Segments.

Nothing in here touches the terminal, the audio device or the clock, which keeps it
easy to test and to restyle.
"""
from __future__ import annotations

from dataclasses import dataclass

from rich.cells import cell_len, set_cell_size
from rich.segment import Segment
from rich.style import Style

from .art import render_art
from .colors import Theme, mix, sty
from .metadata import Track
from .spectrum import Spectrum

MIN_W, MIN_H = 44, 12
HINTS_PLAYER = [("space", "pause"), ("←→", "seek"), ("↑↓", "vol"), ("n/p", "track"), ("s", "shuffle"),
                ("r", "repeat"), ("tab", "queue"), ("m", "mute"), ("a", "art"), ("q", "quit")]
HINTS_QUEUE = [("↑↓", "select"), ("enter", "play"), ("t", "play next"), ("x", "remove"),
               ("J/K", "move"), ("tab", "back"), ("space", "pause"), ("q", "quit")]


@dataclass(frozen=True)
class QueueRow:
    pos: int
    title: str
    artist: str
    duration: float | None
    state: str            # played | playing | next | queued


@dataclass(frozen=True)
class QueueState:
    rows: tuple           # visible QueueRows only
    top: int
    cursor: int
    total: int


@dataclass
class ViewState:
    """Everything the renderer needs for one frame."""
    track: Track
    theme: Theme            # current (possibly mid-fade) theme
    theme_target: Theme     # where the fade is heading
    index: int              # position in the queue
    count: int
    mode: str               # ascii | blocks | mono
    shuffle: bool
    repeat: str             # off | all | one
    position: float
    duration: float
    paused: bool
    volume: float
    muted: bool
    notice: str
    spectrum: Spectrum
    view: str = "player"    # player | queue
    queue: QueueState | None = None


@dataclass(frozen=True)
class Layout:
    W: int
    H: int
    cw: int          # content width inside the frame
    body_h: int
    art_w: int
    art_h: int
    show_art: bool
    info_w: int
    meta_n: int      # metadata rows shown
    eq_h: int        # equalizer rows (0 = hidden)
    pad_n: int
    eq_y0: int
    bw: int          # bar width
    gap: int
    nbands: int
    queue_rows: int  # list rows available on the queue page


def fmt_time(s: float) -> str:
    s = int(max(0, s))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}"


def seg_line(pieces: list, width: int, base: Style) -> list:
    """[(text, Style)] -> Segments covering exactly `width` cells (ellipsis on overflow)."""
    segs, used = [], 0
    for text, st in pieces:
        if not text:
            continue
        w = cell_len(text)
        if used + w > width:
            room = width - used
            if room >= 1:
                segs.append(Segment(set_cell_size(text, room - 1) + "…", st))
                used = width
            break
        segs.append(Segment(text, st))
        used += w
    if used < width:
        segs.append(Segment(" " * (width - used), base))
    return segs


def two_col(left: list, right: list, width: int, base: Style) -> list:
    """Left-aligned pieces (truncated if needed) plus right-aligned pieces on one line."""
    rw = sum(cell_len(t) for t, _ in right)
    lw = max(0, width - rw - 1)
    return seg_line(left, lw, base) + [Segment(" ", base)] + seg_line(right, rw, base)


def compute_layout(W: int, H: int, meta_len: int) -> Layout | None:
    if W < MIN_W or H < MIN_H:
        return None
    cw, body_h = W - 6, H - 6
    art_h = min(body_h, 34)
    art_w = art_h * 2
    max_w = int(cw * 0.48)
    if art_w > max_w:
        art_w = max_w - max_w % 2
        art_h = art_w // 2
    show_art = cw >= 64 and art_h >= 6
    if not show_art:
        art_w = art_h = 0
    info_w = cw - (art_w + 3 if show_art else 0)

    head = 4  # title, artist, album, separator
    meta_n = min(meta_len, 8, max(0, body_h - head - 6))
    eq_h = body_h - head - meta_n - 1
    while eq_h < 5 and meta_n > 0:
        meta_n -= 1
        eq_h = body_h - head - meta_n - 1
    eq_h = min(eq_h, 16)
    if eq_h < 3:
        eq_h = 0

    bw, gap = 1, 1
    for cand in (3, 2, 1):
        if info_w // (cand + 1) >= 24:
            bw = cand
            break
    nbands = max(8, min(64, (info_w + gap) // (bw + gap)))
    return Layout(W, H, cw, body_h, art_w, art_h, show_art, info_w, meta_n, eq_h,
                  body_h - head - meta_n - eq_h, body_h - eq_h, bw, gap, nbands, max(1, body_h - 2))


class Renderer:
    """Builds frames. Static parts (art, text, borders, queue list) are cached; only the
    equalizer, progress bar and notice row are rebuilt each frame, so the screen diff stays tiny."""

    def __init__(self):
        self._static_key = None
        self._static = None
        self._art_key = None
        self._art = None

    # ---- public ---------------------------------------------------------- #
    def layout(self, W: int, H: int, track: Track) -> Layout | None:
        return compute_layout(W, H, len(track.meta))

    def message(self, W: int, H: int, msg: str, theme: Theme) -> list:
        base = sty(theme.fg, theme.bg)
        mid = sty(theme.accent, theme.bg, bold=True)
        return [seg_line([(msg.center(W), mid)], W, base) if y == H // 2 else [Segment(" " * W, base)]
                for y in range(H)]

    def frame(self, s: ViewState, lay: Layout) -> list:
        th, trk = s.theme, s.track
        base = sty(th.fg, th.bg)
        bst = sty(th.border, th.bg)
        cw = lay.cw
        in_player = s.view != "queue" or s.queue is None

        def wrap(content):
            return [Segment("│", bst), Segment("  ", base)] + content + [Segment("  ", base), Segment("│", bst)]

        art = self._get_art(s, lay)
        skey = (lay, th, id(trk), s.mode, s.shuffle, s.repeat, s.index, s.count, s.view, s.queue)
        if self._static_key != skey:
            self._static_key = skey
            self._static = self._build_static(s, lay, art, wrap, base, bst, in_player)
        st = self._static

        lines = [st["top"], st["blank"]]
        eq_rows = s.spectrum.rows(lay.eq_h, lay.bw, lay.gap) if (lay.eq_h and in_player) else []
        for y in range(lay.body_h):
            row = st["rows"][y]
            if row is None:  # dynamic equalizer row
                i = y - lay.eq_y0
                frac = (lay.eq_h - 1 - i) / max(1, lay.eq_h - 1)  # 1 at the top
                col = mix(th.accent2, th.accent, frac ** 0.8)
                text = eq_rows[i]
                pad = lay.info_w - cell_len(text)
                lpad = pad // 2
                row = wrap(st["left"][y] + [Segment(" " * lpad, base), Segment(text, sty(col, th.bg)),
                                            Segment(" " * (pad - lpad), base)])
            lines.append(row)

        lines.append(wrap(seg_line([(s.notice.rjust(cw), sty(th.dim, th.bg, italic=True))], cw, base)))
        lines.append(wrap(self._progress_row(s, cw, base)))
        lines.append(st["blank"])
        lines.append(st["bottom"])
        return lines

    # ---- internals ------------------------------------------------------- #
    def _get_art(self, s: ViewState, lay: Layout):
        if not lay.show_art:
            return None
        key = (id(s.track), lay.art_w, lay.art_h, s.mode,
               s.theme_target.accent if s.mode == "mono" else None)
        if self._art_key != key:
            self._art = render_art(s.track.cover, lay.art_w, lay.art_h, s.mode, s.theme_target)
            self._art_key = key
        return self._art

    def _info_lines(self, s: ViewState, lay: Layout, base: Style, bst: Style) -> list:
        """Right-hand column of the player page (title, artist, album, metadata)."""
        th, trk = s.theme, s.track
        pieces = [
            [(trk.title, sty(mix(th.fg, (255, 255, 255), 0.4), th.bg, bold=True))],
            [(trk.artist, sty(th.accent, th.bg, bold=True))],
            [(trk.album, sty(th.dim, th.bg, italic=True))],
            [("─" * min(lay.info_w, 46), bst)],
        ]
        for label, value in trk.meta[:lay.meta_n]:
            pieces.append([(f"{label:<13}", sty(th.dim, th.bg)), (value, sty(th.fg, th.bg))])
        pieces += [[] for _ in range(lay.pad_n)]
        return [seg_line(p, lay.info_w, base) for p in pieces]

    def _queue_lines(self, s: ViewState, lay: Layout, base: Style, bst: Style) -> list:
        """Right-hand column of the queue page."""
        th, q, w = s.theme, s.queue, lay.info_w
        plural = "" if q.total == 1 else "s"
        lines = [
            two_col([("Queue", sty(th.accent, th.bg, bold=True)),
                     (f"  ·  {q.total} track{plural}", sty(th.dim, th.bg))],
                    [(f"{q.cursor + 1 if q.total else 0}/{q.total}", sty(th.dim, th.bg))], w, base),
            seg_line([("─" * w, bst)], w, base),
        ]
        for r in q.rows:
            sel = r.pos == q.cursor
            bg = mix(th.bg, th.accent, 0.20) if sel else th.bg
            if r.state == "playing":
                tcol, bold = th.accent, True
            elif r.state == "played":
                tcol, bold = th.dim, False
            else:
                tcol, bold = th.fg, sel
            marker = {"playing": "▶ ", "next": "» "}.get(r.state, "  ")
            left = [(marker, sty(th.accent, bg, bold=True)),
                    (f"{r.pos + 1:>3}  ", sty(th.dim, bg)),
                    (r.title, sty(tcol, bg, bold=bold))]
            if r.artist:
                left.append((f"  {r.artist}", sty(th.dim, bg)))
            dur = fmt_time(r.duration) if r.duration is not None else "--:--"
            lines.append(two_col(left, [(dur, sty(th.dim, bg))], w, sty(th.fg, bg)))
        if not q.rows:
            lines.append(seg_line([("Queue is empty", sty(th.dim, th.bg))], w, base))
        return lines

    def _build_static(self, s, lay, art, wrap, base, bst, in_player) -> dict:
        th, W = s.theme, lay.W
        info = (self._info_lines(s, lay, base, bst) if in_player
                else self._queue_lines(s, lay, base, bst))
        blank_info = [Segment(" " * lay.info_w, base)]

        left, rows = {}, []
        for y in range(lay.body_h):
            lp = []
            if lay.show_art:
                ay = y - (lay.body_h - lay.art_h) // 2
                lp = list(art[ay]) if 0 <= ay < lay.art_h else [Segment(" " * lay.art_w, base)]
                lp.append(Segment("   ", base))
            left[y] = lp
            if in_player and lay.eq_h and y >= lay.eq_y0:
                rows.append(None)  # equalizer rows are filled in every frame
            else:
                rows.append(wrap(lp + (info[y] if y < len(info) else blank_info)))

        label = " ♫ Now Playing " if in_player else " ♫ Queue "
        flags = (["shuffle"] if s.shuffle else []) + ([f"repeat {s.repeat}"] if s.repeat != "off" else [])
        right = " " + " · ".join(flags + [f"{s.index + 1}/{s.count}"]) + " "
        fill = W - 4 - cell_len(label) - cell_len(right)
        top = seg_line([("╭─", bst), (label, sty(th.accent, th.bg, bold=True)), ("─" * max(0, fill), bst),
                        (right, sty(th.dim, th.bg)), ("─╮", bst)], W, base)

        pcs, used = [], 0
        for k, v in (HINTS_PLAYER if in_player else HINTS_QUEUE):
            need = cell_len(k) + cell_len(v) + 3
            if 4 + used + need > W:
                break
            pcs += [(" " + k, sty(th.accent, th.bg, bold=True)), (" " + v + " ", sty(th.dim, th.bg))]
            used += need
        bottom = seg_line([("╰─", bst)] + pcs + [("─" * max(0, W - 4 - used), bst), ("─╯", bst)], W, base)
        return dict(top=top, bottom=bottom, blank=wrap([Segment(" " * lay.cw, base)]), rows=rows, left=left)

    @staticmethod
    def _progress_row(s: ViewState, cw: int, base: Style) -> list:
        th = s.theme
        dur = s.duration or s.track.duration or 1.0
        pos = min(s.position, dur)
        icon = "▮▮" if s.paused else "▶ "
        left = [(f"{icon} ", sty(th.accent, th.bg, bold=True)), (f"{fmt_time(pos)} ", sty(th.fg, th.bg))]
        right = [(f" {fmt_time(dur)}", sty(th.fg, th.bg))]
        vol = []
        if cw >= 70:
            vw = 8
            filled = 0 if s.muted else round(s.volume * vw)
            vol = [("   vol ", sty(th.dim, th.bg))]
            vol += [("━", sty(th.accent if i < filled else mix(th.dim, th.bg, 0.4), th.bg)) for i in range(vw)]
            vol += [(" mute" if s.muted else f" {int(s.volume * 100):3d}%", sty(th.dim, th.bg))]
            vol += [(" " if s.muted else "", sty(th.dim, th.bg))]
        fixed = sum(cell_len(t) for t, _ in left + right + vol)
        bw = max(8, cw - fixed)
        knob = min(bw - 1, int(pos / dur * bw))
        bar = []
        for i in range(bw):
            if i < knob:
                bar.append(("━", sty(mix(th.accent2, th.accent, i / max(1, bw - 1)), th.bg)))
            elif i == knob:
                bar.append(("●", sty(mix(th.fg, (255, 255, 255), 0.5), th.bg, bold=True)))
            else:
                bar.append(("─", sty(mix(th.dim, th.bg, 0.35), th.bg)))
        return seg_line(left + bar + right + vol, cw, base)
