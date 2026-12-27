"""How a card is answered, and how it can't be: sections 5.7 and 5.9, checks C5, C6, C8 and C10."""
from __future__ import annotations

import queue
import secrets
import threading
import time
from typing import Any

import pytest

from helpers import InThread
from jarvis.cancel import CancelToken
from jarvis.safety.approvals import Approvals, Block, Card, visible
from jarvis.safety.levels import Level

ASK, CLICK = Level.ASK, Level.ASK_CLICK


def make_card(level: Level = ASK, remember: str = "", minutes: int = 2) -> Card:
    return Card(id=secrets.token_hex(16), tool="read_clipboard", level=level, title="Read what you last copied?",
                rows=(("What happens", "The copied text is sent to Anthropic."),), blocks=(Block("Script", "code", "Get-Date"),),
                yes="Yes, read it", remember=remember, spoken="Shall I?", minutes=minutes)


class Desk:
    """An Approvals whose events are written down, and a way to open a card without blocking the test."""

    def __init__(self, **settings: Any) -> None:
        self.events: list[dict[str, Any]] = []
        self.opened: queue.Queue[Card] = queue.Queue()
        self.closed: queue.Queue[tuple[Card, str]] = queue.Queue()
        self.token = CancelToken()
        self.approvals = Approvals(self.events.append, self.opened.put, lambda card, answer: self.closed.put((card, answer)), **settings)

    def open(self, card: Card, token: CancelToken | None = None) -> InThread:
        asked = InThread(lambda: self.approvals.ask(card, token or self.token))
        assert self.opened.get(timeout=5) == card
        return asked

    def answer(self, card: Card, choice: str, by: str = "click") -> bool:
        return self.approvals.answer(card.id, choice, by)

    def is_open(self, card: Card, asked: InThread) -> bool:
        return asked.running and self.approvals.open_card == card and self.closed.empty()


# ---------------------------------------------------------------------------------------------------------------------
# C5: the table of 5.9
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("level, remember, choice, by, result", [
    (ASK, "", "yes", "click", "yes"), (CLICK, "", "yes", "click", "yes"),
    (ASK, "", "yes", "typed", "yes"), (CLICK, "", "yes", "typed", "yes"),
    (ASK, "", "yes", "voice", "yes"), (CLICK, "", "yes", "voice", None),
    (ASK, "session", "session", "click", "session"), (ASK, "always", "always", "click", "always"),
    (ASK, "session", "session", "typed", None), (ASK, "session", "session", "voice", None),
    (ASK, "always", "always", "typed", None), (ASK, "always", "always", "voice", None),
    (CLICK, "", "session", "click", None), (CLICK, "", "always", "click", None),
    *[(level, "", "no", by, "no") for level in (ASK, CLICK) for by in ("click", "typed", "voice")],
    # a card that offers a second button can still be answered with the first one
    (ASK, "session", "yes", "voice", "yes"), (ASK, "always", "yes", "typed", "yes"),
    # a choice that this card doesn't offer
    (ASK, "", "session", "click", None), (ASK, "", "always", "click", None), (ASK, "session", "always", "click", None),
    (ASK, "always", "session", "click", None),
    # what the page could never send: words that only Jarvis itself uses, and other forms of yes
    *[(ASK, "session", choice, "click", None) for choice in ("timeout", "stopped", "YES", "Yes", " yes", "yes ", "", "true", "1", "approved")],
])
def test_c05_answers(level: Level, remember: str, choice: str, by: str, result: str | None) -> None:
    desk = Desk(settle=0)
    card = make_card(level, remember)
    asked = desk.open(card)
    assert desk.answer(card, choice, by) is (result is not None)
    if result is None:
        assert desk.is_open(card, asked)
        assert desk.answer(card, "no")
        result = "no"
    assert asked.result() == result
    assert desk.closed.get(timeout=1) == (card, result)
    assert desk.approvals.open_card is None


