"""What the calls to the model have cost since Jarvis started."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from jarvis.brain.mind import Reply


class Meter:
    def __init__(self) -> None:
        self.total = 0.0
        self._lock = threading.Lock()

    def add(self, reply: Reply) -> None:
        with self._lock:
            self.total += reply.dollars
