"""Play queue logic: shuffle, repeat modes, play-next, reorder, remove. Pure Python, no I/O."""
from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

REPEAT_MODES = ("off", "all", "one")


@dataclass(eq=False)  # identity semantics: the same file may legitimately appear twice
class Entry:
    path: Path


class Playlist:
    """`order` is what will be played (and what the queue page shows); `pos` is the current
    index into it. `base` remembers the un-shuffled sequence so turning shuffle off restores it."""

    def __init__(self, paths, shuffle: bool = False, repeat: str = "off", rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.base = [Entry(Path(p)) for p in paths]
        self.order = list(self.base)
        self.pos = 0
        self.shuffle = False
        self.repeat = repeat if repeat in REPEAT_MODES else "off"
        if shuffle:
            self.shuffle = True
            self.rng.shuffle(self.order)  # a true shuffle: any track may start

    # ---- inspection ------------------------------------------------------ #
    def __len__(self) -> int:
        return len(self.order)

    @property
    def current(self) -> Entry | None:
        return self.order[self.pos] if self.order else None

    def at(self, pos: int) -> Entry:
        return self.order[pos]

    @staticmethod
    def _index_of(entry: Entry, seq: list) -> int:
        return next(i for i, e in enumerate(seq) if e is entry)

    # ---- modes ----------------------------------------------------------- #
    def set_shuffle(self, on: bool):
        if on == self.shuffle:
            return
        self.shuffle = on
        cur = self.current
        if cur is None:
            return
        if on:  # current track stays first, everything else is shuffled
            rest = [e for e in self.order if e is not cur]
            self.rng.shuffle(rest)
            self.order = [cur] + rest
            self.pos = 0
        else:   # back to the original sequence, continuing from the current track
            self.order = list(self.base)
            self.pos = self._index_of(cur, self.order)

    def cycle_repeat(self) -> str:
        self.repeat = REPEAT_MODES[(REPEAT_MODES.index(self.repeat) + 1) % len(REPEAT_MODES)]
        return self.repeat

    # ---- navigation ------------------------------------------------------ #
    def peek_next(self, manual: bool = False) -> Entry | None:
        """What next() would return, without moving. None if unknown (e.g. a reshuffle) or the end."""
        if not self.order:
            return None
        if self.repeat == "one" and not manual:
            return self.current
        if self.pos + 1 < len(self.order):
            return self.order[self.pos + 1]
        if self.repeat == "all":
            return None if (self.shuffle and len(self.order) > 1) else self.order[0]
        return None

    def next(self, manual: bool = False) -> Entry | None:
        """Advance. `manual` = the user pressed next (repeat-one then still moves on)."""
        if not self.order:
            return None
        if self.repeat == "one" and not manual:
            return self.current
        if self.pos + 1 < len(self.order):
            self.pos += 1
        elif self.repeat == "all":
            if self.shuffle and len(self.order) > 1:
                last = self.current
                self.rng.shuffle(self.order)
                if self.order[0] is last:  # never the same track twice in a row
                    j = self.rng.randrange(1, len(self.order))
                    self.order[0], self.order[j] = self.order[j], self.order[0]
            self.pos = 0
        else:
            return None
        return self.current

    def prev(self) -> Entry | None:
        if self.pos > 0:
            self.pos -= 1
        elif self.repeat == "all" and len(self.order) > 1:
            self.pos = len(self.order) - 1
        else:
            return None
        return self.current

    def jump(self, pos: int) -> Entry | None:
        if not self.order:
            return None
        self.pos = max(0, min(pos, len(self.order) - 1))
        return self.current

    # ---- editing (all keep `pos` pointing at the same entry) -------------- #
    def _sync_base(self):
        if not self.shuffle:  # un-shuffled: the visible order *is* the base order
            self.base = list(self.order)

    def play_next(self, pos: int) -> int:
        """Move the entry at `pos` to directly after the current one. Returns its new index."""
        if not 0 <= pos < len(self.order) or pos == self.pos:
            return pos
        e = self.order.pop(pos)
        if pos < self.pos:
            self.pos -= 1
        self.order.insert(self.pos + 1, e)
        self._sync_base()
        return self.pos + 1

    def move(self, pos: int, delta: int) -> int:
        """Swap the entry at `pos` with its neighbour. Returns the entry's new index."""
        j = pos + delta
        if not (0 <= pos < len(self.order) and 0 <= j < len(self.order)):
            return pos
        cur = self.current
        self.order[pos], self.order[j] = self.order[j], self.order[pos]
        self.pos = self._index_of(cur, self.order)
        self._sync_base()
        return j

    def remove(self, pos: int) -> bool:
        """Remove from the queue. The playing track can't be removed."""
        if not 0 <= pos < len(self.order) or pos == self.pos:
            return False
        e = self.order.pop(pos)
        if pos < self.pos:
            self.pos -= 1
        self.base = [b for b in self.base if b is not e]
        return True
