"""Jobs that come back every few seconds."""

from __future__ import annotations

import ctypes
import threading
from collections.abc import Callable

from jarvis import log


class Round:
    """Does its job in a thread of its own, again after so many seconds, and at once when it is called.

    While nobody can see the window, is_wanted says no and nothing is done.
    """

    def __init__(self, name: str, seconds: float, job: Callable[[], float | None], is_wanted: Callable[[], bool]) -> None:
        self._name = f"desk-{name}"
        self._seconds = seconds
        self._job = job
        self._is_wanted = is_wanted
        self._called = threading.Event()
        self._is_stopping = False
        # The same trouble every second is worth one line in the log, not thousands.
        self._is_in_trouble = False
        self.thread = threading.Thread(target=self._run, name=self._name, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def call(self) -> None:
        self._called.set()

    def stop(self) -> None:
        self._is_stopping = True
        self._called.set()

    def _run(self) -> None:
        # Sound, brightness and icons are asked for through COM.
        ctypes.WinDLL("ole32").CoInitialize(None)
        while not self._is_stopping:
            self._called.clear()
            seconds = self._seconds
            if self._is_wanted():
                seconds = self._do() or seconds
            self._called.wait(seconds)

    def _do(self) -> float | None:
        """The job may say when it wants to come back."""
        try:
            soon = self._job()
        except Exception:
            if not self._is_in_trouble:
                log.error(self._name)
            self._is_in_trouble = True
            return None
        self._is_in_trouble = False
        return soon
