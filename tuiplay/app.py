"""Controller: owns playback state and the queue, reacts to keys, drives the render loop."""
from __future__ import annotations

import shutil
import time

from rich.console import Console

from .art import ART_MODES
from .audio import Player
from .colors import DEFAULT_THEME, Theme
from .config import FPS
from .library import LibraryIndex
from .metadata import Summary, Track, read_track
from .playlist import Entry, Playlist
from .queueview import QueueCursor
from .spectrum import Spectrum
from .terminal import Keys, Screen
from .ui import Layout, QueueRow, QueueState, Renderer, ViewState

FADE_SECONDS = 0.9
NOTICE_SECONDS = 2.0


class App:
    def __init__(self, paths: list, mode: str, volume: float, shuffle: bool, repeat: str,
                 console: Console, player: Player | None = None):
        self.mode = mode
        self.console = console
        self.player = player or Player(volume)
        self.playlist = Playlist(paths, shuffle=shuffle, repeat=repeat)
        self.library = LibraryIndex()
        self.library.start(paths)
        self.spec = Spectrum()
        self.renderer = Renderer()
        self.qcur = QueueCursor()
        self.qrows = 10
        self.view = "player"
        self.track: Track | None = None
        self.theme_from: Theme = DEFAULT_THEME
        self.theme_to: Theme = DEFAULT_THEME
        self.fade_t0 = 0.0
        self.notice = ("", 0.0)
        self.screen: Screen | None = None
        self.last_error = ""

    # ---- theme / notices ------------------------------------------------- #
    def theme(self) -> Theme:
        t = min(1.0, (time.monotonic() - self.fade_t0) / FADE_SECONDS)
        return self.theme_from.lerp(self.theme_to, t * t * (3 - 2 * t))

    def say(self, msg: str):
        self.notice = (msg, time.monotonic() + NOTICE_SECONDS)

    # ---- playback / queue control --------------------------------------- #
    def _play(self, entry: Entry) -> bool:
        """Load and start `entry`. On failure the current track keeps its state."""
        path, p = entry.path, self.player
        if self.screen and not p.is_preloaded(path):
            W, H = shutil.get_terminal_size()
            self.screen.draw(self.renderer.message(W, H, f"Loading  {path.name} …", self.theme()))
        was_paused = p.paused
        try:
            trk = read_track(path)
            p.paused = True
            p.load(path)
        except Exception as e:
            p.paused = was_paused
            self.last_error = f"Can't play {path.name}: {e}"
            self.say(self.last_error)
            return False
        self.track = trk
        self.library.put(path, Summary(trk.title, trk.artist, trk.duration or p.duration))
        self.theme_from, self.theme_to, self.fade_t0 = self.theme(), trk.theme, time.monotonic()
        p.paused = False
        if self.screen:
            self.screen.set_title(f"♫ {trk.artist} – {trk.title}")
        self._schedule_preload()
        return True

    def _schedule_preload(self):
        nxt = self.playlist.peek_next(manual=True) if self.playlist.repeat == "one" else self.playlist.peek_next()
        if nxt is not None and nxt is not self.playlist.current:
            self.player.preload(nxt.path)

    def start(self) -> bool:
        """Play the first playable track in the queue (used once at startup)."""
        for _ in range(len(self.playlist)):
            if self._play(self.playlist.current):
                return True
            if self.playlist.next(manual=True) is None:
                break
        return False

    def _advance(self, manual: bool):
        pl, p = self.playlist, self.player
        for _ in range(max(1, len(pl))):
            e = pl.next(manual)
            if e is None:
                if manual:
                    self.say("End of queue")
                else:                       # natural end: park on the first frame
                    p.restart()
                    p.paused = True
                return
            if self._play(e):
                return

    def _previous(self):
        pl, p = self.playlist, self.player
        if p.position > 3:
            p.restart()
            return
        old = pl.pos
        e = pl.prev()
        if e is None:
            p.restart()
        elif not self._play(e):
            pl.pos = old

    def _play_pos(self, pos: int):
        pl = self.playlist
        old = pl.pos
        e = pl.jump(pos)
        if e is not None and not self._play(e):
            pl.pos = old

    def _on_track_end(self):
        p = self.player
        p.ended = False
        if self.playlist.repeat == "one":
            p.restart()
            return
        self._advance(manual=False)

    # ---- input ----------------------------------------------------------- #
    def handle(self, k: str) -> bool:
        """Returns True when the app should quit."""
        if k in ("q", "Q", "\x03") and not (k == "Q" and self.view == "player"):
            return True
        if self.view == "queue" and self._queue_key(k):
            return False
        p, pl = self.player, self.playlist
        if k in (" ", "\r", "\n"):
            p.paused = not p.paused
        elif k == "left":
            p.seek(-5)
        elif k == "right":
            p.seek(5)
        elif k == "[":
            p.seek(-30)
        elif k == "]":
            p.seek(30)
        elif k in ("up", "+", "="):
            self._volume(+0.05)
        elif k in ("down", "-"):
            self._volume(-0.05)
        elif k == "m":
            p.muted = not p.muted
            self.say("Muted" if p.muted else "Unmuted")
        elif k == "n":
            self._advance(manual=True)
        elif k == "p":
            self._previous()
        elif k == "0":
            p.restart()
        elif k == "a":
            self.mode = ART_MODES[(ART_MODES.index(self.mode) + 1) % len(ART_MODES)]
            self.say(f"Art style: {self.mode}")
        elif k == "s":
            pl.set_shuffle(not pl.shuffle)
            self.qcur.to(pl.pos, len(pl))
            self.say("Shuffle on" if pl.shuffle else "Shuffle off")
            self._schedule_preload()
        elif k == "r":
            self.say(f"Repeat {pl.cycle_repeat()}")
            self._schedule_preload()
        elif k in ("tab", "Q"):
            self.view = "queue" if self.view == "player" else "player"
            self.qcur.to(pl.pos, len(pl))
        return False

    def _volume(self, delta: float):
        p = self.player
        p.volume = max(0.0, min(1.0, round(p.volume + delta, 2)))
        p.muted = False
        self.say(f"Volume {int(p.volume * 100)}%")

    def _queue_key(self, k: str) -> bool:
        """Queue-page keys. Returns True if the key was consumed."""
        pl, c = self.playlist, self.qcur
        n = len(pl)
        if k in ("up", "k"):
            c.move(-1, n)
        elif k in ("down", "j"):
            c.move(1, n)
        elif k == "pgup":
            c.move(-max(1, self.qrows - 1), n)
        elif k == "pgdn":
            c.move(max(1, self.qrows - 1), n)
        elif k in ("home", "g"):
            c.to(0, n)
        elif k in ("end", "G"):
            c.to(n - 1, n)
        elif k in ("\r", "\n"):
            self._play_pos(c.cursor)
        elif k == "t":
            title = self.library.get(pl.at(c.cursor).path).title if n else ""
            if c.cursor == pl.pos:
                self.say("That's the playing track")
            else:
                c.cursor = pl.play_next(c.cursor)
                self.say(f"Up next: {title}")
                self._schedule_preload()
        elif k in ("x", "delete", "backspace"):
            if pl.remove(c.cursor):
                c.clamp(len(pl))
                self.say("Removed from queue")
                self._schedule_preload()
            else:
                self.say("Can't remove the playing track")
        elif k in ("J", "shift-down"):
            c.cursor = pl.move(c.cursor, +1)
            self._schedule_preload()
        elif k in ("K", "shift-up"):
            c.cursor = pl.move(c.cursor, -1)
            self._schedule_preload()
        elif k in ("tab", "esc", "Q"):
            self.view = "player"
        else:
            return False
        return True

    # ---- one frame ------------------------------------------------------- #
    def _queue_state(self, lay: Layout) -> QueueState:
        pl = self.playlist
        total = len(pl)
        lo, hi = self.qcur.window(total, lay.queue_rows)
        rows = []
        for pos in range(lo, hi):
            e = pl.at(pos)
            sm = self.library.get(e.path)
            title, artist, dur = sm.title, sm.artist, sm.duration
            if pos == pl.pos and self.track is not None:
                title, artist, dur = self.track.title, self.track.artist, self.track.duration or dur
            state = ("playing" if pos == pl.pos else "next" if pos == pl.pos + 1
                     else "played" if pos < pl.pos else "queued")
            rows.append(QueueRow(pos, title, artist, dur, state))
        return QueueState(tuple(rows), lo, self.qcur.cursor, total)

    def view_state(self, lay: Layout) -> ViewState:
        msg, until = self.notice
        pl, p = self.playlist, self.player
        return ViewState(
            track=self.track, theme=self.theme(), theme_target=self.theme_to,
            index=pl.pos, count=len(pl), mode=self.mode, shuffle=pl.shuffle, repeat=pl.repeat,
            position=p.position, duration=p.duration, paused=p.paused, volume=p.volume, muted=p.muted,
            notice=msg if time.monotonic() < until else "", spectrum=self.spec,
            view=self.view, queue=self._queue_state(lay) if self.view == "queue" else None)

    def render(self, W: int, H: int, dt: float) -> list:
        lay = self.renderer.layout(W, H, self.track)
        if lay is None:
            return self.renderer.message(W, H, "Terminal too small", self.theme())
        self.qrows = lay.queue_rows
        frames = None if self.player.paused else self.player.window(Spectrum.N)
        self.spec.step(frames, Player.SR, lay.nbands, dt)
        return self.renderer.frame(self.view_state(lay), lay)

    # ---- main loop ------------------------------------------------------- #
    def run(self):
        with Screen(self.console.color_system) as scr, Keys() as keys:
            self.screen = scr
            scr.set_title(f"♫ {self.track.artist} – {self.track.title}")
            last = time.monotonic()
            while True:
                t = time.monotonic()
                dt, last = t - last, t
                for k in keys.drain():
                    if self.handle(k):
                        return
                if self.player.ended:
                    self._on_track_end()
                W, H = shutil.get_terminal_size()
                scr.draw(self.render(W, H, min(dt, 0.2)))
                time.sleep(max(0.0, 1.0 / FPS - (time.monotonic() - t)))
