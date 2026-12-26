"""Asking the owner. Nothing here takes the model's word for anything."""

from __future__ import annotations

import difflib
import queue
import re
import secrets
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from jarvis import log
from jarvis.safety.levels import Level

if TYPE_CHECKING:
    from jarvis.cancel import CancelToken
    from jarvis.events import Event

Answer = Literal["yes", "session", "always", "no", "timeout", "stopped"]
By = Literal["click", "typed", "voice"]
Remember = Literal["", "session", "always"]

MINUTES = 2
SETTLE_SECONDS = 0.7
REMEMBER_LABELS = {"": "", "session": "Yes, until Jarvis closes", "always": "Always allow this skill"}
HIDDEN_WARNING = "This text contains hidden characters. They are shown in square brackets."

# Control characters but tab and line feed, and everything else that takes no space or turns the direction of a text.
HIDDEN = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f"
    "\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u3164\ufeff\uffa0"
    "\u200b-\u200f\u2028-\u202e\u2060-\u2069\ud800-\udfff\U000e0000-\U000e007f]"
)


@dataclass(frozen=True)
class Block:
    """A longer text on a card, shown in full."""

    label: str
    kind: Literal["text", "code", "diff"]
    text: str


@dataclass(frozen=True)
class Card:
    """One question to the owner."""

    id: str
    tool: str
    level: Level
    title: str
    rows: tuple[tuple[str, str], ...]
    blocks: tuple[Block, ...]
    yes: str
    remember: Remember
    spoken: str
    minutes: int = MINUTES
    spoken_hindi: str = ""


def make_card(
    *,
    tool: str,
    level: Level,
    title: str,
    rows: Iterable[tuple[str, str]],
    blocks: Iterable[Block] = (),
    yes: str,
    remember: Remember = "",
    spoken: str = "",
    spoken_hindi: str = "",
    minutes: int = MINUTES,
) -> Card:
    """Makes a card on which nothing is hidden. One that needs a click never offers to remember, and asks no question."""
    shown_rows = [(label, visible(text)) for label, text in rows]
    shown_blocks = tuple(Block(visible(block.label), block.kind, visible(block.text)) for block in blocks)
    before = [title, *(text for _, text in rows), *(block.label + block.text for block in blocks)]
    if any(HIDDEN.search(text) for text in before):
        shown_rows.append(("Warning", HIDDEN_WARNING))
    return Card(
        id=secrets.token_hex(16),
        tool=tool,
        level=level,
        title=visible(title),
        rows=tuple(shown_rows),
        blocks=shown_blocks,
        yes=yes,
        remember=remember if level == Level.ASK else "",
        spoken=spoken if level == Level.ASK else "",
        minutes=minutes,
        spoken_hindi=spoken_hindi if level == Level.ASK else "",
    )


def changed_lines(old: list[str], new: list[str], around: int) -> list[str]:
    """For a block of the kind "diff": what is different, with so many lines around it, and "…" between two places."""
    # The first three lines name the files and the first place.
    lines = list(difflib.unified_diff(old, new, n=around, lineterm=""))[3:]
    return ["…" if line.startswith("@@") else line for line in lines]


def visible(text: str) -> str:
    """Writes characters that can't be seen as [U+202E] and so on."""
    return HIDDEN.sub(lambda match: f"[U+{ord(match[0]):04X}]", text)


def no_answer(minutes: int) -> str:
    """What Claude is told when the time of a card ran out."""
    return f"The owner didn't answer within {minutes} minutes, which counts as no. Nothing was done."


@dataclass
class _Open:
    card: Card
    since: float
    answers: queue.SimpleQueue[Answer] = field(default_factory=queue.SimpleQueue)
    by: str = ""


class Approvals:
    """Opens one card at a time and waits for the owner.

    answer() enforces what counts. It is called by App.answer_card() only, and that one is reached from the page, the
    console and the voice engine only.
    """

    def __init__(
        self,
        emit: Callable[[Event], None],
        on_open: Callable[[Card], None],
        on_close: Callable[[Card, Answer], None],
        seconds: float | None = None,
        settle: float = SETTLE_SECONDS,
    ) -> None:
        self._emit = emit
        self._on_open = on_open
        self._on_close = on_close
        self._seconds = seconds
        self._settle = settle
        self._turn = threading.Lock()
        self._lock = threading.Lock()
        self._open: _Open | None = None
        self._allowed: set[str] = set()

    @property
    def open_card(self) -> Card | None:
        now = self._open
        return now.card if now else None

    def ask(self, card: Card, token: CancelToken) -> Answer:
        """Shows the card and returns the answer. Blocks the thread of the tool that asks."""
        with self._turn:
            if token.is_set:
                return "stopped"
            seconds = card.minutes * 60 if self._seconds is None else self._seconds
            opened = _Open(card, time.monotonic())
            with self._lock:
                self._open = opened
            unregister = token.on_cancel(lambda: self._decide(opened, "stopped", ""))
            answer: Answer = "stopped"
            try:
                self._emit(_describe(card, seconds))
                self._on_open(card)
                answer = self._wait(opened, seconds)
            finally:
                unregister()
                self._decide(opened, "stopped", "")
                self._emit({"type": "card_close", "id": card.id})
                self._on_close(card, answer)
        log.event("card", tool=card.tool, level=card.level.name, answer=answer, by=opened.by)
        return answer

    def answer(self, card_id: str, choice: str, by: By) -> bool:
        """Takes an answer of the owner. Returns False when it is ignored."""
        opened = self._open
        if not opened or opened.card.id != card_id:
            return False
        if choice == "no":
            return self._decide(opened, "no", by)
        if time.monotonic() - opened.since < self._settle:
            # Whatever comes this soon was meant for something else.
            return False
        if choice == "yes":
            needs_click = opened.card.level == Level.ASK_CLICK
            return not (needs_click and by == "voice") and self._decide(opened, "yes", by)
        if choice in ("session", "always") and choice == opened.card.remember and by == "click":
            return self._decide(opened, choice, by)
        return False

    def allow_for_session(self, key: str) -> None:
        self._allowed.add(key)

    def allowed_for_session(self, key: str) -> bool:
        return key in self._allowed

    def _wait(self, opened: _Open, seconds: float) -> Answer:
        try:
            return opened.answers.get(timeout=seconds)
        except queue.Empty:
            self._decide(opened, "timeout", "")
            # An answer that came in the same moment has won.
            return opened.answers.get()

    def _decide(self, opened: _Open, answer: Answer, by: str) -> bool:
        """Closes the card with this answer, unless it has one."""
        with self._lock:
            if self._open is not opened:
                return False
            self._open = None
            opened.by = by
        opened.answers.put(answer)
        return True


def _describe(card: Card, seconds: float) -> Event:
    return {
        "type": "card",
        "id": card.id,
        "title": card.title,
        "click_only": card.level == Level.ASK_CLICK,
        "rows": [list(row) for row in card.rows],
        "blocks": [{"label": block.label, "kind": block.kind, "text": block.text} for block in card.blocks],
        "yes": card.yes,
        "remember_label": REMEMBER_LABELS[card.remember],
        "seconds": seconds,
    }
