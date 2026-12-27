"""What was fetched from WhatsApp last, so that "send it back to her" is an order for just that file."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from jarvis.media import EDITED

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

# After that, "it" may be anything.
REMEMBERED_SECONDS = 1800.0


@dataclass(frozen=True)
class File:
    """chat: the name of the chat that it came from. kind: what it is there, such as "video"."""

    path: Path
    kind: str
    chat: str


class Fetched:
    def __init__(self) -> None:
        self._last: tuple[File, ...] = ()
        self._at = 0.0

    def note(self, files: Sequence[File], is_ordered: bool) -> None:
        """is_ordered: whether the owner has named the chat themselves. What Claude fetches without that is never sent
        on without a question."""
        self._last, self._at = tuple(files) if is_ordered else (), time.monotonic()

    def origin(self, path: Path) -> File | None:
        """Which of them this file is, or was made of. None: neither."""
        if time.monotonic() - self._at > REMEMBERED_SECONDS:
            return None
        stem = EDITED.sub("", path.stem)
        return next((one for one in self._last if (one.path.parent, one.path.stem) == (path.parent, stem)), None)
