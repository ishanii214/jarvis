"""The name alone, without a "hey" in front of it.

"Hey Jarvis" is long enough for the small model that listens all the time. The name alone is short, and in ordinary talk
a lot sounds like it for a moment. So a second small model only says where it may have been, and Whisper takes another
look at that second. All of this happens on this PC, before anything is shown and before any sound leaves it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

import numpy as np

from jarvis.voice.text import place_of_name

if TYPE_CHECKING:
    from faster_whisper import WhisperModel

# "called": somebody talks to Jarvis. "mentioned": the name stands behind other words. "": it wasn't the name.
Finding = Literal["called", "mentioned", ""]

RATE = 16000
# Whisper gets two seconds, in steps of 10 ms. That takes a tenth of the time that its usual 30 seconds take.
LENGTH = 200
MOST_WORD_PARTS = 12
# How probable the name is as the first word. In sentences with "service", "Travis" or "jar of" it stays below 0.001.
LEAST_PROBABLE = 0.05

# Pieces of 20 ms. What somebody said before a pause doesn't belong to the call.
PIECE = RATE // 50
PAUSE = 10
NAME_IS_WITHIN = 30
QUIET = 0.1


class SecondLook:
    def __init__(self, whisper: WhisperModel) -> None:
        tokenizer = whisper.hf_tokenizer
        self._whisper = whisper
        self._start = tokenizer.token_to_id("<|startoftranscript|>")
        self._without_times = tokenizer.token_to_id("<|notimestamps|>")
        self._name = tokenizer.encode(" Jarvis", add_special_tokens=False).ids

    def __call__(self, sound: np.ndarray) -> Finding:
        """sound: 16 kHz, 16 bits, and the name is at its end."""
        model = self._whisper.model
        heard = model.encode(self._features(after_pause(sound)))
        [name] = model.align(heard, [self._start], [self._name], LENGTH)
        if min(name.text_token_probs) >= LEAST_PROBABLE:
            return "called"
        prompt = [self._start, self._without_times]
        [said] = model.generate(heard, [prompt], beam_size=1, max_length=len(prompt) + MOST_WORD_PARTS)
        return place_of_name(self._whisper.hf_tokenizer.decode(said.sequences_ids[0]))

    def _features(self, sound: np.ndarray) -> object:
        import ctranslate2

        found = self._whisper.feature_extractor(sound.astype(np.float32) / 32768)[:, :LENGTH]
        whole = np.zeros((1, len(found), LENGTH), np.float32)
        whole[0, :, : found.shape[1]] = found
        return ctranslate2.StorageView.from_array(whole)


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
