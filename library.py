"""Turning CLI arguments into a play queue."""
from __future__ import annotations

import re
import sys
import threading
from pathlib import Path

from .config import AUDIO_EXTS
from .metadata import Summary, read_summary


def _natural_key(p: Path):
    return [int(c) if c.isdigit() else c.lower() for c in re.split(r"(\d+)", str(p))]


def collect(args: list) -> list:
    """Files are kept in the order given; folders are expanded recursively (natural sort)."""
    out = []
    for a in args:
        p = Path(a).expanduser()
        if p.is_dir():
            out += sorted((f for f in p.rglob("*") if f.suffix.lower() in AUDIO_EXTS), key=_natural_key)
        elif p.is_file():
            out.append(p)
        else:
            print(f"skipping {a}: not found", file=sys.stderr)
    return out


class LibraryIndex:
    """Reads titles/artists/durations for the whole queue on a background thread, so the queue
    page can show real names without delaying startup. Unknown files show their filename."""

    def __init__(self):
        self._data: dict = {}
        self._lock = threading.Lock()

    def start(self, paths: list):
        threading.Thread(target=self._work, args=(list(dict.fromkeys(paths)),), daemon=True).start()

    def _work(self, paths: list):
        for p in paths:
            s = read_summary(p)
            with self._lock:
                self._data.setdefault(p, s)

    def put(self, path: Path, summary: Summary):
        with self._lock:
            self._data[path] = summary

    def get(self, path: Path) -> Summary:
        with self._lock:
            return self._data.get(path) or Summary(path.stem, "", None)
