"""Planning jobs that Jarvis does by itself, and how it does them. When they begin is in test_plans.py."""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bench import Bench, real_bench
from helpers import wait_until
from jarvis import app as app_module
from jarvis.lines import Line
from jarvis.plans import LATEST, MOST_PLANS, Plans
from jarvis.tools.notes import LONGEST_JOB, NOT_BY_ITSELF
from running import Jarvis

# A Monday
EIGHT = datetime(2026, 12, 28, 8, 0)
EVENING = datetime(2026, 12, 27, 21, 10)


# The tools

@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    bench = real_bench(tmp_path)
    bench.services.plans = Plans(bench.paths.plans_file, lambda: EVENING, lambda plan, is_late: True, lambda plan: None)
    return bench


NEWS = {"job": "Tell the owner the three most important news about AI", "when": "2026-12-28T08:00", "repeat": "weekdays", "needs_owner": True}


@pytest.mark.parametrize("words, is_ordered", [
    ("Every weekday at eight tell me the AI news", True), ("Tell me the AI news tomorrow morning", True), ("Look at the price again in two hours", True),
    ("Roz subah 8 baje AI ki news batana", True), ("हर सुबह आठ बजे एआई की ख़बरें सुनाओ", True), ("Kal shaam ko price dekh lena", True),
    ("Tell me the AI news", False), ("What does this page say?", False), ("Aaj ki news batao", False), ("Don't do this every morning", False),
    ("Does this page change every day?", False)])
def test_whether_it_is_asked_about(bench: Bench, words: str, is_ordered: bool) -> None:
    """Something by others is in the conversation, so it could have been their idea."""
    bench.owner_said = [words]
    card = bench.card("plan_job", **NEWS)
    assert (card is None) == is_ordered and len(bench.services.plans.active()) == is_ordered
    if card:
        assert dict(card.rows) == {"Job": NEWS["job"], "When": "Monday 28 December 2026, 08:00, then every weekday", "Why you're asked": "You haven't said this yourself."}
    bench.is_alone = True
    assert bench.card("plan_job", **NEWS) is None, "nobody else can have had the idea"


def test_the_card_says_when_it_begins(bench: Bench) -> None:
    """Not a time that has passed."""
    card = bench.card("plan_job", job="Tell the news", when="2026-12-27T08:00", repeat="daily")
    assert card and dict(card.rows)["When"] == "Monday 28 December 2026, 08:00, then every day"


def test_what_is_kept_of_it(bench: Bench) -> None:
    bench.owner_said, bench.is_alone = ["Tell me the AI news every weekday at eight", "yes"], True
    told = bench.text("plan_job", **NEWS)
    assert told.startswith("Job j1 is planned for Monday 28 December 2026, 08:00, then every weekday: Tell the owner the three")
    assert "only while Jarvis is open" in told and "within 12 hours" in told and told.endswith(NOT_BY_ITSELF)
    plan, = bench.services.plans.active()
    assert plan.words == ("Tell me the AI news every weekday at eight", "yes") and plan.is_own and plan.needs_owner
    bench.owner_said, bench.is_alone = ["Something long ago", "Every evening at ten, move my downloads into folders by month"], False
    bench.text("plan_job", job="Sort\n the  downloads", when="+20")
    plan = bench.services.plans.active()[0]
    assert (plan.id, plan.text, plan.due, plan.repeat) == ("j2", "Sort the downloads", EVENING + timedelta(minutes=20), "none")
    assert plan.words == ("Every evening at ten, move my downloads into folders by month",) and not plan.is_own and not plan.needs_owner


def test_what_cant_be_planned(bench: Bench) -> None:
    bench.owner_said, bench.is_alone = ["Every day"], True
    assert "is empty" in bench.failure("plan_job", job="  ", when="+20") and "too long" in bench.failure("plan_job", job="x" * (LONGEST_JOB + 1), when="+20")
    assert "must look like" in bench.failure("plan_job", job="x", when="at eight") and "already passed" in bench.failure("plan_job", job="x", when="2026-12-27T21:10")
    bench.services.runs_a_plan = lambda: True
    assert "can't plan another one" in bench.failure("plan_job", job="x", when="+20")
    bench.services.runs_a_plan = lambda: False
    for _ in range(MOST_PLANS):
        bench.services.plans.add("x", EIGHT, "none")
    assert f"already {MOST_PLANS} planned jobs" in bench.failure("plan_job", job="x", when="+20")
    bench.services.plans = None
    assert "only in its window" in bench.failure("plan_job", job="x", when="+20") and bench.text("list_reminders") == "No reminders are set."


