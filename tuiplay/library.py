"""Turning CLI arguments into a play queue."""
from __future__ import annotations

import re
import sys
from pathlib import Path

from .config import AUDIO_EXTS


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
