"""Command-line entry point."""
from __future__ import annotations

import argparse
import os
import sys

from rich.console import Console

from . import settings
from .app import App
from .art import ART_MODES
from .library import collect
from .playlist import REPEAT_MODES


def main(argv: list | None = None):
    ap = argparse.ArgumentParser(prog="tuiplay",
                                 description="Terminal music player with ASCII cover art, a live equalizer and a queue.")
    ap.add_argument("paths", nargs="+", help="audio files and/or folders")
    ap.add_argument("--mode", choices=ART_MODES, help="cover art style (default: ascii)")
    ap.add_argument("--volume", type=float, help="0.0 - 1.0 (default 0.8)")
    ap.add_argument("--shuffle", action=argparse.BooleanOptionalAction, default=None, help="shuffle the queue")
    ap.add_argument("--repeat", nargs="?", const="all", choices=REPEAT_MODES, help="off | all | one (bare flag = all)")
    ap.add_argument("--truecolor", action="store_true", help="force 24-bit colour")
    a = ap.parse_args(argv)

    paths = collect(a.paths)
    if not paths:
        sys.exit("No playable files found.")
    if not sys.stdout.isatty():
        sys.exit("tuiplay needs an interactive terminal.")
    if os.name == "nt":
        os.system("")  # enable ANSI escapes on Windows 10+

    saved = settings.load()                       # last session's choices; flags win
    mode = a.mode or (saved.get("mode") if saved.get("mode") in ART_MODES else "ascii")
    volume = a.volume if a.volume is not None else saved.get("volume", 0.8)
    shuffle = a.shuffle if a.shuffle is not None else bool(saved.get("shuffle", False))
    repeat = a.repeat or (saved.get("repeat") if saved.get("repeat") in REPEAT_MODES else "off")
    try:
        volume = max(0.0, min(1.0, float(volume)))
    except (TypeError, ValueError):
        volume = 0.8

    console = Console(color_system="truecolor" if a.truecolor else "auto")
    app = App(paths, mode, volume, shuffle, repeat, console)
    console.print(f"[bold]♫[/] loading {app.playlist.current.path.name} …")
    if not app.start():
        sys.exit(app.last_error or "Nothing could be played.")
    try:
        app.run()
    except KeyboardInterrupt:
        pass
    finally:
        settings.save(dict(volume=app.player.volume, mode=app.mode,
                           shuffle=app.playlist.shuffle, repeat=app.playlist.repeat))


if __name__ == "__main__":
    main()
