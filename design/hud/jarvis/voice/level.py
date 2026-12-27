"""How loud it is, as the number from 0 to 20 that the level ring shows."""

from __future__ import annotations

import time
from collections.abc import Callable

import numpy as np

HIGHEST = 20
MOST_PER_SECOND = 15


def loudness_of(samples: np.ndarray) -> float:
    """The root mean square, from 0 to 32768."""
    return float(np.sqrt(np.mean(np.square(samples.astype(np.float64)))))


def level_of(samples: np.ndarray) -> int:
    loudness = loudness_of(samples)
    if loudness == 0:
        return 0
    decibels = 20 * np.log10(loudness / 32768)
    return min(HIGHEST, max(0, round((decibels + 50) / 2)))


class LevelMeter:
    """Sends a level only when it is a new one, and not too often. Belongs to one thread."""

    def __init__(self, send: Callable[[int], None]) -> None:
        self._send = send
        self._last = 0
        self._sent_at = 0.0

    def show(self, level: int) -> None:
        now = time.monotonic()
        if level != self._last and now - self._sent_at >= 1 / MOST_PER_SECOND:
            self._last, self._sent_at = level, now
            self._send(level)

    def rest(self) -> None:
        """Nothing is heard any more."""
        if self._last:
            self._last = 0
            self._send(0)
