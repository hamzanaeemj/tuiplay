"""Command-line entry point."""
from __future__ import annotations

import argparse
import os
import sys

from rich.console import Console

from .app import App
from .art import ART_MODES
from .library import collect


def main(argv: list | None = None):
    ap = argparse.ArgumentParser(prog="tuiplay",
                                 description="Terminal music player with ASCII cover art and a live equalizer.")
    ap.add_argument("paths", nargs="+", help="audio files and/or folders")
    ap.add_argument("--mode", choices=ART_MODES, default="ascii", help="cover art style (default: ascii)")
    ap.add_argument("--volume", type=float, default=0.8, help="0.0 - 1.0 (default 0.8)")
    ap.add_argument("--repeat", action="store_true", help="repeat the queue")
    ap.add_argument("--truecolor", action="store_true", help="force 24-bit colour")
    a = ap.parse_args(argv)

    paths = collect(a.paths)
    if not paths:
        sys.exit("No playable files found.")
    if not sys.stdout.isatty():
        sys.exit("tuiplay needs an interactive terminal.")
    if os.name == "nt":
        os.system("")  # enable ANSI escapes on Windows 10+

    console = Console(color_system="truecolor" if a.truecolor else "auto")
    app = App(paths, a.mode, max(0.0, min(1.0, a.volume)), a.repeat, console)
    console.print(f"[bold]♫[/] loading {paths[0].name} …")
    i = 0
    while not app.load(i):
        i += 1
        if i >= len(paths):
            sys.exit(app.last_error or "Nothing could be played.")
    try:
        app.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
