"""Whether the owner has called Jarvis while it was speaking.

Its own voice covers part of theirs, and then the small model that listens all the time is often only half sure of the
name. Whisper knows better: in what is left of Jarvis's own voice it hardly ever finds a "Hey". All of this happens on
this PC.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from jarvis.voice.name import after_pause, how_probable

if TYPE_CHECKING:
    import numpy as np
    from faster_whisper import WhisperModel

# How probable "Hey" has to be as the first word, or "Jarvis" behind it or without it. A name that is half covered often
# comes out as "Hey John", so one of them is enough. In 52 minutes of its own voice they stayed below 0.004, 0.00003 and
# 0.000002.
LEAST_HEY = 0.03
LEAST_NAME = 0.0005


def is_call(whisper: WhisperModel, sound: np.ndarray) -> bool:
    """sound: the last two seconds, 16 kHz, 16 bits."""
    [hey, name], [alone] = how_probable(whisper, after_pause(sound), " Hey Jarvis", " Jarvis")
    return hey >= LEAST_HEY or name >= LEAST_NAME or alone >= LEAST_NAME