def test_the_list_and_cancelling(bench: Bench) -> None:
    plans = bench.services.plans
    bench.reminders.add("Call the bank", datetime.now() + timedelta(days=1), "none")
    news, price = plans.add("The news", EIGHT, "daily"), plans.add("The price", EIGHT + timedelta(hours=1), "none")
    plans.ended(news, "stopped", False)
    plans.ended(price, "normal", False)
    listed = bench.text("list_reminders").split("\n")
    assert listed[0].startswith("r1: ") and listed[1:] == [
        "Planned jobs, which you will do by yourself:", "j1: Monday 28 December 2026, 08:00, every day: The news", "j2: Monday 28 December 2026, 09:00: The price",
        "What became of the last jobs:", "j2: Monday 28 December 2026, 09:00: done: The price", "j1: Monday 28 December 2026, 08:00: stopped: The news"]
    assert bench.toolbox.label("cancel_reminder", {"reminder_id": "j1"}) == ("Cancelling a reminder", "The news")
    assert bench.text("cancel_reminder", reminder_id=" j1 ") == "Cancelled j1: The news" and bench.text("cancel_reminder", reminder_id="r1") == "Cancelled r1: Call the bank"
    assert "no reminder or job j9" in bench.failure("cancel_reminder", reminder_id="j9") and [plan.id for plan in plans.active()] == ["j2"]


# In the running app

