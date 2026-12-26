"""Stopping work that is under way."""

from __future__ import annotations

import ctypes
import queue
import threading
from collections.abc import Callable
from typing import TypeVar

from jarvis import log

T = TypeVar("T")


class Cancelled(Exception):
    """The owner stopped the request this work belongs to."""


class CancelToken:
    """Says once, to everyone who asks or has registered, that a request has been stopped."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._callbacks: dict[object, Callable[[], None]] = {}

    @property
    def is_set(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        with self._lock:
            self._event.set()
            callbacks = list(self._callbacks.values())
            self._callbacks.clear()
        for fn in callbacks:
            _run_guarded(fn)

    def check(self) -> None:
        if self.is_set:
            raise Cancelled

    def wait(self, seconds: float) -> bool:
        """Returns True as soon as it is cancelled, or False when the time is over."""
        return self._event.wait(seconds)

    def on_cancel(self, fn: Callable[[], None]) -> Callable[[], None]:
        """Runs fn when this is cancelled, at once if it already is. Returns a function that unregisters fn."""
        key = object()
        with self._lock:
            waiting = not self._event.is_set()
            if waiting:
                self._callbacks[key] = fn
        if not waiting:
            _run_guarded(fn)

        def unregister() -> None:
            with self._lock:
                self._callbacks.pop(key, None)

        return unregister


def run_blocking(fn: Callable[[], T], token: CancelToken, name: str) -> T:
    """Runs fn in a thread of its own and returns its result, or raises Cancelled the moment the token is cancelled.

    An abandoned thread finishes on its own. The thread is ready for COM, which sound and brightness need.
    """
    token.check()
    outcomes: queue.SimpleQueue[tuple[str, object]] = queue.SimpleQueue()

    def work() -> None:
        ole32 = ctypes.WinDLL("ole32")
        com_ready = ole32.CoInitialize(None) >= 0
        try:
            outcomes.put(("result", fn()))
        except BaseException as problem:
            if token.is_set and not isinstance(problem, Cancelled):
                log.error(name)
            outcomes.put(("raised", problem))
        finally:
            if com_ready:
                ole32.CoUninitialize()

    unregister = token.on_cancel(lambda: outcomes.put(("cancelled", None)))
    threading.Thread(target=work, name=name, daemon=True).start()
    try:
        kind, value = outcomes.get()
    finally:
        unregister()
    if kind == "result":
        return value
    if kind == "raised":
        raise value
    raise Cancelled


def _run_guarded(fn: Callable[[], None]) -> None:
    try:
        fn()
    except Exception:
        log.error("cancel")
