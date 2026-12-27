"""The calls to Claude for one site. They run beside the conversation: with a connection of their own, so that a stop
in the conversation doesn't break them off, and several at once."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from jarvis import log
from jarvis.brain.mind import STAYS, BlockStart, CallFailed, Item, Request, TextDelta
from jarvis.brain.problems import problem_from
from jarvis.errors import ToolFailed
from jarvis.sites import prompts

if TYPE_CHECKING:
    from jarvis.brain.cost import Meter
    from jarvis.brain.mind import Mind, Reply
    from jarvis.cancel import CancelToken

MOST_TOKENS = 32_000
# A long search on the web comes in several answers.
MOST_PAUSES = 4
# What passes by itself, and how long to wait for it.
PASSES = {"rate_limit": (8, 20, 45), "overloaded": (4, 12, 30), "server": (2, 8), "cut_off": (1, 5), "timeout": (1,)}


@dataclass(frozen=True)
class Mode:
    """How Claude is called at the moment, as the owner has chosen it."""

    model: str
    plain: bool = False


class Crew:
    def __init__(self, mind: Mind, mode: Callable[[], Mode], meter: Meter, token: CancelToken) -> None:
        self._mind = mind
        self._mode = mode
        self._meter = meter
        self._token = token
        self._lock = threading.Lock()
        self.dollars = 0.0

    def with_token(self, token: CancelToken) -> Crew:
        """The same, for work that can be stopped alone."""
        return Crew(self._mind, self._mode, self._meter, token)

    def ask(
        self,
        blocks: list[dict[str, Any]],
        effort: str,
        on_text: Callable[[str], None] | None = None,
        on_start: Callable[[], None] | None = None,
        web: bool = False,
    ) -> str:
        """One request, and the text that came back. on_text gets all of the text so far, again and again. on_start
        runs when the answer begins, which is when others can use the same beginning from the cache."""
        messages = [{"role": "user", "content": blocks}]
        for _ in range(MOST_PAUSES):
            reply = self._reply(messages, effort, on_text, on_start, web)
            if reply.stop_reason != "pause_turn":
                break
            messages.append({"role": "assistant", "content": reply.content})
        # After a search on the web, the text comes in several blocks.
        return "".join(block["text"] for block in reply.content if block["type"] == "text")

    def _reply(
        self,
        messages: list[dict[str, Any]],
        effort: str,
        on_text: Callable[[str], None] | None,
        on_start: Callable[[], None] | None,
        web: bool,
    ) -> Reply:
        """The answer to one request. What passes by itself is waited for."""
        mode = self._mode()
        request = Request(
            model=mode.model,
            effort=effort,
            system=prompts.BUILDER_PROMPT,
            messages=messages,
            most_tokens=MOST_TOKENS,
            web=web,
            plain=mode.plain,
        )
        waits: list[int] = []
        while True:
            text: list[str] = []

            def on_item(item: Item, text: list[str] = text) -> None:
                if isinstance(item, BlockStart) and on_start:
                    on_start()
                elif isinstance(item, TextDelta):
                    text.append(item.text)
                    if on_text:
                        on_text("".join(text))

            try:
                reply = self._mind.call(request, self._token, on_item)
            except CallFailed as failed:
                pauses = PASSES.get(failed.code, ())
                if len(waits) >= len(pauses):
                    raise ToolFailed(problem_from(failed, first_call=False, model=mode.model).text) from failed
                waits.append(pauses[len(waits)])
                log.event("site", waits=waits[-1], because=failed.code)
                self._token.wait(waits[-1])
                self._token.check()
                continue
            self._meter.add(reply)
            with self._lock:
                self.dollars += reply.dollars
            if reply.stop_reason == "refusal":
                raise ToolFailed("Claude's safety check stopped this, so this website can't be built.")
            return reply


def said(text: str, stays: bool = False) -> dict[str, Any]:
    """A block of a message. stays: everything up to here is the same in the next requests."""
    block: dict[str, Any] = {"type": "text", "text": text}
    return block | {STAYS: True} if stays else block


def shown(jpeg: bytes) -> dict[str, Any]:
    import base64

    data = base64.b64encode(jpeg).decode()
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data}}


class Throttle:
    """Lets something through at most so often."""

    def __init__(self, seconds: float) -> None:
        self._seconds = seconds
        self._last = 0.0

    def is_due(self) -> bool:
        now = time.monotonic()
        if now - self._last < self._seconds:
            return False
        self._last = now
        return True
