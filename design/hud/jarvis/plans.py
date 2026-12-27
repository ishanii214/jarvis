"""Jobs that Jarvis does by itself at a time the owner has chosen, such as the news every weekday at eight."""

from __future__ import annotations

import ctypes
import re
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, get_args

from jarvis import log
from jarvis.reminders import LATE, REPEATS, Repeat, next_time, parse_time, spelled_out, written
from jarvis.store import SaveError, read_json, write_json

if TYPE_CHECKING:
    from pathlib import Path

EVERY = 5.0
# Whoever is back later than that would rather have the next one than the one that is over.
LATEST = timedelta(hours=12)
# When Claude couldn't be reached at all, because the network was still missing after the PC had slept, for example.
AGAIN_AFTER = timedelta(minutes=5)
MOST_TRIES = 3
# The owner is told when one of these was missed. The next of the others comes within a day.
RARE = ("none", "weekly", "monthly", "yearly")
MOST_PLANS = 30
RUNS_KEPT = 10
LONGEST_WORDS = 500
# For as long as a job runs, but at most so many seconds, the PC doesn't go to sleep.
LONGEST_AWAKE = 3600.0
ES_SYSTEM_REQUIRED = 1


@dataclass(frozen=True)
class PlannedJob:
    """first: the time that was chosen at the beginning. words: how the owner has asked for it. When its time comes,
    they count as their order. is_own: nothing by others was in the conversation then, so nobody else can have had a say
    in its text. needs_owner: it is something to tell them, and waits until they are at the PC. not_before: when it is
    tried again."""

    id: str
    text: str
    due: datetime
    repeat: Repeat
    first: datetime
    made: datetime
    words: tuple[str, ...] = ()
    is_own: bool = False
    needs_owner: bool = False
    tries: int = 0
    not_before: datetime | None = None


@dataclass(frozen=True)
class Run:
    """What became of a job. ended: how its request ended, or "missed"."""

    id: str
    text: str
    due: datetime
    ended: str


@dataclass(frozen=True)
class _State:
    next: int = 1
    plans: tuple[PlannedJob, ...] = ()
    runs: tuple[Run, ...] = ()


