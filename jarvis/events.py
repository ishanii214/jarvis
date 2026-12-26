"""The bus that carries what happens to whoever shows it."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from typing import Any, Generic, TypeVar

from jarvis import log

Event = dict[str, Any]
T = TypeVar("T")


class Bus:
    """Passes every event to every subscriber, on the thread of the caller. Subscribers only queue."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: tuple[Callable[[Event], None], ...] = ()

    def subscribe(self, fn: Callable[[Event], None]) -> Callable[[], None]:
        with self._lock:
            self._subscribers = (*self._subscribers, fn)

        def unsubscribe() -> None:
            with self._lock:
                self._subscribers = tuple(known for known in self._subscribers if known is not fn)

        return unsubscribe

    def emit(self, event: Event) -> None:
        for fn in self._subscribers:
            try:
                fn(event)
            except Exception:
                log.error("events")


class Changes(Generic[T]):
    """Passes on a value whenever it is a new one, and in the right order, whichever threads it comes from."""

    def __init__(self, send: Callable[[T], None], known: T | None = None) -> None:
        self._send = send
        self.last = known
        self._lock = threading.Lock()
        self._waiting: deque[T] = deque()
        self._sending = False

    def update(self, find_out: Callable[[], T]) -> None:
        """Looks at the value. Threads that come while one is sending leave theirs to it, so the newest goes last."""
        with self._lock:
            now = find_out()
            if now != self.last:
                self.last = now
                self._waiting.append(now)
            if self._sending:
                return
            self._sending = True
        while True:
            with self._lock:
                if not self._waiting:
                    self._sending = False
                    return
                value = self._waiting.popleft()
            try:
                self._send(value)
            except Exception:
                log.error("changes")
