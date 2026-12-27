"""When the jobs begin that Jarvis does by itself, and what becomes of them. Planning one and doing it is in test_planned_jobs.py."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from jarvis import plans as plans_module
from jarvis.plans import AGAIN_AFTER, LATEST, MOST_TRIES, RUNS_KEPT, PlannedJob, Plans, about_the_job
from jarvis.store import SaveError

# A Monday
EIGHT = datetime(2026, 12, 28, 8, 0)
EVENING = datetime(2026, 12, 27, 21, 10)


class Clockwork:
    """The jobs with a clock of their own, and what became of them."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.time = EVENING
        self.is_free = True
        self.owner_is_there = True
        self.begun: list[tuple[PlannedJob, bool]] = []
        self.missed: list[PlannedJob] = []
        self.start()

    def start(self) -> Plans:
        self.plans = Plans(self.path, lambda: self.time, self._begin, self.missed.append)
        return self.plans

    def _begin(self, plan: PlannedJob, is_late: bool) -> bool:
        if not self.is_free or (plan.needs_owner and not self.owner_is_there):
            return False
        self.begun.append((plan, is_late))
        return True

    def look_at(self, time: datetime) -> list[str]:
        """The texts of the jobs that begin when it looks at this time."""
        self.time, before = time, len(self.begun)
        self.plans.look()
        return [plan.text for plan, _ in self.begun[before:]]

    def due(self) -> list[tuple[str, datetime]]:
        return [(plan.id, plan.due) for plan in self.plans.active()]


@pytest.fixture
def clock(tmp_path: Path) -> Clockwork:
    return Clockwork(tmp_path / "plans.json")


def test_once(clock: Clockwork) -> None:
    clock.plans.add("Look at the price", EIGHT, "none")
    clock.start()                                       # it survives a restart
    assert clock.look_at(EIGHT - timedelta(seconds=1)) == [] and clock.look_at(EIGHT) == ["Look at the price"]
    assert clock.begun[0][1] is False and clock.due() == [] and clock.look_at(EIGHT + timedelta(minutes=1)) == []
    clock.plans.ended(clock.begun[0][0], "normal", False)
    assert [(run.id, run.due, run.ended) for run in clock.start().recent()] == [("j1", EIGHT, "normal")]


def test_again_and_again(clock: Clockwork) -> None:
    clock.plans.add("The news", EIGHT, "weekdays", ("Every weekday at eight, tell me the news",), True, True)
    days = [EIGHT + timedelta(days=n) for n in range(8)]
    assert [clock.look_at(day) for day in days] == [["The news"]] * 5 + [[], [], ["The news"]]
    plan = clock.start().active()[0]
    assert (plan.due, plan.first, plan.made, plan.repeat) == (EIGHT + timedelta(days=8), EIGHT, EVENING, "weekdays")
    assert plan.words == ("Every weekday at eight, tell me the news",) and plan.is_own and plan.needs_owner


def test_a_first_time_that_has_passed(clock: Clockwork) -> None:
    assert clock.plans.add("The news", EVENING.replace(hour=8), "daily").due == EVENING.replace(hour=8) + timedelta(days=1)


def test_while_jarvis_is_busy(clock: Clockwork) -> None:
    clock.plans.add("The news", EIGHT, "daily")
    clock.is_free = False
    assert clock.look_at(EIGHT) == [] and clock.due() == [("j1", EIGHT)]
    clock.is_free = True
    assert clock.look_at(EIGHT + timedelta(minutes=20)) == ["The news"] and clock.begun[0][1] is True
    assert clock.due() == [("j1", EIGHT + timedelta(days=1))]


def test_one_that_waits_for_the_owner(clock: Clockwork) -> None:
    """It holds up none of the others."""
    clock.plans.add("Tell the news", EIGHT, "none", needs_owner=True)
    clock.plans.add("Tidy the downloads", EIGHT + timedelta(minutes=1), "none")
    clock.owner_is_there = False
    assert clock.look_at(EIGHT + timedelta(minutes=2)) == ["Tidy the downloads"]
    clock.owner_is_there = True
    assert clock.look_at(EIGHT + timedelta(hours=2)) == ["Tell the news"] and clock.due() == []