@pytest.mark.parametrize("level", [ASK, CLICK])
def test_c05_no_answer_counts_as_no(level: Level) -> None:
    desk = Desk(seconds=0.3, settle=0)
    card = make_card(level)
    started = time.monotonic()
    asked = desk.open(card)
    assert asked.result() == "timeout"
    assert 0.25 <= time.monotonic() - started < 2
    assert desk.closed.get(timeout=1) == (card, "timeout")
    assert desk.answer(card, "yes") is False


@pytest.mark.parametrize("level", [ASK, CLICK])
def test_c05_stop_closes_the_card(level: Level) -> None:
    desk = Desk()
    card = make_card(level)
    asked = desk.open(card)
    desk.token.cancel()
    assert asked.result(1) == "stopped"
    assert desk.closed.get(timeout=1) == (card, "stopped")
    assert desk.answer(card, "yes") is False
    assert desk.approvals.open_card is None


def test_c05_a_request_that_was_stopped_before_opens_no_card() -> None:
    desk = Desk(settle=0)
    desk.token.cancel()
    assert InThread(lambda: desk.approvals.ask(make_card(), desk.token)).result(1) == "stopped"
    assert desk.approvals.open_card is None


# ---------------------------------------------------------------------------------------------------------------------
# C6: answers that don't count
# ---------------------------------------------------------------------------------------------------------------------

def test_c06_an_old_id_and_a_second_answer() -> None:
    desk = Desk(settle=0)
    first, second = make_card(), make_card()
    asked = desk.open(first)
    assert desk.answer(first, "yes") is True
    assert desk.answer(first, "yes") is False
    assert desk.answer(first, "no") is False
    assert asked.result() == "yes"
    assert desk.closed.get(timeout=1) == (first, "yes")

    asked = desk.open(second)
    for wrong in (first.id, "", second.id.upper() + "x", second.id[:-1], second.id + " ", "0" * 32):
        assert desk.approvals.answer(wrong, "yes", "click") is False
        assert desk.approvals.answer(wrong, "no", "click") is False
    assert desk.is_open(second, asked)
    assert desk.answer(second, "no") is True
    assert asked.result() == "no"


@pytest.mark.parametrize("level, remember, choice, by", [
    (ASK, "", "yes", "click"), (ASK, "", "yes", "typed"), (ASK, "", "yes", "voice"), (CLICK, "", "yes", "click"), (CLICK, "", "yes", "typed"),
    (ASK, "session", "session", "click"), (ASK, "always", "always", "click"),
])
def test_c06_a_yes_that_comes_too_soon(level: Level, remember: str, choice: str, by: str) -> None:
    desk = Desk()
    card = make_card(level, remember)
    asked = desk.open(card)
    opened = time.monotonic()
    tries = 0
    while desk.answer(card, choice, by) is False:
        assert desk.is_open(card, asked)
        tries += 1
        time.sleep(0.02)
        assert time.monotonic() - opened < 2, "a yes after the 0.7 seconds must count"
    accepted = time.monotonic() - opened
    assert tries > 5
    assert 0.68 <= accepted < 1.2
    assert asked.result() == choice


@pytest.mark.parametrize("by", ["click", "typed", "voice"])
def test_c06_a_no_counts_at_once(by: str) -> None:
    desk = Desk()
    card = make_card(CLICK)
    asked = desk.open(card)
    assert desk.answer(card, "no", by) is True
    assert asked.result() == "no"