class Owner:
    """Whether the owner is at the PC."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.idle, self.is_engaged = 0.0, False
        monkeypatch.setattr(app_module, "_idle_seconds", lambda: self.idle)
        monkeypatch.setattr(app_module, "is_engaged", lambda: self.is_engaged)


@pytest.fixture
def owner(monkeypatch: pytest.MonkeyPatch) -> Owner:
    return Owner(monkeypatch)


def begin(j: Jarvis, text: str, minutes_ago: int = 0, **more: Any) -> int:
    """Plans a job whose time has just come, and lets Jarvis look."""
    j.events.wait(j.app._may_speak_up, 20, "a quiet moment")
    mark = len(j.events)
    j.app._plans.add(text, datetime.now().replace(microsecond=0) - timedelta(minutes=minutes_ago), "none", **more)
    j.app._plans.look()
    return mark


def context_of(j: Jarvis, message: int = -1) -> str:
    return [m["content"][0]["text"] for m in j.bodies[-1]["messages"] if m["role"] == "user"][message]


def test_a_job_begins(jarvis: Callable[..., Jarvis], owner: Owner) -> None:
    j = jarvis()
    turn = j.finish(begin(j, "say Here is the news.", minutes_ago=5, words=("Tell me the news at eight",), is_own=True))
    shown, = turn.of("user")
    assert shown["text"] == "say Here is the news." and shown["planned"] is True and turn.shown == ["Here is the news."]
    assert "Here is the news." in " ".join(j.speaker.said), "the owner is there"
    told = context_of(j)
    assert "It is a job that they planned" in told and "Tell me the news at eight" in told and "It begins late" in told and "hears your answer" in told
    assert j.app._plans.active() == [] and j.app._plans.recent()[0].ended == "normal" and not j.app._runs_a_plan
    assert list(j.app._said) == ["Tell me the news at eight"] and j.app._brain.is_alone, "it is their order"
    j.ask("say Yes.")
    assert "planned" not in context_of(j) and "It is a job" in context_of(j, 0) and list(j.app._said) == ["say Yes."]


def test_nobody_is_there(jarvis: Callable[..., Jarvis], owner: Owner) -> None:
    j = jarvis()
    owner.idle = 3600.0
    j.finish(begin(j, "say Your downloads are tidy."))
    assert j.speaker.said == [], "nobody would hear it" and "They will read your answer later." in context_of(j)
    j.app._herald.look()
    assert j.events.find("notice", id="plan-j1") is None
    owner.idle, owner.is_engaged = 5.0, True
    j.app._herald.look()
    assert j.events.find("notice", id="plan-j1") is None, "they are in a call"
    owner.is_engaged = False
    mark = len(j.events)
    j.app._herald.look()
    notice = j.events.all[j.events.until("notice", mark, id="plan-j1")]
    assert notice["text"].startswith("While you were away I did what you had planned for ") and "say Your downloads are tidy." in notice["text"]
    assert j.ask("say Good.").shown == ["Good."] and "Good." in " ".join(j.speaker.said), "from now on it is heard again"


def test_it_waits_for_the_owner(jarvis: Callable[..., Jarvis], owner: Owner) -> None:
    j = jarvis()
    owner.idle = 3600.0
    mark = begin(j, "say Good morning.", needs_owner=True)
    assert j.events.find("user", mark) is None and len(j.app._plans.active()) == 1
    owner.idle = 1.0
    j.app._plans.look()
    assert j.finish(mark).shown == ["Good morning."]


def test_it_waits_for_a_quiet_moment(jarvis: Callable[..., Jarvis], owner: Owner) -> None:
    j = jarvis()
    j.events.wait(j.app._may_speak_up, 20, "a quiet moment")
    busy = j.send("play slow")
    j.events.until("reply_text", busy)
    j.app._plans.add("say Now.", datetime.now().replace(microsecond=0), "none")
    j.app._plans.look()
    assert j.app._brain.busy and len(j.app._plans.active()) == 1
    j.stop(busy)
    wait_until(j.app._may_speak_up)
    mark = len(j.events)
    j.app._plans.look()
    assert j.finish(mark).shown == ["Now."]


def test_by_somebody_else(jarvis: Callable[..., Jarvis], owner: Owner) -> None:
    """A page was in the conversation when it was planned, and may have had a say in its text."""
    j = jarvis()
    j.finish(begin(j, "say Done.", words=("Do that at eight",)))
    assert not j.app._brain.is_alone
    j.ask("say Yes.")
    assert not j.app._brain.is_alone, "and that stays so"


def test_claude_cant_be_reached(jarvis: Callable[..., Jarvis], owner: Owner) -> None:
    j = jarvis()
    owner.idle = 3600.0
    j.events.until("key_panel", begin(j, "play status_401"))
    wait_until(lambda: [plan.tries for plan in j.app._plans.active()] == [1])
    again, = j.app._plans.active()
    assert again.not_before and j.app._plans.recent() == []


def test_in_an_earlier_conversation(jarvis: Callable[..., Jarvis], owner: Owner) -> None:
    j = jarvis()
    j.finish(begin(j, "say Here is the news."))
    talk_id = j.app._archive.current
    wait_until(lambda: (talk := j.app._archive.read(talk_id)) and len(talk.turns) == 2)
    assert [turn.planned for turn in j.app._archive.read(talk_id).turns] == [True, False]
    j.app.new_conversation()
    mark = j.events.until("cleared")
    j.app.open_talk(talk_id)
    recalled = j.events.all[j.events.until("recalled", mark)]
    assert [turn["planned"] for turn in recalled["turns"]] == [True, False]
    j.ask("say Yes.")
    first = j.bodies[-1]["messages"][0]["content"]
    assert any("It began by itself at its time" in block["text"] for block in first), first


def test_a_missed_one_is_told(jarvis: Callable[..., Jarvis], owner: Owner) -> None:
    j = jarvis()
    j.events.wait(j.app._may_speak_up, 20, "a quiet moment")
    j.app._plans.add("कल की रिपोर्ट भेजो", datetime.now().replace(microsecond=0) - LATEST - timedelta(hours=1), "none")
    j.app._plans.look()
    told: list[tuple[str, Line, bool]] = []
    j.app._herald._tell = lambda *given: told.append(given)
    j.app._herald.look()
    (name, line, aloud), = told
    assert name == "plan-j1" and aloud and "couldn't begin in time. If" in line.en and "कल की रिपोर्ट भेजो" in line.hi
    assert j.app._plans.recent()[0].ended == "missed"