def test_two_at_the_same_time(clock: Clockwork) -> None:
    clock.plans.add("One", EIGHT, "none")
    clock.plans.add("Two", EIGHT, "none")
    assert (clock.look_at(EIGHT), clock.look_at(EIGHT)) == (["One"], ["Two"])


def test_after_days_without_the_pc(clock: Clockwork) -> None:
    """Only a time of the last twelve hours is made up for."""
    clock.plans.add("The news", EIGHT, "daily")
    clock.plans.add("Look at the price", EIGHT, "none")
    clock.plans.add("Every Monday", EIGHT, "weekly")
    assert clock.look_at(EIGHT + timedelta(days=3, hours=2)) == ["The news"]
    (plan, is_late), = clock.begun
    assert is_late and plan.due == EIGHT + timedelta(days=3), "the one of today, not the one of three days ago"
    clock.look_at(clock.time)
    assert [gone.text for gone in clock.missed] == ["Look at the price", "Every Monday"], "of a daily one, the next is never far"
    assert [(run.id, run.due, run.ended) for run in clock.plans.recent()] == [("j3", EIGHT, "missed"), ("j2", EIGHT, "missed")]
    assert clock.due() == [("j1", EIGHT + timedelta(days=4)), ("j3", EIGHT + timedelta(days=7))]
    assert clock.look_at(EIGHT + timedelta(days=5) - timedelta(hours=1)) == [] and clock.due()[0] == ("j1", EIGHT + timedelta(days=5)), "eleven at night is too late for eight"
    assert LATEST < timedelta(days=1), "otherwise two times of a daily one could count"


def test_when_claude_cant_be_reached(clock: Clockwork) -> None:
    clock.plans.add("The news", EIGHT, "daily")
    time = EIGHT
    for n in range(MOST_TRIES):
        assert clock.look_at(time - timedelta(seconds=1)) == [] and clock.look_at(time) == ["The news"], n
        assert clock.plans.ended(clock.begun[-1][0], "problem", True) == (n + 1 == MOST_TRIES)
        clock.start()                                   # it is still known after a restart
        time += AGAIN_AFTER
    assert clock.look_at(time + timedelta(hours=1)) == [] and clock.due() == [("j1", EIGHT + timedelta(days=1))]
    assert [(run.due, run.ended) for run in clock.plans.recent()] == [(EIGHT, "problem")]


def test_what_has_begun_isnt_done_twice(clock: Clockwork) -> None:
    """Claude broke off half-way, so something may have been done already."""
    clock.plans.add("Send the report", EIGHT, "none")
    clock.look_at(EIGHT)
    assert clock.plans.ended(clock.begun[0][0], "problem", False)
    assert clock.due() == [] and clock.plans.recent()[0].ended == "problem"


def test_cancelled(clock: Clockwork) -> None:
    clock.plans.add("The news", EIGHT, "daily")
    clock.look_at(EIGHT)
    clock.plans.ended(clock.begun[0][0], "problem", True)
    assert len(clock.due()) == 2, "the one that is tried again, and the one of tomorrow"
    assert clock.plans.cancel("j1").text == "The news" and clock.due() == [] and clock.start().active() == []
    assert clock.plans.cancel("j1") is None and clock.plans.add("Next", EIGHT + timedelta(days=1), "none").id == "j2", "no id is used twice"


def test_cancelled_while_it_runs(clock: Clockwork) -> None:
    clock.plans.add("The news", EIGHT, "daily")
    clock.look_at(EIGHT)
    clock.plans.cancel("j1")
    assert clock.plans.ended(clock.begun[0][0], "problem", True) and clock.due() == [], "it isn't tried again"


def test_cancelled_while_it_begins(clock: Clockwork) -> None:
    clock.plans.add("The news", EIGHT, "daily")
    begin = clock.plans._begin
    clock.plans._begin = lambda plan, is_late: bool(clock.plans.cancel(plan.id)) and begin(plan, is_late)
    assert clock.look_at(EIGHT) == ["The news"] and clock.due() == []