class Plans:
    """Times are clock times on this PC. The thread `plans` looks every few seconds whether something can begin."""

    def __init__(
        self,
        path: Path,
        now: Callable[[], datetime],
        begin: Callable[[PlannedJob, bool], bool],
        missed: Callable[[PlannedJob], None],
    ) -> None:
        """begin: begins a job, and gets to know whether it is late. False: it can't begin now, for example because the
        owner is talking with Jarvis. missed: its time has gone by for good."""
        self.now = now
        self.on_save_error: Callable[[str], None] = lambda text: None
        self._path = path
        self._begin = begin
        self._missed = missed
        self._lock = threading.Lock()
        self._cancelled: set[str] = set()
        self._stays_awake_until = 0.0
        self._is_stopping = threading.Event()
        self.threads = (threading.Thread(target=self._run, name="plans", daemon=True),)
        self.trouble = read_json(path, _parse, _State())
        self._state: _State = self.trouble.value

    def add(
        self,
        text: str,
        due: datetime,
        repeat: Repeat,
        words: Sequence[str] = (),
        is_own: bool = False,
        needs_owner: bool = False,
    ) -> PlannedJob:
        """A repeating one whose first time has passed starts with the next one that fits."""
        now = self.now().replace(microsecond=0)
        first = due
        if repeat != "none":
            due = next_time(first, repeat, now)
        with self._lock:
            state = self._state
            plan = PlannedJob(f"j{state.next}", text, due, repeat, first, now, tuple(words), is_own, needs_owner)
            new = replace(state, next=state.next + 1, plans=(*state.plans, plan))
            self._save(new)
            self._state = new
        return plan

    def active(self) -> list[PlannedJob]:
        return sorted(self._state.plans, key=lambda plan: plan.due)

    def recent(self) -> list[Run]:
        """What became of the last ones, newest first."""
        return list(reversed(self._state.runs))

    def cancel(self, plan_id: str) -> PlannedJob | None:
        with self._lock:
            state = self._state
            found = [plan for plan in state.plans if plan.id == plan_id]
            if not found:
                return None
            new = replace(state, plans=tuple(plan for plan in state.plans if plan.id != plan_id))
            self._save(new)
            self._state = new
            self._cancelled.add(plan_id)
        return found[0]

    def start(self) -> None:
        self.threads[0].start()

    def stop(self) -> None:
        self._is_stopping.set()

    def _run(self) -> None:
        # Whether the owner is in a call is asked for through COM.
        ctypes.WinDLL("ole32").CoInitialize(None)
        while not self._is_stopping.wait(EVERY):
            try:
                self.look()
                if time.monotonic() < self._stays_awake_until:
                    _reset_idle_time()
            except Exception:
                log.error("plans")

    def look(self) -> None:
        """Begins the first job that can begin. While it runs, Jarvis isn't free for the next one."""
        now = self.now()
        for plan in self.active():
            if (plan.not_before or plan.due) > now:
                continue
            due = _time_that_counts(plan, now)
            if due and due <= now:
                # Before it begins, because it may have ended when this comes back.
                self._stays_awake_until = time.monotonic() + LONGEST_AWAKE
                if self._begin(replace(plan, due=due), now - due > LATE):
                    self._change(lambda state, old=plan: _moved_on(state, old, now))
                    return
                self._stays_awake_until = 0.0
            elif plan.repeat in RARE:
                self._change(lambda state, old=plan: _over(state, old, now))
                self._missed(plan)
            else:
                self._change(lambda state, old=plan: _moved_on(state, old, now))

    def ended(self, plan: PlannedJob, how: str, got_nowhere: bool) -> bool:
        """how: how the request ended. got_nowhere: Claude couldn't be reached, so nothing has been done yet. Returns
        whether that was all. Otherwise it is tried once more."""
        self._stays_awake_until = 0.0
        may_try = plan.tries + 1 < MOST_TRIES and plan.id not in self._cancelled
        if how == "problem" and got_nowhere and may_try:
            later = self.now().replace(microsecond=0) + AGAIN_AFTER
            again = replace(plan, repeat="none", tries=plan.tries + 1, not_before=later)
            self._change(lambda state: replace(state, plans=(*state.plans, again)))
            return False
        self._change(lambda state: replace(state, runs=_with(state.runs, plan, how)))
        return True

    def _change(self, change: Callable[[_State], _State]) -> None:
        """For what happens by itself, so that nobody waits for an error."""
        trouble = ""
        with self._lock:
            self._state = change(self._state)
            try:
                self._save(self._state)
            except SaveError as error:
                trouble = str(error)
        if trouble:
            self.on_save_error(trouble)

    def _save(self, state: _State) -> None:
        if self.trouble.trouble == "locked":
            raise SaveError(
                "Nothing can be saved, because the file with the planned jobs was in use by another program "
                "when Jarvis started. Jarvis has to be started again."
            )
        plans = [_describe(plan) for plan in state.plans]
        runs = [{"id": run.id, "text": run.text, "due": written(run.due), "ended": run.ended} for run in state.runs]
        write_json(self._path, {"format": 1, "next": state.next, "plans": plans, "runs": runs})


def about_the_job(plan: PlannedJob, now: datetime, is_late: bool, is_there: bool) -> str:
    """What Claude is told above the text of a job when it begins."""
    said = " ".join(" / ".join(plan.words).split())
    again = f" and comes {REPEATS[plan.repeat]}" if REPEATS[plan.repeat] else ""
    parts = [
        "This isn't the owner speaking now. It is a job that they planned earlier, "
        f"on {spelled_out(plan.made)}. It was due on {spelled_out(plan.due)}{again}.",
        f'What they said then: "{said[:LONGEST_WORDS]}"' if said else "",
        f"It begins late, because the PC was off or Jarvis was busy. Now it is {now:%H:%M}." if is_late else "",
        "The owner is at the PC and hears your answer."
        if is_there
        else "The owner isn't at the PC, or is in a call. They will read your answer later.",
    ]
    return " ".join(filter(None, parts))


