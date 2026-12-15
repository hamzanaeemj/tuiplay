"""Controller: owns playback state, reacts to keys, drives the render loop."""
from __future__ import annotations

import shutil
import time
from pathlib import Path

from rich.console import Console

from .art import ART_MODES
from .audio import Player
from .colors import DEFAULT_THEME, Theme
from .config import FPS
from .metadata import Track, read_track
from .spectrum import Spectrum
from .terminal import Keys, Screen
from .ui import Renderer, ViewState

FADE_SECONDS = 0.9
NOTICE_SECONDS = 2.0


class App:
    def __init__(self, paths: list, mode: str, volume: float, repeat: bool, console: Console,
                 player: Player | None = None):
        self.paths = paths
        self.mode = mode
        self.repeat = repeat
        self.console = console
        self.player = player or Player(volume)
        self.spec = Spectrum()
        self.renderer = Renderer()
        self.index = 0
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

    # ---- queue ----------------------------------------------------------- #
    def load(self, i: int) -> bool:
        self.index = i % len(self.paths)
        path = self.paths[self.index]
        if self.screen:
            W, H = shutil.get_terminal_size()
            self.screen.draw(self.renderer.message(W, H, f"Loading  {path.name} …", self.theme()))
        try:
            trk = read_track(path)
            self.player.paused = True
            self.player.load(path)
        except Exception as e:
            self.last_error = f"Can't play {path.name}: {e}"
            self.say(self.last_error)
            return False
        self.track = trk
        self.theme_from, self.theme_to, self.fade_t0 = self.theme(), trk.theme, time.monotonic()
        self.player.paused = False
        return True

    def advance(self, step: int):
        if len(self.paths) == 1:
            self.player.restart()
            return
        i = self.index
        for _ in range(len(self.paths)):
            i += step
            if self.load(i):
                return

    def _on_track_end(self):
        p = self.player
        p.ended = False
        if len(self.paths) == 1:
            p.restart()
            p.paused = not self.repeat
        elif self.index < len(self.paths) - 1 or self.repeat:
            self.advance(1)
        else:
            p.restart()
            p.paused = True

    # ---- input ----------------------------------------------------------- #
    def handle(self, k: str) -> bool:
        """Returns True when the app should quit."""
        p = self.player
        if k in ("q", "Q", "\x03", "esc"):
            return True
        if k in (" ", "\r", "\n"):
            p.paused = not p.paused
        elif k == "left":
            p.seek(-5)
        elif k == "right":
            p.seek(5)
        elif k in ("up", "+", "="):
            p.volume = min(1.0, round(p.volume + 0.05, 2))
            self.say(f"Volume {int(p.volume * 100)}%")
        elif k in ("down", "-"):
            p.volume = max(0.0, round(p.volume - 0.05, 2))
            self.say(f"Volume {int(p.volume * 100)}%")
        elif k == "n":
            self.advance(1)
        elif k == "p":
            if p.position > 3 or len(self.paths) == 1:
                p.restart()
            else:
                self.advance(-1)
        elif k == "0":
            p.restart()
        elif k == "a":
            self.mode = ART_MODES[(ART_MODES.index(self.mode) + 1) % len(ART_MODES)]
            self.say(f"Art style: {self.mode}")
        elif k == "r":
            self.repeat = not self.repeat
            self.say(f"Repeat {'on' if self.repeat else 'off'}")
        return False

    # ---- one frame ------------------------------------------------------- #
    def view_state(self) -> ViewState:
        msg, until = self.notice
        return ViewState(
            track=self.track, theme=self.theme(), theme_target=self.theme_to,
            index=self.index, count=len(self.paths), mode=self.mode, repeat=self.repeat,
            position=self.player.position, duration=self.player.duration,
            paused=self.player.paused, volume=self.player.volume,
            notice=msg if time.monotonic() < until else "", spectrum=self.spec)

    def render(self, W: int, H: int, dt: float) -> list:
        lay = self.renderer.layout(W, H, self.track)
        if lay is None:
            return self.renderer.message(W, H, "Terminal too small", self.theme())
        frames = None if self.player.paused else self.player.window(Spectrum.N)
        self.spec.step(frames, Player.SR, lay.nbands, dt)
        return self.renderer.frame(self.view_state(), lay)

    # ---- main loop ------------------------------------------------------- #
    def run(self):
        with Screen(self.console.color_system) as scr, Keys() as keys:
            self.screen = scr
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
