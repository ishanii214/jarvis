"""Whether the owner has called Jarvis while it was speaking.

Its own voice covers part of theirs, and then the small model that listens all the time is often only half sure of the
name. Whisper knows better: in what is left of Jarvis's own voice it never finds a "Hey". All of this happens on this PC.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from jarvis.voice.name import after_pause

if TYPE_CHECKING:
    from faster_whisper import WhisperModel

# Whisper gets its usual 30 seconds, in steps of 10 ms, and most of them are empty. With less it hears next to nothing.
LENGTH = 3000
# How probable "Hey" has to be as the first word, or "Jarvis" behind it. A name that is half covered often comes out as
# "Hey John", so either is enough. In 52 minutes of its own voice they stayed below 0.004 and 0.00003.
LEAST_HEY = 0.03
LEAST_NAME = 0.0005


def is_call(whisper: WhisperModel, sound: np.ndarray) -> bool:
    """sound: the last two seconds, 16 kHz, 16 bits."""
    import ctranslate2

    tokenizer = whisper.hf_tokenizer
    words = tokenizer.encode(" Hey Jarvis", add_special_tokens=False).ids
    found = whisper.feature_extractor(after_pause(sound).astype(np.float32) / 32768)[:, :LENGTH]
    whole = np.zeros((1, len(found), LENGTH), np.float32)
    whole[0, :, : found.shape[1]] = found
    heard = whisper.model.encode(ctranslate2.StorageView.from_array(whole))
    [match] = whisper.model.align(heard, [tokenizer.token_to_id("<|startoftranscript|>")], [words], LENGTH)
    hey, name = match.text_token_probs
    return hey >= LEAST_HEY or name >= LEAST_NAME
