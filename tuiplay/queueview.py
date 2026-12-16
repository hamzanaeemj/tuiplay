"""Cursor + scroll state for the queue page."""
from __future__ import annotations


class QueueCursor:
    def __init__(self):
        self.cursor = 0
        self.top = 0

    def clamp(self, total: int):
        self.cursor = max(0, min(self.cursor, max(0, total - 1)))

    def move(self, delta: int, total: int):
        self.cursor += delta
        self.clamp(total)

    def to(self, index: int, total: int):
        self.cursor = index
        self.clamp(total)

    def window(self, total: int, rows: int) -> tuple:
        """Scroll just enough to keep the cursor visible; returns (first, stop) row indexes."""
        self.clamp(total)
        if self.cursor < self.top:
            self.top = self.cursor
        elif self.cursor >= self.top + rows:
            self.top = self.cursor - rows + 1
        self.top = max(0, min(self.top, max(0, total - rows)))
        return self.top, min(total, self.top + rows)
