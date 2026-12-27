"""What the window shows of a voice: how loud it is, and how strong each of its tones is."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import NamedTuple

import numpy as np

HIGHEST = 20
MOST_PER_SECOND = 15

# From the deepest tone of a voice to the hiss of an "s", in steps that sound equally large
BANDS = 22
DEEPEST, SHARPEST = 90, 6500
# So many pictures of the tones are made of each piece of sound, because a piece lasts longer than a syllable's edge.
SLICES = 2
# High tones are weaker in every voice. This much is added for each octave, so that all of them can be seen.
MORE_PER_OCTAVE = 4.0
FULL = 32768
SILENT = -120.0

# In decibels: how far above the noise of the room a tone has to be, and how far the loudest one is above that, at least.
# The noise is what stays. It is taken for louder only slowly, and what was loudest is forgotten slowly too.
ABOVE_NOISE = 11.0
LEAST_RANGE = 24.0
NOISE_RISES = 0.12
NOISE_FALLS = 0.25
LOUDEST_FALLS = 0.3
# Jarvis's own voice comes without noise, so there it is this far below the loudest tone.
RANGE_OF_OWN_VOICE = 38.0
LEAST_LOUDEST = -60.0


class Sound(NamedTuple):
    """level: from 0 to 20. bands: for each slice the strength of every tone, from 0 to 100."""

    level: int
    bands: tuple[tuple[int, ...], ...]


SILENCE = Sound(0, ((0,) * BANDS,) * SLICES)


def loudness_of(samples: np.ndarray) -> float:
    """The root mean square, from 0 to 32768."""
    return float(np.sqrt(np.mean(np.square(samples.astype(np.float64)))))


def level_of(samples: np.ndarray) -> int:
    loudness = loudness_of(samples)
    if loudness == 0:
        return 0
    decibels = 20 * np.log10(loudness / FULL)
    return min(HIGHEST, max(0, round((decibels + 50) / 2)))


class Tones:
    """Takes a voice apart, piece by piece. It adapts to it, so that a quiet microphone shows as much as a loud one."""

    def __init__(self, rate: int, has_noise: bool) -> None:
        self._rate = rate
        self._has_noise = has_noise
        self._noise: np.ndarray | None = None
        self._loudest = SILENT
        self._length = 0

    def hear(self, samples: np.ndarray) -> Sound:
        return Sound(level_of(samples), tuple(self._strengths(part) for part in np.array_split(samples, SLICES)))

    def _strengths(self, samples: np.ndarray) -> tuple[int, ...]:
        tones = self._decibels(samples)
        self._loudest = max(float(tones.max()), self._loudest - LOUDEST_FALLS, LEAST_LOUDEST)
        if self._has_noise:
            noise = tones if self._noise is None else self._noise
            self._noise = np.where(tones < noise, noise + (tones - noise) * NOISE_FALLS, noise + NOISE_RISES)
            lowest = self._noise + ABOVE_NOISE
        else:
            lowest = np.full(BANDS, self._loudest - RANGE_OF_OWN_VOICE)
        shares = (tones - lowest) / np.maximum(self._loudest - lowest, LEAST_RANGE)
        return tuple(int(share) for share in np.clip(np.round(shares * 100), 0, 100))

    def _decibels(self, samples: np.ndarray) -> np.ndarray:
        if len(samples) != self._length:
            self._prepare(len(samples))
        # What stands still, as with a cheap microphone, is no tone.
        moving = (samples - samples.mean()) / FULL
        power = np.square(np.abs(np.fft.rfft(moving * self._window))) * self._scale
        return np.maximum(10 * np.log10(self._shares @ power + 1e-16) + self._more, SILENT)

    def _prepare(self, length: int) -> None:
        self._length = length
        self._window = np.hanning(length)
        self._scale = 4 / np.sum(self._window) ** 2
        hertz = np.fft.rfftfreq(length, 1 / self._rate)
        edges = np.geomspace(DEEPEST, SHARPEST, BANDS + 1)
        first = np.searchsorted(hertz, edges[:-1])
        # The deepest bands are narrower than what so short a piece can tell apart.
        last = np.maximum(np.searchsorted(hertz, edges[1:]), first + 1)
        self._shares = np.zeros((BANDS, len(hertz)))
        for band, (begin, end) in enumerate(zip(first, last, strict=True)):
            self._shares[band, begin:end] = 1
        self._more = MORE_PER_OCTAVE * np.log2(edges[:-1] / DEEPEST)


class LevelMeter:
    """Sends a sound only when it is a new one, and not too often. Belongs to one thread."""

    def __init__(self, send: Callable[[Sound], None]) -> None:
        self._send = send
        self._last = SILENCE
        self._sent_at = 0.0

    def show(self, sound: Sound) -> None:
        now = time.monotonic()
        if sound != self._last and now - self._sent_at >= 1 / MOST_PER_SECOND:
            self._last, self._sent_at = sound, now
            self._send(sound)

    def rest(self) -> None:
        """Nothing is heard any more."""
        if self._last != SILENCE:
            self._last = SILENCE
            self._send(SILENCE)
