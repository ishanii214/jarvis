"""Keeps the sound of what Jarvis says by itself again and again, such as "Right away, sir."

The first time it comes from ElevenLabs. From then on it is there at once, and costs nothing. Only fixed lines are kept,
never a word of a conversation.
"""

from __future__ import annotations

import hashlib
import threading
import wave
from typing import TYPE_CHECKING

import numpy as np

from jarvis import log
from jarvis.voice.devices import SPOKEN_RATE

if TYPE_CHECKING:
    from collections.abc import Collection
    from pathlib import Path

# What is quieter than this, at the beginning, is only a wait.
SILENCE = 150
LEAD_IN = SPOKEN_RATE // 100


class Shelf:
    """Can be used from any thread."""

    def __init__(self, folder: Path, texts: Collection[str]) -> None:
        self._folder = folder
        self._texts = frozenset(texts)
        self._sounds: dict[str, np.ndarray] = {}
        self._lock = threading.Lock()

    def is_for(self, text: str) -> bool:
        return text in self._texts

    def get(self, voice: str, text: str) -> np.ndarray | None:
        name = _name_of(voice, text)
        with self._lock:
            if name not in self._sounds and (sound := self._read(name)) is not None:
                self._sounds[name] = sound
            return self._sounds.get(name)

    def put(self, voice: str, text: str, sound: np.ndarray) -> None:
        loud = np.flatnonzero(np.abs(sound.astype(np.int32)) > SILENCE)
        if not len(loud):
            return
        sound = sound[max(0, loud[0] - LEAD_IN) :]
        name = _name_of(voice, text)
        with self._lock:
            self._sounds[name] = sound
            try:
                self._folder.mkdir(parents=True, exist_ok=True)
                part = self._folder / f"{name}.part"
                with wave.open(str(part), "wb") as file:
                    file.setparams((1, 2, SPOKEN_RATE, 0, "NONE", "not compressed"))
                    file.writeframes(sound.astype("<i2").tobytes())
                part.replace(self._folder / f"{name}.wav")
            except OSError:
                log.error("shelf")

    def _read(self, name: str) -> np.ndarray | None:
        try:
            with wave.open(str(self._folder / f"{name}.wav")) as file:
                if (file.getnchannels(), file.getsampwidth(), file.getframerate()) != (1, 2, SPOKEN_RATE):
                    return None
                return np.frombuffer(file.readframes(file.getnframes()), "<i2").astype(np.int16)
        except (OSError, EOFError, wave.Error):
            return None


def _name_of(voice: str, text: str) -> str:
    return hashlib.sha256(f"{voice}\n{text}".encode()).hexdigest()[:32]