def test_the_pc_stays_awake_for_it(clock: Clockwork, monkeypatch: pytest.MonkeyPatch) -> None:
    """The thread looks and keeps it awake. A job that never ends keeps it awake for an hour at most."""
    looked = threading.Event()
    kept: list[bool] = []
    monkeypatch.setattr(plans_module, "EVERY", 0.01)
    monkeypatch.setattr(plans_module, "_reset_idle_time", lambda: kept.append(True) or looked.set())
    clock.time = EIGHT
    clock.plans.add("The news", EIGHT - timedelta(minutes=1), "none")
    clock.plans.start()
    assert looked.wait(10) and len(clock.begun) == 1
    clock.plans.ended(clock.begun[0][0], "normal", False)
    assert clock.plans._stays_awake_until == 0.0
    clock.plans.stop()
    clock.plans.threads[0].join(10)
    assert not clock.plans.threads[0].is_alive()
    clock.is_free = False
    clock.start().add("The price", EIGHT - timedelta(minutes=1), "none")
    clock.plans.look()
    assert clock.plans._stays_awake_until == 0.0, "it couldn't begin"


def test_only_the_last_runs_are_kept(clock: Clockwork) -> None:
    clock.plans.add("The news", EIGHT, "daily")
    for n in range(RUNS_KEPT + 3):
        clock.look_at(EIGHT + timedelta(days=n))
        clock.plans.ended(clock.begun[-1][0], "normal", False)
    runs = clock.start().recent()
    assert len(runs) == RUNS_KEPT and runs[0].due == EIGHT + timedelta(days=RUNS_KEPT + 2)


GOOD = {"id": "j7", "text": "x", "due": "2026-12-28T08:00", "repeat": "none", "first": "2026-12-28T08:00", "made": "2026-12-27T21:10"}


@pytest.mark.parametrize("content", ["{", "[]", '{"plans": 5}', '{"plans": [5]}', json.dumps({"plans": [GOOD | {"repeat": "hourly"}]}),
                                     json.dumps({"plans": [GOOD | {"due": "tomorrow"}]}), json.dumps({"plans": [GOOD | {"words": "x"}]}),
                                     json.dumps({"plans": [GOOD | {"tries": "2"}]}), json.dumps({"plans": [], "runs": [{"id": "j1"}]})])
def test_a_damaged_file(tmp_path: Path, content: str) -> None:
    path = tmp_path / "plans.json"
    path.write_text(content)
    plans = Clockwork(path).plans
    assert plans.trouble.trouble == "damaged" and plans.active() == [] and (tmp_path / plans.trouble.set_aside).read_text() == content


def test_a_file_with_little_in_it(tmp_path: Path) -> None:
    path = tmp_path / "plans.json"
    path.write_text(json.dumps({"plans": [GOOD]}))
    plans = Clockwork(path).plans
    (plan,) = plans.active()
    assert plan.words == () and not plan.is_own and not plan.needs_owner and plans.add("y", EIGHT, "none").id == "j8"


def test_when_nothing_can_be_saved(clock: Clockwork, monkeypatch: pytest.MonkeyPatch) -> None:
    clock.plans.add("The news", EIGHT, "daily")

    def fail(path: Path, value: Any) -> None:
        raise SaveError("The disk is full.")

    monkeypatch.setattr("jarvis.plans.write_json", fail)
    told: list[str] = []
    clock.plans.on_save_error = told.append
    for change in (lambda: clock.plans.add("x", EIGHT, "none"), lambda: clock.plans.cancel("j1")):
        with pytest.raises(SaveError):
            change()
    assert clock.due() == [("j1", EIGHT)] and told == []
    assert clock.look_at(EIGHT) == ["The news"] and told == ["The disk is full."] and clock.look_at(EIGHT) == [], "not twice, whatever the file says"


# What Claude is told

def test_about_the_job() -> None:
    plan = PlannedJob("j1", "Tell me the news about AI", EIGHT, "weekdays", EIGHT, EVENING, ("Every weekday at eight,\ntell me the AI news", "yes"))
    told = about_the_job(plan, EIGHT, False, True)
    assert told == ("This isn't the owner speaking now. It is a job that they planned earlier, on Sunday 27 December 2026, 21:10. "
                    "It was due on Monday 28 December 2026, 08:00 and comes every weekday. "
                    'What they said then: "Every weekday at eight, tell me the AI news / yes" The owner is at the PC and hears your answer.')
    late = about_the_job(PlannedJob("j1", "x", EIGHT, "none", EIGHT, EVENING), EIGHT + timedelta(hours=2), True, False)
    assert "08:00. It begins late" in late and "Now it is 10:00." in late and "They will read your answer later." in late and "What they said" not in late
