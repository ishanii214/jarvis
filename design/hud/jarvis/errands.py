"""Small jobs that would hold up whoever asks for them, such as saving a switch or opening a page in the browser."""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable

from jarvis import log


class Errands:
    """Does one job after the other in a thread of its own, and those that wait before it ends."""

    def __init__(self) -> None:
        self._jobs: queue.SimpleQueue[Callable[[], None] | None] = queue.SimpleQueue()
        self.threads = (threading.Thread(target=self._run, name="errands", daemon=True),)

    def start(self) -> None:
        self.threads[0].start()

    def do(self, job: Callable[[], None]) -> None:
        self._jobs.put(job)

    def stop(self) -> None:
        self._jobs.put(None)

    def _run(self) -> None:
        while job := self._jobs.get():
            try:
                job()
            except Exception:
                log.error("errands")
