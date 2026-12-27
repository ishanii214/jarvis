"""Hears ahead of time: the recording goes to ElevenLabs while the owner is still speaking.

A short pause ends it. While Jarvis waits to see whether that was all, the words come back already, and they also tell
whether the owner may have finished. If they go on, another recording begins, with everything from the start. What comes
back of the first one doesn't count then.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from jarvis.cancel import Cancelled, CancelToken

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    import numpy as np

    from jarvis.voice.elevenlabs import Recording


class Ahead:
    """What was said in one window. Belongs to the thread that listens."""

    def __init__(self, record: Callable[[CancelToken], Recording | None]) -> None:
        self.token = CancelToken()
        self._record = record
        self._recording: Recording | None = None
        self._sent = 0
        self._is_paused = False

    def take(self, frames: Sequence[np.ndarray], goes_on: bool) -> None:
        """frames: everything so far. goes_on: somebody speaks in the last one."""
        if self._is_paused and not goes_on:
            return
        if self._is_paused or not self._recording:
            self.forget()
            try:
                self._recording = self._record(self.token)
            except Cancelled:
                return
        if self._recording:
            for frame in frames[self._sent :]:
                self._recording.add(frame)
            self._sent = len(frames)

    def pause(self) -> None:
        """Perhaps the owner has finished."""
        if self._recording:
            self._recording.finish()
            self._is_paused = True

    @property
    def text(self) -> str | None:
        """What was said until the pause. None: that isn't known yet."""
        return self._recording.text if self._recording and self._is_paused else None

    def whole(self) -> Recording | None:
        """The recording with all that was said. The owner has finished now."""
        self.pause()
        return self._recording

    def forget(self) -> None:
        if self._recording:
            self._recording.forget()
        self._recording, self._sent, self._is_paused = None, 0, False
