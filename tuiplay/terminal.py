"""Terminal I/O: non-blocking key input and a diff-based full-screen writer."""
from __future__ import annotations

import os
import queue
import re
import sys
import threading
import time

from rich.cells import cell_len
from rich.color import ColorSystem

_ESC = re.compile(r"\x1b[\[O][0-9;]*([A-Za-z~])")
_ARROWS = {"A": "up", "B": "down", "C": "right", "D": "left"}


def parse_keys(data: str) -> list:
    """Raw terminal bytes -> key names ('up', 'left', 'esc', or the character itself)."""
    out, i = [], 0
    while i < len(data):
        m = _ESC.match(data, i)
        if m:
            out.append(_ARROWS.get(m.group(1), "?"))
            i = m.end()
        elif data[i] == "\x1b":
            out.append("esc")
            i += 1
        else:
            out.append(data[i])
            i += 1
    return out


class Keys:
    """Context manager: puts the tty in cbreak mode and collects keys on a thread."""

    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self._stop = threading.Event()

    def __enter__(self):
        if os.name == "nt":
            target = self._win
        else:
            import termios
            import tty
            self.fd = sys.stdin.fileno()
            self._old = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
            target = self._posix
        threading.Thread(target=target, daemon=True).start()
        return self

    def __exit__(self, *a):
        self._stop.set()
        if os.name != "nt":
            import termios
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self._old)

    def _posix(self):
        import select
        while not self._stop.is_set():
            r, _, _ = select.select([self.fd], [], [], 0.05)
            if r:
                for k in parse_keys(os.read(self.fd, 64).decode(errors="ignore")):
                    self.q.put(k)

    def _win(self):  # pragma: no cover
        import msvcrt
        names = {"H": "up", "P": "down", "K": "left", "M": "right"}
        while not self._stop.is_set():
            if msvcrt.kbhit():
                ch = msvcrt.getwch()
                self.q.put(names.get(msvcrt.getwch(), "?") if ch in ("\x00", "\xe0") else ch)
            else:
                time.sleep(0.02)

    def drain(self) -> list:
        out = []
        while True:
            try:
                out.append(self.q.get_nowait())
            except queue.Empty:
                return out


_CS = {"standard": ColorSystem.STANDARD, "256": ColorSystem.EIGHT_BIT,
       "truecolor": ColorSystem.TRUECOLOR, "windows": ColorSystem.WINDOWS}


class Screen:
    """Alternate-screen writer that only repaints the lines that changed."""

    def __init__(self, color_system: str | None):
        self.cs = _CS.get(color_system or "", ColorSystem.TRUECOLOR)
        self.prev: list = []
        self.size = None

    def __enter__(self):
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[2J")
        sys.stdout.flush()
        return self

    def __exit__(self, *a):
        sys.stdout.write("\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()

    def _ansi(self, line) -> str:
        return "".join(s.style.render(s.text, color_system=self.cs) if s.style else s.text for s in line)

    def draw(self, lines: list):
        """lines: list of rows, each a list of rich Segments of equal total width."""
        out = []
        size = (len(lines), sum(cell_len(s.text) for s in lines[0]) if lines else 0)
        if size != self.size:
            self.size, self.prev = size, []
            out.append("\x1b[0m\x1b[2J")
        for y, line in enumerate(lines):
            if y < len(self.prev) and self.prev[y] == line:
                continue
            out.append(f"\x1b[{y + 1};1H{self._ansi(line)}")
        self.prev = lines
        if out:
            sys.stdout.write("".join(out))
            sys.stdout.flush()
