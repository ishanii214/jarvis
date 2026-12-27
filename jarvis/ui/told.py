"""What the page has been told, so that a new one can be told the same when the old one's process has ended."""

from __future__ import annotations

import time
from collections import deque
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from jarvis.events import Event

MOST_TURNS = 200
MOST_STEPS = 50

FOR_A_MOMENT = ("level", "room", "hint", "accepted", "give_back", "copied", "programs", "cities", "apps", "icon")
NEW_TURN = ("user", "reply_open", "problem", "recalled")
IN_A_TURN = ("reply_text", "reply_note", "reply_break", "reply_close", "reply_drop", "sources")
ENDS = {"card_close": "card", "countdown_close": "countdown", "notice_clear": "notice"}
# With the first of the two, the trouble of the second is over.
MAKES_GOOD = {"weather": "no_weather", "news": "no_news"}


class Told:
    def __init__(self) -> None:
        self._turns: deque[list[Event]] = deque(maxlen=MOST_TURNS)
        # Of everything else only the newest event still holds: one of each type, or of each type and id. It is the event
        # itself and no copy, because the desk goes on writing into it what the page has changed since (desk/desk.py).
        self._newest: dict[tuple[str, str], tuple[Event, float]] = {}

    def add(self, event: Event) -> None:
        kind, name = event["type"], event.get("id", "")
        if kind in FOR_A_MOMENT:
            return
        if kind == "cleared":
            self._turns.clear()
            self._forget([place for place in self._newest if place[0] == "reminder"])
        elif kind in NEW_TURN:
            self._turns.append([event])
        elif kind in IN_A_TURN:
            if self._turns:
                add_joined(self._turns[-1], event)
        elif kind in ENDS:
            self._newest.pop((ENDS[kind], name), None)
        else:
            self._newest.pop((MAKES_GOOD.get(kind, ""), name), None)
            self._newest[kind, name] = event, time.monotonic()
            self._forget([place for place in self._newest if place[0] == "step"][:-MOST_STEPS])

    def again(self) -> list[Event]:
        talk = [event for turn in self._turns for event in turn]
        return talk + [_as_of_now(event, told_at) for event, told_at in self._newest.values()]

    def _forget(self, places: list[tuple[str, str]]) -> None:
        for place in places:
            del self._newest[place]


def add_joined(events: list[Event], event: Event) -> None:
    """Neighbouring pieces of a reply become one."""
    if event["type"] == "reply_text" and events and events[-1]["type"] == "reply_text":
        event = {**event, "text": events.pop()["text"] + event["text"]}
    events.append(event)


def _as_of_now(event: Event, told_at: float) -> Event:
    is_running = event["type"] == "card" or (event["type"] == "countdown" and not event["at"])
    if not is_running:
        return event
    return {**event, "seconds": max(0.0, round(event["seconds"] - (time.monotonic() - told_at), 1))}