def _reset_idle_time() -> None:
    """Windows goes to sleep after some time without a key press, also in the middle of a job."""
    ctypes.windll.kernel32.SetThreadExecutionState(ES_SYSTEM_REQUIRED)


def _time_that_counts(plan: PlannedJob, now: datetime) -> datetime | None:
    """When the PC was off for days, only a time of the last hours is made up for. None: there is none any more."""
    if now - plan.due <= LATEST:
        return plan.due
    return None if plan.repeat == "none" else next_time(plan.first, plan.repeat, now - LATEST)


def _moved_on(state: _State, plan: PlannedJob, now: datetime) -> _State:
    """Compared as a whole: one that is tried again has the same id as the one that comes back tomorrow."""
    left = tuple(other for other in state.plans if other != plan)
    if plan.repeat != "none" and len(left) < len(state.plans):
        left = (*left, replace(plan, due=next_time(plan.first, plan.repeat, now)))
    return replace(state, plans=left)


def _over(state: _State, plan: PlannedJob, now: datetime) -> _State:
    return replace(_moved_on(state, plan, now), runs=_with(state.runs, plan, "missed"))


def _with(runs: tuple[Run, ...], plan: PlannedJob, how: str) -> tuple[Run, ...]:
    return (*runs, Run(plan.id, plan.text, plan.due, how))[-RUNS_KEPT:]


def _describe(plan: PlannedJob) -> dict[str, Any]:
    return {
        "id": plan.id,
        "text": plan.text,
        "due": written(plan.due),
        "repeat": plan.repeat,
        "first": written(plan.first),
        "made": written(plan.made),
        "words": list(plan.words),
        "is_own": plan.is_own,
        "needs_owner": plan.needs_owner,
        "tries": plan.tries,
        "not_before": written(plan.not_before) if plan.not_before else "",
    }


def _parse(value: Any) -> _State:
    if not isinstance(value, dict) or not isinstance(value.get("plans"), list):
        raise ValueError("the list of planned jobs is missing")
    runs = value.get("runs", [])
    if not isinstance(runs, list):
        raise ValueError("runs has to be a list")
    plans = tuple(_parse_plan(item) for item in value["plans"])
    past = tuple(_parse_run(item) for item in runs)
    used = [int(match[1]) for known in (*plans, *past) if (match := re.fullmatch(r"j(\d+)", known.id))]
    kept = value.get("next")
    first_free = max([1, *(number + 1 for number in used), kept if type(kept) is int else 1])
    return _State(first_free, plans, past[-RUNS_KEPT:])


def _parse_plan(item: Any) -> PlannedJob:
    plan_id, text, due, repeat, first, made = _texts(item, "id", "text", "due", "repeat", "first", "made")
    words, tries, not_before = item.get("words", []), item.get("tries", 0), item.get("not_before", "")
    if repeat not in get_args(Repeat):
        raise ValueError("a planned job repeats in a way that isn't known")
    if not isinstance(words, list) or not all(isinstance(said, str) for said in words) or type(tries) is not int:
        raise ValueError("a planned job has words or tries that can't be read")
    return PlannedJob(
        plan_id,
        text,
        parse_time(due),
        repeat,
        parse_time(first),
        parse_time(made),
        tuple(words),
        item.get("is_own") is True,
        item.get("needs_owner") is True,
        tries,
        parse_time(str(not_before)) if not_before else None,
    )


def _parse_run(item: Any) -> Run:
    plan_id, text, due, ended = _texts(item, "id", "text", "due", "ended")
    return Run(plan_id, text, parse_time(due), ended)


def _texts(item: Any, *names: str) -> list[str]:
    if not isinstance(item, dict) or not all(isinstance(item.get(name), str) for name in names):
        raise ValueError(f"a planned job needs {', '.join(names)}")
    return [item[name] for name in names]
