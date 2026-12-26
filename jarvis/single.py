"""One Jarvis at a time for each data folder. A second start shows the window of the first."""

from __future__ import annotations

import ctypes
import hashlib
import os
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from typing import TYPE_CHECKING, Literal

from jarvis import log

if TYPE_CHECKING:
    from pathlib import Path

# The first one has five seconds to answer. It is asked again and again, because it may just be closing. In the pauses
# nothing is held, so that of two who are waiting, one can see that the first one has gone.
ASKS = 17
ANSWER_SECONDS = 0.1
PAUSE_SECONDS = 0.2
ALREADY_EXISTS = 183
ANY_PROCESS = 0xFFFFFFFF
SIGNALLED = 0
FOREVER = 0xFFFFFFFF


def _kernel() -> ctypes.WinDLL:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateEventW.restype = wintypes.HANDLE
    kernel.SetEvent.argtypes = [wintypes.HANDLE]
    kernel.ResetEvent.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.WaitForMultipleObjects.argtypes = [
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    kernel.WaitForMultipleObjects.restype = wintypes.DWORD
    return kernel


class SingleInstance:
    def __init__(self, root: Path) -> None:
        folder = os.path.abspath(root).lower()
        self._name = f"Local\\Jarvis-{hashlib.sha256(folder.encode()).hexdigest()[:16]}"
        self._kernel = _kernel()
        self._handles: dict[str, int] = {}
        self._thread: threading.Thread | None = None
        self._fn: Callable[[], bool | None] = lambda: None
        self.was_asked = False

    def acquire(self) -> Literal["first", "shown", "stuck"]:
        """Becomes the first one, or asks the first one to show itself."""
        for ask in range(ASKS):
            if self._create():
                return "first"
            if not ask:
                # It may be left from an answer that came too late for somebody else.
                self._kernel.ResetEvent(self._handles["shown"])
            ctypes.WinDLL("user32").AllowSetForegroundWindow(wintypes.DWORD(ANY_PROCESS))
            self._kernel.SetEvent(self._handles["show"])
            answered = self._kernel.WaitForSingleObject(self._handles["shown"], round(ANSWER_SECONDS * 1000)) == SIGNALLED
            self._close()
            if answered:
                return "shown"
            time.sleep(PAUSE_SECONDS)
        return "stuck"

    def on_second_launch(self, fn: Callable[[], bool | None]) -> None:
        """Runs fn, in a thread of its own, whenever Jarvis is started again. If it returns False, there is no answer."""
        self._fn = fn
        if not self._thread:
            self._handles["quit"] = self._kernel.CreateEventW(None, True, False, None)
            self._thread = threading.Thread(target=self._wait, name="second-launch", daemon=True)
            self._thread.start()

    def release(self) -> None:
        if self._thread:
            self._kernel.SetEvent(self._handles["quit"])
            self._thread.join(1)
            self._thread = None
        self._close()

    def _create(self) -> bool:
        """Opens both events and says whether they are new."""
        self._handles["show"] = self._kernel.CreateEventW(None, False, False, f"{self._name}-show")
        is_new = ctypes.get_last_error() != ALREADY_EXISTS
        self._handles["shown"] = self._kernel.CreateEventW(None, False, False, f"{self._name}-shown")
        return is_new

    def _wait(self) -> None:
        handles = (wintypes.HANDLE * 2)(self._handles["show"], self._handles["quit"])
        while self._kernel.WaitForMultipleObjects(2, handles, False, FOREVER) == SIGNALLED:
            self.was_asked = True
            answers: bool | None = True
            try:
                answers = self._fn()
            except Exception:
                log.error("second-launch")
            if answers is not False:
                self._kernel.SetEvent(self._handles["shown"])

    def _close(self) -> None:
        for handle in self._handles.values():
            self._kernel.CloseHandle(handle)
        self._handles.clear()
