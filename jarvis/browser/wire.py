"""The line to a page: the DevTools protocol, whoever carries it.

In the program that is the WebView2 control of Jarvis's own window, and in the tests an Edge without a window.
"""

from __future__ import annotations

import queue
from collections.abc import Callable
from typing import Any, Protocol

# On a PC that is short of memory, a page that has rested may take seconds to answer.
ANSWER_SECONDS = 20.0

# What an event says, and the session it comes from
Heard = Callable[[dict[str, Any], str], None]


class WireProblem(Exception):
    """kind: "gone" when the page or the window isn't there any more, "late" without an answer in time, or "refused"."""

    def __init__(self, kind: str, text: str = "") -> None:
        super().__init__(f"{kind}: {text}" if text else kind)
        self.kind = kind


class Sent:
    """A call under way. Its answer comes from another thread."""

    def __init__(self, method: str) -> None:
        self._method = method
        self._answers: queue.SimpleQueue[dict[str, Any] | WireProblem] = queue.SimpleQueue()

    def answer(self, value: dict[str, Any] | WireProblem) -> None:
        self._answers.put(value)

    def wait(self, seconds: float = ANSWER_SECONDS) -> dict[str, Any]:
        """Raises WireProblem. After "late" one may wait again."""
        try:
            value = self._answers.get(timeout=max(seconds, 0.0))
        except queue.Empty:
            raise WireProblem("late", self._method) from None
        if isinstance(value, WireProblem):
            raise value
        return value


class Wire(Protocol):
    def send(self, method: str, params: dict[str, Any], session: str = "") -> Sent:
        """Begins a call. session: that of a page inside the page which has a process of its own."""
        ...

    def listen(self, event: str, heard: Heard) -> None:
        """heard is called on the wire's own thread, so it has to be quick."""
        ...
