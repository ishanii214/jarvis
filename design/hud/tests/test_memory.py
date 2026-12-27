"""Remembered facts, reminders and the power countdown: sections 9.3, 9.4 and 4.5, checks A8, G1 and the unit half of G3."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from helpers import hold, contents, wait_until
from jarvis.errors import ToolFailed
from jarvis.memory import Memory
from jarvis.power import PowerCountdown
from jarvis.reminders import Reminder, Reminders

# ---------------------------------------------------------------------------------------------------------------------
# memory.py
# ---------------------------------------------------------------------------------------------------------------------

def read(file: Path) -> Any:
    return json.loads(contents(file))


def refused(call: Any) -> str:
    with pytest.raises(ToolFailed) as failed:
        call()
    return str(failed.value)


def test_facts_are_kept(tmp_path: Path) -> None:
    file = tmp_path / "memory.json"
    memory = Memory(file)
    assert (memory.facts(), memory.trouble.trouble) == ([], "")
    first = memory.add("Likes to be called Zo\u00eb.")
    second = memory.add("Works in\r\nLeeds\nand\rYork")
    today = datetime.now().date().isoformat()
    assert (first.id, first.text, first.added) == ("m1", "Likes to be called Zo\u00eb.", today)
    assert (second.id, second.text) == ("m2", "Works in Leeds and York")
    assert read(file) == {"format": 1, "next": 3, "facts": [{"id": "m1", "text": "Likes to be called Zo\u00eb.", "added": today},
                                                         {"id": "m2", "text": "Works in Leeds and York", "added": today}]}
    assert Memory(file).facts() == memory.facts() == [first, second]


def test_ids_are_never_used_twice(tmp_path: Path) -> None:
    file = tmp_path / "memory.json"
    memory = Memory(file)
    fact = memory.add("one")
    assert memory.remove(fact.id) == fact
    assert memory.remove(fact.id) is None and memory.remove("") is None
    assert memory.add("two").id == "m2"
    Memory(file).remove("m2")
    assert Memory(file).add("three").id == "m3"


def test_a_fact_that_is_there_already(tmp_path: Path) -> None:
    memory = Memory(tmp_path / "memory.json")
    memory.add("Uses Bitwarden.")
    memory.add("Has a dog")
    for text in ("Uses Bitwarden.", "uses bitwarden", "USES BITWARDEN.", " Uses Bitwarden. "):
        assert refused(lambda: memory.add(text)) == "Already remembered as m1."
    assert refused(lambda: memory.add("has a dog.")) == "Already remembered as m2."
    assert len(memory.facts()) == 2


def test_the_limits_of_facts(tmp_path: Path) -> None:
    file = tmp_path / "memory.json"
    memory = Memory(file)
    assert len(memory.add("x" * 300).text) == 300
    assert refused(lambda: memory.add("y" * 301)) == "That is too long. Keep a fact under 300 characters."
    for blank in ("", "  \n "):
        refused(lambda: memory.add(blank))
    saved = read(file)
    saved["facts"] = [{"id": f"m{n}", "text": f"fact {n}", "added": "2026-12-24"} for n in range(1, 200)]
    saved["next"] = 200
    file.write_text(json.dumps(saved))
    memory = Memory(file)
    memory.add("the last one")
    assert refused(lambda: memory.add("one more")) == "Memory is full, with 200 facts. Ask the owner what to forget."
    memory.remove("m1")
    assert memory.add("one more").id == "m201"


@pytest.mark.parametrize("content", ["{broken", "[]", '{"format": 1, "next": 2, "facts": [{"id": 5}]}', '{"format": 1, "next": 1, "facts": "x"}',
                                     '{"format": 1, "next": 2, "facts": [{"id": "m1", "text": ["x"], "added": "2026-12-24"}]}'])
def test_a08_damaged_facts(tmp_path: Path, content: str) -> None:
    file = tmp_path / "memory.json"
    file.write_text(content)
    memory = Memory(file)
    assert memory.facts() == [] and memory.trouble.trouble == "damaged"
    assert (tmp_path / memory.trouble.set_aside).read_text() == content
    memory.add("new")
    assert [f.text for f in Memory(file).facts()] == ["new"]


@pytest.mark.parametrize("kind", ["memory", "reminders"])
def test_a08_nothing_is_written_to_a_file_that_was_held(tmp_path: Path, kind: str) -> None:
    """Otherwise one new fact would replace all the old ones."""
    file = tmp_path / f"{kind}.json"
    if kind == "memory":
        Memory(file).add("Old and important")
    else:
        Reminders(file, lambda r, late: None, datetime.now).add("Old and important", datetime.now() + timedelta(days=2), "none")
    before = file.read_bytes()
    let_go = hold(file)
    store = Memory(file) if kind == "memory" else Reminders(file, lambda r, late: None, datetime.now)
    let_go()
    assert store.trouble.trouble == "locked"
    try:
        store.add("New") if kind == "memory" else store.add("New", datetime.now() + timedelta(days=1), "none")
    except Exception as e:
        assert type(e).__name__ in ("ToolFailed", "SaveError")
    assert file.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == [file.name]


# ---------------------------------------------------------------------------------------------------------------------
# reminders.py
# ---------------------------------------------------------------------------------------------------------------------

THURSDAY = datetime(2026, 12, 24, 14, 32)


class Clock:
    """A clock that can be set and then runs on."""

    def __init__(self, at: datetime) -> None:
        self.set(at)

    def set(self, at: datetime) -> None:
        self._at, self._since = at, time.monotonic()

    def __call__(self) -> datetime:
        return self._at + timedelta(seconds=time.monotonic() - self._since)


class Bell:
    """Reminders with such a clock, and what they announced."""

    def __init__(self, file: Path, at: datetime) -> None:
        self.file, self.clock = file, Clock(at)
        self.rung: list[tuple[str, bool, datetime]] = []
        self.on_disk_when_rung: list[Any] = []
        self.reminders = Reminders(file, self._due, self.clock)

    def _due(self, reminder: Reminder, late: bool) -> None:
        self.on_disk_when_rung.append(read(self.file))
        self.rung.append((reminder.text, late, self.clock()))

    def wake(self) -> None:
        """Its thread looks at the clock at least every 20 s, and at once when something changes."""
        reminder = self.reminders.add("only to wake it", self.clock() + timedelta(days=300), "none")
        self.reminders.cancel(reminder.id)

    def shortly_before(self, due: datetime) -> None:
        """How much later than that it rings depends on how busy the PC is, so no test sets a limit but its own patience."""
        self.clock.set(due - timedelta(seconds=0.7))
        self.wake()

    def next(self) -> list[tuple[str, str]]:
        return [(r.text, r.due.isoformat(timespec="minutes")) for r in self.reminders.active()]


@pytest.fixture
def bell(tmp_path: Path) -> Any:
    bells: list[Bell] = []

    def make(at: datetime = THURSDAY, name: str = "reminders.json") -> Bell:
        bells.append(Bell(tmp_path / name, at))
        return bells[-1]

    yield make
    for each in bells:
        each.reminders.stop()


def test_g01_a_one_off_fires_at_its_minute(bell: Any) -> None:
    b = bell(datetime(2026, 12, 24, 15, 59, 5))
    b.reminders.start()
    made = b.reminders.add("call the bank", datetime(2026, 12, 24, 16, 0), "none")
    assert (made.id, made.text, made.due, made.repeat) == ("r1", "call the bank", datetime(2026, 12, 24, 16, 0), "none")
    saved = read(b.file)
    assert saved["reminders"][0].pop("created")[:16].startswith("2026-12-24T15:59")
    assert saved == {"format": 1, "next": 2, "fired": [], "reminders": [
        {"id": "r1", "text": "call the bank", "due": "2026-12-24T16:00", "repeat": "none", "first": "2026-12-24T16:00"}]}
    b.shortly_before(made.due)
    wait_until(lambda: b.rung, 5)
    ((text, late, at),) = b.rung
    assert (text, late) == ("call the bank", False) and at >= made.due
    wait_until(lambda: read(b.file)["reminders"] == [], 2)
    assert read(b.file)["fired"] == [{"id": "r1", "text": "call the bank", "due": "2026-12-24T16:00"}]
    assert b.reminders.active() == [] and [r.id for r in b.reminders.recent()] == ["r1"]
    # rather announced twice after a crash than never
    assert b.on_disk_when_rung[0]["reminders"] != []


@pytest.mark.parametrize("repeat, due, after", [
    ("daily", datetime(2026, 12, 24, 16, 0), ["2026-12-25T16:00", "2026-12-26T16:00", "2026-12-27T16:00"]),
    ("weekdays", datetime(2026, 12, 24, 9, 0), ["2026-12-25T09:00", "2026-12-28T09:00", "2026-12-29T09:00"]),
    ("weekly", datetime(2026, 12, 24, 23, 59), ["2026-12-31T23:59", "2027-01-07T23:59", "2027-01-14T23:59"]),
    ("monthly", datetime(2027, 1, 31, 9, 0), ["2027-02-28T09:00", "2027-03-31T09:00", "2027-04-30T09:00", "2027-05-31T09:00"]),
    ("monthly", datetime(2027, 12, 30, 9, 0), ["2028-01-30T09:00", "2028-02-29T09:00", "2028-03-30T09:00"]),
    ("monthly", datetime(2026, 12, 24, 16, 0), ["2027-01-24T16:00", "2027-02-24T16:00"]),
    ("yearly", datetime(2028, 2, 29, 8, 30), ["2029-02-28T08:30", "2030-02-28T08:30", "2031-02-28T08:30", "2032-02-29T08:30"]),
    ("yearly", datetime(2026, 12, 31, 23, 59), ["2027-12-31T23:59", "2028-12-31T23:59"]),
])
def test_g01_repeating_ones(bell: Any, repeat: str, due: datetime, after: list[str]) -> None:
    b = bell(due - timedelta(minutes=5))
    b.reminders.start()
    b.reminders.add("stretch", due, repeat)
    b.shortly_before(due)
    for n, following in enumerate(after):
        wait_until(lambda: len(b.rung) == n + 1, 5)
        assert b.rung[n][1] is False and b.rung[n][2] >= due
        wait_until(lambda: b.next() == [("stretch", following)], 2)
        due = datetime.fromisoformat(following)
        b.shortly_before(due)
    assert b.reminders.recent() == [] or all(r.text == "stretch" for r in b.reminders.recent())


def test_g01_one_that_comes_in_while_another_is_announced(bell: Any) -> None:
    """Its time is there already, too. It was once taken for one that everybody had heard of."""
    b = bell(datetime(2026, 12, 24, 16, 0, 30))
    ring = b.reminders._on_due

    def rings(reminder: Reminder, late: bool) -> None:
        ring(reminder, late)
        if reminder.text == "first":
            b.reminders.add("second", datetime(2026, 12, 24, 16, 0), "none")

    b.reminders._on_due = rings
    b.reminders.add("first", datetime(2026, 12, 24, 16, 0), "none")
    b.reminders.start()
    wait_until(lambda: len(b.rung) == 2 and b.next() == [], 5)
    assert [text for text, *_ in b.rung] == ["first", "second"] and [r.text for r in b.reminders.recent()] == ["second", "first"]


@pytest.mark.slow
def test_g01_a_clock_that_jumps_is_noticed_within_20_seconds(bell: Any) -> None:
    """After sleep, or when Windows corrects the time, nothing wakes the thread but its own rhythm."""
    b = bell()
    b.reminders.start()
    b.reminders.add("wake up", datetime(2026, 12, 24, 23, 0), "none")
    time.sleep(0.5)
    b.clock.set(datetime(2026, 12, 24, 23, 0, 30))
    wait_until(lambda: b.rung, 21)
    assert b.rung[0][:2] == ("wake up", False)


@pytest.mark.parametrize("now, late", [("16:00:00", False), ("16:01:55", False), ("16:02:05", True), ("23:00:00", True)])
def test_g01_due_while_jarvis_was_closed(bell: Any, now: str, late: bool) -> None:
    bell().reminders.add("call the bank", datetime(2026, 12, 24, 16, 0), "none")
    b = bell(datetime.fromisoformat(f"2026-12-24T{now}"))
    b.reminders.start()
    wait_until(lambda: b.rung, 3)
    assert [r[:2] for r in b.rung] == [("call the bank", late)]
    wait_until(lambda: b.next() == [], 2)


@pytest.mark.parametrize("repeat, now, following", [
    ("daily", "2026-12-28T07:00", "2026-12-28T08:00"), ("daily", "2026-12-28T09:00", "2026-12-29T08:00"),
    ("weekdays", "2026-12-26T12:00", "2026-12-28T08:00"), ("weekdays", "2027-01-01T08:03", "2027-01-04T08:00"),
    ("weekly", "2027-01-20T12:00", "2027-01-21T08:00"), ("monthly", "2027-04-02T07:00", "2027-04-24T08:00"), ("monthly", "2027-04-24T09:00", "2027-05-24T08:00"),
    ("yearly", "2030-06-01T12:00", "2030-12-24T08:00")])
def test_g01_many_missed_are_announced_once(bell: Any, repeat: str, now: str, following: str) -> None:
    first = bell(datetime(2026, 12, 23, 12, 0))
    first.reminders.add("tablets", datetime(2026, 12, 24, 8, 0), repeat)
    b = bell(datetime.fromisoformat(now))
    b.reminders.start()
    wait_until(lambda: b.next() == [("tablets", following)], 3)
    time.sleep(0.2)
    assert [r[:2] for r in b.rung] == [("tablets", True)]


@pytest.mark.parametrize("repeat, wanted, first", [
    ("daily", "2026-12-24T16:00", "2026-12-24T16:00"), ("daily", "2026-12-24T08:00", "2026-12-25T08:00"), ("daily", "2026-12-01T08:00", "2026-12-25T08:00"),
    ("weekdays", "2026-12-25T08:00", "2026-12-25T08:00"), ("weekdays", "2026-12-26T08:00", "2026-12-28T08:00"),
    ("weekdays", "2026-12-24T08:00", "2026-12-25T08:00"), ("weekly", "2026-12-24T08:00", "2026-12-31T08:00"),
    ("weekly", "2026-12-26T08:00", "2026-12-26T08:00"), ("monthly", "2026-12-24T16:00", "2026-12-24T16:00"), ("monthly", "2026-12-20T08:00", "2027-01-20T08:00"),
    ("monthly", "2026-01-31T08:00", "2026-12-31T08:00"), ("monthly", "2026-11-24T14:31", "2027-01-24T14:31"), ("yearly", "2026-03-01T08:00", "2027-03-01T08:00"),
    ("yearly", "2024-02-29T08:00", "2027-02-28T08:00"), ("yearly", "2027-01-01T00:00", "2027-01-01T00:00")])
def test_g01_the_first_time_of_a_repeating_one(bell: Any, repeat: str, wanted: str, first: str) -> None:
    made = bell().reminders.add("x", datetime.fromisoformat(wanted), repeat)
    assert made.due == datetime.fromisoformat(first)


@pytest.mark.parametrize("repeat, wanted, now, days", [
    ("monthly", "2027-01-31T08:00", "2027-02-10T12:00", ["2027-02-28T08:00", "2027-03-31T08:00"]),
    ("yearly", "2024-02-29T08:00", "2027-01-10T12:00", ["2027-02-28T08:00", "2028-02-29T08:00"])])
def test_g01_a_short_month_does_not_change_the_day_for_good(bell: Any, repeat: str, wanted: str, now: str, days: list[str]) -> None:
    """The day that the owner said counts, not the one of the last time, also when the first time was already past."""
    bell(datetime.fromisoformat(now)).reminders.add("rent", datetime.fromisoformat(wanted), repeat)
    for day, following in zip(days, days[1:]):
        b = bell(datetime.fromisoformat(day) + timedelta(seconds=5))             # each time read from the file again
        assert b.next() == [("rent", day)]
        b.reminders.start()
        wait_until(lambda: b.next() == [("rent", following)], 3)


def test_g01_a_file_from_before_first(bell: Any, tmp_path: Path) -> None:
    (tmp_path / "reminders.json").write_text(json.dumps({"format": 1, "next": 2, "fired": [], "reminders": [
        {"id": "r1", "text": "rent", "due": "2027-02-28T08:00", "repeat": "monthly", "created": "2026-12-24T14:32"}]}))
    b = bell(datetime(2027, 2, 28, 8, 0, 5))
    assert b.reminders.trouble.trouble == "" and b.next() == [("rent", "2027-02-28T08:00")]
    b.reminders.start()
    wait_until(lambda: b.next() == [("rent", "2027-03-28T08:00")], 3)


def test_g01_seconds_only_where_they_count(bell: Any) -> None:
    b = bell()
    b.reminders.add("tea", THURSDAY + timedelta(minutes=2, seconds=5), "none")
    b.reminders.add("bank", THURSDAY + timedelta(minutes=3), "none")
    assert [(r["due"], r["first"]) for r in read(b.file)["reminders"]] == [("2026-12-24T14:34:05",) * 2, ("2026-12-24T14:35",) * 2]
    assert [r.due.second for r in bell().reminders.active()] == [5, 0]


def test_g01_cancelling(bell: Any) -> None:
    b = bell(datetime(2026, 12, 24, 15, 59, 59, 300000))
    b.reminders.start()
    made = b.reminders.add("call the bank", datetime(2026, 12, 24, 16, 0), "none")
    assert b.reminders.cancel("r9") is None
    assert b.reminders.cancel(made.id) == made
    assert b.reminders.cancel(made.id) is None
    time.sleep(1.2)
    assert b.rung == [] and read(b.file)["reminders"] == []
    assert b.reminders.add("another", datetime(2026, 12, 25), "none").id == "r2"
    assert bell().reminders.add("a third", datetime(2026, 12, 26), "none").id == "r3"


def test_g01_the_last_20_that_fired(bell: Any) -> None:
    first = bell()
    for n in range(25):
        first.reminders.add(f"number {n}", datetime(2026, 12, 24, 15, n), "none")
    b = bell(datetime(2026, 12, 24, 16, 0))
    b.reminders.start()
    wait_until(lambda: len(b.rung) == 25 and b.next() == [], 5)
    assert [r.text for r in b.reminders.recent()] == [f"number {n}" for n in range(24, 4, -1)]
    assert len(read(b.file)["fired"]) == 20
    assert [r.text for r in bell().reminders.recent()] == [f"number {n}" for n in range(24, 4, -1)]


@pytest.mark.parametrize("content", ["{broken", "[]", '{"format": 1, "next": 2, "reminders": [{"id": "r1"}], "fired": []}',
                                     '{"format": 1, "next": 2, "reminders": [{"id": "r1", "text": "x", "due": "soon", "repeat": "none"}], "fired": []}',
                                     '{"format": 1, "next": 2, "reminders": [{"id": "r1", "text": "x", "due": "2026-12-24T16:00", "repeat": "hourly", '
                                     '"created": "2026-12-24T14:32"}], "fired": []}'])
def test_a08_damaged_reminders(bell: Any, tmp_path: Path, content: str) -> None:
    (tmp_path / "reminders.json").write_text(content)
    b = bell()
    assert b.reminders.active() == [] and b.reminders.trouble.trouble == "damaged"
    assert (tmp_path / b.reminders.trouble.set_aside).read_text() == content


def test_g02_reminders_are_on_disk_at_once(bell: Any) -> None:
    """What a killed process leaves behind is what was written when `add` returned."""
    bell().reminders.add("call the bank", datetime(2026, 12, 24, 16, 0), "daily")
    assert bell().next() == [("call the bank", "2026-12-24T16:00")]


# ---------------------------------------------------------------------------------------------------------------------
# power.py
# ---------------------------------------------------------------------------------------------------------------------

class Switch:
    """The one method of `Pc` that a countdown needs."""

    def __init__(self) -> None:
        self.done: list[tuple[str, float]] = []

    def power(self, action: str) -> None:
        self.done.append((action, time.monotonic()))


@pytest.mark.parametrize("action, text", [("shut_down", "Shutting down"), ("restart", "Restarting"), ("sleep", "Going to sleep")])
def test_g03_the_countdown(action: Any, text: str) -> None:
    pc, events = Switch(), []
    countdown = PowerCountdown(pc, events.append, seconds=1)
    assert countdown.running is False
    started = time.monotonic()
    countdown.start(action)
    assert time.monotonic() - started < 0.3 and countdown.running is True
    wait_until(lambda: pc.done, 3)
    assert pc.done[0][0] == action and 0.9 < pc.done[0][1] - started < 1.6
    wait_until(lambda: not countdown.running, 1)
    assert events[0] == {"type": "countdown", "text": text, "seconds": 1, "at": ""}
    assert events[1:] == [{"type": "countdown_close"}]
    time.sleep(0.2)
    assert len(pc.done) == 1 and countdown.cancel() is False


def test_g03_a_countdown_that_is_stopped() -> None:
    pc, events = Switch(), []
    countdown = PowerCountdown(pc, events.append, seconds=1)
    assert countdown.cancel() is False
    countdown.start("shut_down")
    assert countdown.cancel() is True
    assert countdown.running is False and countdown.cancel() is False
    assert [e["type"] for e in events][:2] == ["countdown", "countdown_close"]
    time.sleep(1.3)
    assert pc.done == []
    countdown.start("sleep")
    wait_until(lambda: pc.done, 3)
    assert [a for a, _ in pc.done] == ["sleep"]


def planned(countdown: PowerCountdown, action: Any, seconds: float) -> datetime:
    at = datetime.now() + timedelta(seconds=seconds)
    countdown.start(action, at=at)
    return at


def kinds(events: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """The events with the time that the bar shows."""
    return [(e["type"], e.get("at", "")) for e in events]


@pytest.mark.parametrize("action, text", [("shut_down", "Shutting down"), ("restart", "Restarting"), ("sleep", "Going to sleep")])
def test_g03_later(action: Any, text: str) -> None:
    pc, events = Switch(), []
    countdown = PowerCountdown(pc, events.append, seconds=1)
    began = time.monotonic()
    at = planned(countdown, action, 3)
    assert time.monotonic() - began < 0.3 and countdown.running is False
    assert [(e["type"], e["text"], e["at"]) for e in events] == [("countdown", text, f"{at:%H:%M}")]
    wait_until(lambda: countdown.running, 4)
    assert 1.8 < time.monotonic() - began < 2.6 and pc.done == []
    wait_until(lambda: pc.done, 3)
    assert [a for a, _ in pc.done] == [action] and 2.8 < pc.done[0][1] - began < 3.8
    wait_until(lambda: not countdown.running, 1)
    assert events[1:] == [{"type": "countdown", "text": text, "seconds": 1, "at": ""}, {"type": "countdown_close"}]
    assert countdown.cancel() is False


def test_g03_a_plan_that_is_ended() -> None:
    pc, events = Switch(), []
    countdown = PowerCountdown(pc, events.append, seconds=1)
    at = planned(countdown, "shut_down", 2.5)
    assert countdown.cancel() is True and countdown.cancel() is False
    wait_until(lambda: kinds(events) == [("countdown", f"{at:%H:%M}"), ("countdown_close", "")], 1)
    time.sleep(3)
    assert pc.done == [] and len(events) == 2


@pytest.mark.parametrize("second", ["later", "now"])
def test_g03_a_new_plan_takes_the_place_of_the_old_one(second: str) -> None:
    pc, events = Switch(), []
    countdown = PowerCountdown(pc, events.append, seconds=1)
    planned(countdown, "shut_down", 2.2)
    planned(countdown, "restart", 3.2) if second == "later" else countdown.start("restart")
    time.sleep(4.5)
    assert [a for a, _ in pc.done] == ["restart"] and countdown.running is False
    assert events[-1]["type"] == "countdown_close" and events[-2]["text"] == "Restarting" and events[-2]["at"] == ""


@pytest.mark.parametrize("left", [0.6, 0, -20])
def test_g03_hardly_any_time_left(left: float) -> None:
    """The yes took so long. The owner still gets the whole countdown."""
    pc, events = Switch(), []
    countdown = PowerCountdown(pc, events.append, seconds=1.5)          # type: ignore[arg-type]
    began = time.monotonic()
    planned(countdown, "shut_down", left)
    wait_until(lambda: countdown.running, 0.5)
    assert kinds(events)[-1] == ("countdown", "")
    wait_until(lambda: pc.done, 4)
    assert 1.4 < pc.done[0][1] - began < 2.4


class LaterClock:
    """The clock of the PC as power.py reads it. A test sets it forward, as sleep does."""

    def __init__(self, patch: pytest.MonkeyPatch) -> None:
        import jarvis.power as power
        self.ahead = ahead = [0.0]

        class Later(datetime):
            @classmethod
            def now(cls, tz: Any = None) -> datetime:
                return datetime.now(tz) + timedelta(seconds=ahead[0])

        if hasattr(power, "datetime"):
            patch.setattr(power, "datetime", Later)
        if hasattr(power, "time"):
            patch.setattr(power, "time", SimpleNamespace(**{**vars(time), "time": lambda: time.time() + ahead[0]}))


@pytest.mark.parametrize("late, asleep", [(40, False), (75, True)])
def test_g03_the_pc_was_asleep(monkeypatch: pytest.MonkeyPatch, late: float, asleep: bool) -> None:
    """Nobody wants the PC to shut down right after they have opened it again."""
    clock, pc, events = LaterClock(monkeypatch), Switch(), []
    countdown = PowerCountdown(pc, events.append, seconds=1)
    at = planned(countdown, "shut_down", 2.5)
    clock.ahead[0] = 2.5 + late
    if asleep:
        wait_until(lambda: events[-1]["type"] != "countdown", 25)
        wait_until(lambda: len(events) == 3, 1)
        assert {"type": "hint", "text": f"The PC was asleep at {at:%H:%M}, so it stays on."} in events and {"type": "countdown_close"} in events
        time.sleep(1.5)
        assert pc.done == [] and countdown.running is False and countdown.cancel() is False
    else:
        wait_until(lambda: pc.done, 25)
        assert kinds(events)[1:] == [("countdown", ""), ("countdown_close", "")] or kinds(events)[1:] == [("countdown", "")]


def test_g03_30_seconds_unless_told_otherwise() -> None:
    events: list[dict[str, Any]] = []
    countdown = PowerCountdown(Switch(), events.append)
    countdown.start("restart")
    try:
        assert events[0]["seconds"] == 30
    finally:
        countdown.cancel()


def test_g03_stopping_at_the_last_moment_is_one_or_the_other() -> None:
    """`cancel` says True only when nothing will happen any more."""
    for n in range(12):
        pc = Switch()
        countdown = PowerCountdown(pc, lambda e: None, seconds=0.1)
        countdown.start("shut_down")
        threading.Event().wait(0.094 + n / 1000)
        stopped = countdown.cancel()
        time.sleep(0.1)
        assert stopped is (pc.done == [])
