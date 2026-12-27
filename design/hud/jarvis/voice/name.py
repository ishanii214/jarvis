"""The name alone, without a "hey" in front of it.

"Hey Jarvis" is long enough for the small model that listens all the time. The name alone is short, so Whisper listens to
the first moment of whatever somebody says after a pause. All of this happens on this PC, before anything is shown and
before any sound leaves it.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

import numpy as np

from jarvis import log

if TYPE_CHECKING:
    from collections.abc import Callable

    from faster_whisper import WhisperModel

# Whisper gets its usual 30 seconds, in steps of 10 ms, and most of them are empty. With less it hears next to nothing.
LENGTH = 3000
RATE = 16000

# Pieces of 20 ms. What somebody said before a pause doesn't belong to the call.
PIECE = RATE // 50
PAUSE = 10
NAME_IS_WITHIN = 30
QUIET = 0.1


def how_probable(whisper: WhisperModel, sound: np.ndarray, *beginnings: str) -> list[list[float]]:
    """How probable each word of these is, if what is said in the sound begins with them. sound: 16 kHz, 16 bits."""
    import ctranslate2

    tokenizer = whisper.hf_tokenizer
    start = [tokenizer.token_to_id("<|startoftranscript|>")]
    found = whisper.feature_extractor(sound.astype(np.float32) / 32768)[:, :LENGTH]
    whole = np.zeros((1, len(found), LENGTH), np.float32)
    whole[0, :, : found.shape[1]] = found
    heard = whisper.model.encode(ctranslate2.StorageView.from_array(whole))
    words = [tokenizer.encode(text, add_special_tokens=False).ids for text in beginnings]
    return [list(whisper.model.align(heard, start, [each], LENGTH)[0].text_token_probs) for each in words]


def begins_with_name(whisper: WhisperModel, sound: np.ndarray) -> float:
    """How probable the name is as the first word. For "Travis", "service" and "Charles" that is below 0.001."""
    [[name]] = how_probable(whisper, sound, " Jarvis")
    return name


class NameLook:
    """One such question, on a thread of its own: it can take a second, and meanwhile "Hey Jarvis" has to be heard."""

    def __init__(self, ask: Callable[[np.ndarray], float], sound: np.ndarray) -> None:
        self.answer: float | None = None
        self._thread = threading.Thread(target=self._run, args=(ask, sound), name="name", daemon=True)
        self._thread.start()

    def _run(self, ask: Callable[[np.ndarray], float], sound: np.ndarray) -> None:
        try:
            self.answer = ask(sound)
        except Exception:
            log.error("voice-name")
            self.answer = 0.0

    def wait(self, seconds: float) -> None:
        self._thread.join(seconds)


def after_pause(sound: np.ndarray) -> np.ndarray:
    """What came after the last pause in front of the name."""
    count = len(sound) // PIECE
    pieces = sound[len(sound) - count * PIECE :].astype(np.float32).reshape(count, PIECE)
    levels = np.sqrt(np.mean(pieces**2, axis=1))
    is_quiet = levels < QUIET * levels[-NAME_IS_WITHIN:].max()
    run = 0
    for at in range(count - 1, -1, -1):
        run = run + 1 if is_quiet[at] else 0
        if run == PAUSE and is_loud_behind(is_quiet, at + PAUSE):
            return pieces[at + PAUSE - 1 :].reshape(-1).astype(np.int16)
    return sound


def is_loud_behind(is_quiet: np.ndarray, at: int) -> bool:
    """Whether the name can be there: behind the last pause it takes a quarter of a second at least."""
    return np.count_nonzero(~is_quiet[at:]) >= PAUSE + 2
