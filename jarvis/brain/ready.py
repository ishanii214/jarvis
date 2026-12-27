"""Keeps Claude ready, so that its answers can begin at once.

Two things would take time before the first one. A connection has to be opened, and Claude has to read the instructions
and the tools, but it keeps those at hand for an hour after it has used them last. So both are done before the owner asks
for something: when Jarvis starts, when the owner calls it, and before the hour is over, as long as they are still there.
"""

from __future__ import annotations

import threading
import time
from dataclasses import replace
from typing import TYPE_CHECKING

from jarvis import log
from jarvis.brain.mind import CallFailed
from jarvis.cancel import Cancelled, CancelToken

if TYPE_CHECKING:
    from collections.abc import Callable

    from jarvis.brain.cost import Meter
    from jarvis.brain.mind import Mind, Request

# An open connection was still good after five and a half minutes.
CONNECTION_LASTS = 280.0
READ_AGAIN_AFTER = 50 * 60.0
# Without a word from the owner for that long, nothing is read again just in case.
OWNER_IS_AWAY = 2 * 3600.0
LONG_AGO = float("-inf")


class Ready:
    """Its thread `ready` does the work. Whatever goes wrong there is only written down: the request itself will tell."""

    def __init__(
        self, beginning: Callable[[], Request | None], meter: Meter, clock: Callable[[], float] = time.monotonic
    ) -> None:
        """beginning: what the next request will begin with. None: nothing can be asked yet."""
        self._beginning = beginning
        self._meter = meter
        self._clock = clock
        self._changed = threading.Condition()
        self._client: Mind | None = None
        self._token = CancelToken()
        self._is_stopping = False
        self._is_wanted = False
        # When the connection was used last, and what Claude has read, and when
        self._connected_at = LONG_AGO
        self._read_at = LONG_AGO
        self._read: Request | None = None
        self._owner_was_there = LONG_AGO
        self.threads = (threading.Thread(target=self._run, name="ready", daemon=True),)

    def start(self) -> None:
        self.threads[0].start()

    def stop(self) -> None:
        with self._changed:
            self._is_stopping = True
            self._changed.notify_all()
        self._token.cancel()

    def set_client(self, client: Mind | None) -> None:
        with self._changed:
            self._client = client
            self._connected_at = self._read_at = LONG_AGO
        self.expect()

    def expect(self) -> None:
        """The owner has called Jarvis or begins to type, so a request will follow in a moment."""
        with self._changed:
            self._owner_was_there = self._clock()
            self._is_wanted = True
            self._changed.notify_all()

    def is_asked(self, request: Request) -> None:
        """A request goes out. It does all of this by itself."""
        with self._changed:
            self._read, self._read_at = _front_of(request), self._clock()
            self._connected_at = self._owner_was_there = self._read_at
            self._changed.notify_all()

    def was_cut_off(self) -> None:
        """A request has been stopped, and its connection is gone with it."""
        with self._changed:
            self._connected_at = LONG_AGO
            self._is_wanted = True
            self._changed.notify_all()

    def failed(self) -> None:
        """A request has failed, so nobody knows what Claude still has at hand."""
        with self._changed:
            self._connected_at = self._read_at = LONG_AGO

    # The thread `ready`

    def _run(self) -> None:
        while self._wait_until_wanted():
            try:
                self._get_ready()
            except Cancelled:
                return
            except CallFailed as problem:
                self.failed()
                log.event("ready", failed=problem.code)
            except Exception:
                self.failed()
                log.error("ready")

    def _wait_until_wanted(self) -> bool:
        with self._changed:
            while not self._is_stopping:
                if self._is_wanted and self._client:
                    self._is_wanted = False
                    return True
                left = self._seconds_left()
                if left is not None and left <= 0:
                    return True
                self._changed.wait(left)
        return False

    def _seconds_left(self) -> float | None:
        """Until Claude has to read it all again. None: that isn't worth it at the moment."""
        next_time = self._read_at + READ_AGAIN_AFTER
        if not self._client or self._read_at == LONG_AGO or next_time - self._owner_was_there > OWNER_IS_AWAY:
            return None
        return next_time - self._clock()

    def _get_ready(self) -> None:
        request = self._beginning()
        with self._changed:
            client, now = self._client, self._clock()
            front = _front_of(request) if request else None
            has_read = front == self._read and now - self._read_at < READ_AGAIN_AFTER
            is_connected = now - self._connected_at < CONNECTION_LASTS
        if not client or not front or (has_read and is_connected):
            return
        began = time.monotonic()
        if has_read:
            client.check_model(front.model, self._token)
        else:
            reply = client.prepare(front, self._token)
            self._meter.add(reply)
        with self._changed:
            self._connected_at = self._clock()
            if not has_read:
                self._read, self._read_at = front, self._connected_at
        log.event("ready", read=not has_read, seconds=time.monotonic() - began)


def _front_of(request: Request) -> Request:
    """What stands in front of the messages, which is the same in every request of a conversation."""
    return replace(request, messages=[], container=None)
