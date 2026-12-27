"""The owner during a task in another app: what they see of it, and what they are asked."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from jarvis.safety.approvals import visible
from jarvis.safety.levels import Level

if TYPE_CHECKING:
    from jarvis.events import Event
    from jarvis.hands.link import Doing
    from jarvis.safety.approvals import Card
    from jarvis.safety.levels import Ruling
    from jarvis.tools.registry import Services

LONGEST_STRIP = 80
LONGEST_DETAIL = 200

LOOKING = "looking"
ASKS = "Jarvis needs your OK."
# In place of an answer, when the owner has asked for just that themselves.
ORDERED = "ordered"
DOING = {
    "in use": "waiting until you have finished there",
    "waiting": "waiting until you stop typing",
    "typing": "typing. Please leave keyboard and mouse alone.",
}
WAITS_FOR_THEM = {"in use", "waiting"}


class Stopwatch:
    """How long the work has taken, without the time spent waiting for the owner."""

    def __init__(self) -> None:
        self._started = time.monotonic()
        self._waited = 0.0
        self._waits_since: float | None = None

    @property
    def seconds(self) -> float:
        now = time.monotonic() if self._waits_since is None else self._waits_since
        return now - self._started - self._waited

    def pause(self) -> None:
        if self._waits_since is None:
            self._waits_since = time.monotonic()

    def go_on(self) -> None:
        if self._waits_since is not None:
            self._waited += time.monotonic() - self._waits_since
        self._waits_since = None


class Owner:
    """The strip at the top of the screen, the activity list, and the cards."""

    def __init__(self, services: Services) -> None:
        self._s = services
        self._app, self._window = "", 0
        self._strip: Event = {}
        self._step: Event = {}
        self._step_since = 0.0
        self.watch = Stopwatch()

    def go_to(self, app: str, window: int) -> None:
        """From now on the strip names this app and marks this window."""
        self._app, self._window = app, window

    def see(self, doing: str) -> None:
        self._put_on_strip(f"Jarvis in {self._app}: {doing}")

    def hear(self, doing: Doing) -> None:
        """What the helper says while a step takes long, again and again."""
        if doing in WAITS_FOR_THEM:
            self.watch.pause()
        else:
            self.watch.go_on()
        if doing:
            self.see(DOING[doing])

    def ask(self, card: Card, ruling: Ruling) -> str:
        """Returns when the owner has agreed, or at once if they have ordered it. Raises Declined for any other answer."""
        if ruling.level == Level.ALLOW or self._s.is_ordered(ruling):
            self._s.require(ruling, lambda level: card)
            return ORDERED
        self.watch.pause()
        self._put_on_strip(ASKS, asks=True)
        self._show_step("waiting")
        try:
            return self._s.require(ruling, lambda level: card)
        finally:
            self.watch.go_on()
            self.see(LOOKING)
            self._show_step("running")

    def leave(self) -> None:
        self._s.emit({"type": "hands", "text": "", "window": 0, "asks": False})

    def begin_step(self, step_id: str, label: str, detail: str) -> None:
        detail = visible(detail)
        detail = detail if len(detail) <= LONGEST_DETAIL else f"{detail[:LONGEST_DETAIL]}…"
        self._step = {"type": "step", "id": step_id, "label": label, "detail": detail}
        self._step_since = time.monotonic()
        self._show_step("running")

    def end_step(self, status: str) -> None:
        self._show_step(status)
        self._step = {}

    def skip_step(self, step_id: str, label: str) -> None:
        """Lists one that isn't taken at all."""
        self.begin_step(step_id, label, "")
        self.end_step("not_run")

    def _show_step(self, status: str) -> None:
        if self._step:
            seconds = round(time.monotonic() - self._step_since, 1)
            self._s.emit(self._step | {"status": status, "seconds": seconds})

    def _put_on_strip(self, text: str, asks: bool = False) -> None:
        text = visible(" ".join(text.split()))
        text = text if len(text) <= LONGEST_STRIP else f"{text[: LONGEST_STRIP - 1]}…"
        strip = {"type": "hands", "text": text, "window": self._window, "asks": asks}
        if strip != self._strip:
            self._strip = strip
            self._s.emit(strip)