def test_c06_the_first_of_many_answers_wins() -> None:
    """Clicks, typed text and speech arrive on different threads. Exactly one of them may count."""
    for _ in range(30):
        desk = Desk(settle=0)
        card = make_card()
        asked = desk.open(card)
        start = threading.Barrier(16)
        counted: list[str] = []

        def answer(choice: str) -> None:
            start.wait()
            if desk.answer(card, choice):
                counted.append(choice)

        threads = [threading.Thread(target=answer, args=("yes" if n % 2 else "no",)) for n in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(counted) == 1
        assert asked.result() == counted[0]


def test_c06_only_one_card_at_a_time() -> None:
    desk = Desk(settle=0)
    first, second = make_card(), make_card(CLICK)
    one = desk.open(first)
    two = InThread(lambda: desk.approvals.ask(second, desk.token))
    with pytest.raises(queue.Empty):
        desk.opened.get(timeout=0.3)
    assert desk.answer(second, "yes") is False
    assert desk.approvals.open_card == first
    assert desk.answer(first, "yes") is True
    assert one.result() == "yes"
    assert desk.opened.get(timeout=5) == second
    assert two.running
    assert desk.answer(second, "no") is True
    assert two.result() == "no"


def test_c06_a_card_of_a_stopped_request_does_not_block_the_next_one() -> None:
    desk = Desk(settle=0)
    old, new = make_card(), make_card()
    first = desk.open(old)
    desk.token.cancel()
    second = desk.open(new, CancelToken())
    assert first.result(1) == "stopped"
    assert desk.answer(old, "yes") is False
    assert desk.answer(new, "yes") is True
    assert second.result() == "yes"


def test_c15_session_answers_are_kept_per_key() -> None:
    desk = Desk()
    assert not desk.approvals.allowed_for_session("look_at_screen")
    desk.approvals.allow_for_session("look_at_screen")
    assert desk.approvals.allowed_for_session("look_at_screen")
    assert not desk.approvals.allowed_for_session("read_clipboard")
    assert not Desk().approvals.allowed_for_session("look_at_screen")


# ---------------------------------------------------------------------------------------------------------------------
# What reaches the page
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("level, remember, label, minutes", [
    (ASK, "session", "Yes, until Jarvis closes", 2), (ASK, "always", "Always allow this skill", 2), (CLICK, "", "", 10)])
def test_c08_the_events_of_a_card(level: Level, remember: str, label: str, minutes: int) -> None:
    desk = Desk(settle=0)
    card = make_card(level, remember, minutes)
    asked = desk.open(card)
    desk.answer(card, "no")
    asked.result()
    opened = next(e for e in desk.events if e["type"] == "card")
    assert opened == {
        "type": "card", "id": card.id, "title": card.title, "click_only": level == CLICK,
        "rows": [["What happens", "The copied text is sent to Anthropic."]],
        "blocks": [{"label": "Script", "kind": "code", "text": "Get-Date"}],
        "yes": "Yes, read it", "remember_label": label, "seconds": minutes * 60} | {"rows": opened["rows"]}
    assert [list(row) for row in opened["rows"]] == [["What happens", "The copied text is sent to Anthropic."]]
    assert [e for e in desk.events if e["type"] == "card_close"] == [{"type": "card_close", "id": card.id}]


# ---------------------------------------------------------------------------------------------------------------------
# C10: hidden characters
# ---------------------------------------------------------------------------------------------------------------------

HIDDEN = [*range(0, 9), *range(11, 32), *range(0x7F, 0xA0), 0xAD, 0x61C, 0x180E, *range(0x200B, 0x2010), *range(0x202A, 0x202F),
          *range(0x2060, 0x206A), 0xFEFF, 0xD800, 0xDFFF]


def test_c10_every_hidden_character_becomes_visible() -> None:
    for code in HIDDEN:
        assert visible(f"a{chr(code)}b") == f"a[U+{code:04X}]b", hex(code)


def test_c10_everything_else_stays() -> None:
    text = "tab\tand\nline, é ü 日本 😀 “quotes” – … \u00a0\u00ae\u061b\u200a\u2010\u2027\u202f\u205f\u2070\ufefe"
    assert visible(text) == text
    assert visible("") == ""


def test_c10_the_trick_with_reversed_text() -> None:
    assert visible("invoice\u202efdp.exe") == "invoice[U+202E]fdp.exe"
    assert visible("rm\u200b -rf") == "rm[U+200B] -rf"
