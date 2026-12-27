"""Reminders: keeping them, and saying when one is due."""

from __future__ import annotations

import calendar
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal, get_args

from jarvis import log
from jarvis.store import SaveError, read_json, write_json

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

Repeat = Literal["none", "daily", "weekdays", "weekly", "monthly", "yearly"]
REPEATS: dict[Repeat, str] = {
    "none": "",
    "daily": "every day",
    "weekdays": "every weekday",
    "weekly": "every week",
    "monthly": "every month",
    "yearly": "every year",
}

LATE = timedelta(minutes=2)
FIRED_KEPT = 20
# The clock may jump, and the PC may sleep: waiting for one long time would miss both.
LONGEST_WAIT = 20.0
SATURDAY = 5
MONTHS = {"monthly": 1, "yearly": 12}


@dataclass(frozen=True)
class Reminder:
    id: str
    text: str
    due: datetime
    repeat: Repeat


@dataclass(frozen=True)
class _Entry:
    """first is the time that was set at the beginning. A reminder for the 31st comes back to it after short months."""

    reminder: Reminder
    first: datetime
    created: str


@dataclass(frozen=True)
class _State:
    next: int = 1
    waiting: tuple[_Entry, ...] = ()
    fired: tuple[Reminder, ...] = ()


class Reminders:
    """Times are clock times on this PC. The thread `reminders` calls on_due."""

    def __init__(
        self,
        path: Path,
        on_due: Callable[[Reminder, bool], None],
        now: Callable[[], datetime],
    ) -> None:
        self.now = now
        self.on_save_error: Callable[[str], None] = lambda text: None
        self._path = path
        self._on_due = on_due
        self._changed = threading.Condition()
        self._stopping = False
        self.threads = (threading.Thread(target=self._run, name="reminders", daemon=True),)
        self.trouble = read_json(path, _parse, _State())
        self._state: _State = self.trouble.value

    def add(self, text: str, due: datetime, repeat: str) -> Reminder:
        """Sets a reminder. A repeating one whose first time has passed starts with the next one that fits."""
        now = self.now()
        first = due
        if repeat != "none":
            due = next_time(first, repeat, now)
        with self._changed:
            state = self._state
            reminder = Reminder(f"r{state.next}", text, due, repeat)
            entry = _Entry(reminder, first, written(now))
            new = _State(state.next + 1, (*state.waiting, entry), state.fired)
            self._save(new)
            self._state = new
            self._changed.notify_all()
        return reminder

    def active(self) -> list[Reminder]:
        return sorted((entry.reminder for entry in self._state.waiting), key=lambda reminder: reminder.due)

    def recent(self) -> list[Reminder]:
        """The last ones that were due, newest first."""
        return list(reversed(self._state.fired))

    def cancel(self, reminder_id: str) -> Reminder | None:
        with self._changed:
            state = self._state
            found = [entry.reminder for entry in state.waiting if entry.reminder.id == reminder_id]
            if not found:
                return None
            left = tuple(entry for entry in state.waiting if entry.reminder.id != reminder_id)
            new = _State(state.next, left, state.fired)
            self._save(new)
            self._state = new
        return found[0]

    def start(self) -> None:
        self.threads[0].start()

    def stop(self) -> None:
        with self._changed:
            self._stopping = True
            self._changed.notify_all()

    def _run(self) -> None:
        while not self._stopping:
            try:
                self._announce_due()
            except Exception:
                log.error("reminders")
            with self._changed:
                if not self._stopping:
                    self._changed.wait(self._seconds_to_next())

    def _announce_due(self) -> None:
        now = self.now()
        with self._changed:
            due = sorted(
                (entry.reminder for entry in self._state.waiting if entry.reminder.due <= now),
                key=lambda reminder: reminder.due,
            )
        if not due:
            return
        for reminder in due:
            try:
                self._on_due(reminder, now - reminder.due > LATE)
            except Exception:
                log.error("reminders")
        # Saved only now: after a crash, twice is better than never.
        trouble = ""
        with self._changed:
            state = _after_firing(self._state, {reminder.id for reminder in due}, now)
            try:
                self._save(state)
            except SaveError as error:
                trouble = str(error)
            self._state = state
        if trouble:
            self.on_save_error(trouble)

    def _seconds_to_next(self) -> float:
        waits = [(entry.reminder.due - self.now()).total_seconds() for entry in self._state.waiting]
        return max(0.0, min([LONGEST_WAIT, *waits]))

    def _save(self, state: _State) -> None:
        if self.trouble.trouble == "locked":
            raise SaveError(
                "Nothing can be saved, because the file with the reminders was in use by another program "
                "when Jarvis started. Jarvis has to be started again."
            )
        waiting = [
            _describe(entry.reminder) | {"first": written(entry.first), "created": entry.created}
            for entry in state.waiting
        ]
        fired = [{"id": old.id, "text": old.text, "due": written(old.due)} for old in state.fired]
        write_json(self._path, {"format": 1, "next": state.next, "reminders": waiting, "fired": fired})


def spelled_out(moment: datetime) -> str:
    """Such as "Thursday 24 December 2026, 16:00"."""
    return f"{moment:%A} {moment.day} {moment:%B %Y, %H:%M}"


def next_time(first: datetime, repeat: str, now: datetime) -> datetime:
    """The first time after now that fits a repeating reminder. That is the one set at the beginning if it fits."""
    if repeat in MONTHS:
        gone_by = max(0, 12 * (now.year - first.year) + now.month - first.month)
        months = gone_by - gone_by % MONTHS[repeat]
        due = _months_later(first, months)
        return due if due > now else _months_later(first, months + MONTHS[repeat])
    due = first
    step = timedelta(days=7 if repeat == "weekly" else 1)
    if now >= due:
        due += step * ((now - due) // step + 1)
    while repeat == "weekdays" and due.weekday() >= SATURDAY:
        due += step
    return due


def _months_later(first: datetime, months: int) -> datetime:
    """The same day of a later month, or its last day if it is too short."""
    years, month = divmod(first.month - 1 + months, 12)
    year, month = first.year + years, month + 1
    return first.replace(year=year, month=month, day=min(first.day, calendar.monthrange(year, month)[1]))


def _after_firing(state: _State, announced: set[str], now: datetime) -> _State:
    """One that has come in since then still waits, even if its time is there: nobody has heard of it yet."""
    waiting, fired = [], list(state.fired)
    for entry in sorted(state.waiting, key=lambda entry: entry.reminder.due):
        old = entry.reminder
        if old.id not in announced:
            waiting.append(entry)
        elif old.repeat == "none":
            fired.append(old)
        else:
            again = Reminder(old.id, old.text, next_time(entry.first, old.repeat, now), old.repeat)
            waiting.append(_Entry(again, entry.first, entry.created))
    return _State(state.next, tuple(waiting), tuple(fired[-FIRED_KEPT:]))


def _describe(reminder: Reminder) -> dict[str, str]:
    return {"id": reminder.id, "text": reminder.text, "due": written(reminder.due), "repeat": reminder.repeat}


def written(time: datetime) -> str:
    return time.isoformat(timespec="minutes" if not time.second else "seconds")


def _parse(value: Any) -> _State:
    if not isinstance(value, dict) or not isinstance(value.get("reminders"), list):
        raise ValueError("the list of reminders is missing")
    fired = value.get("fired", [])
    if not isinstance(fired, list):
        raise ValueError("fired has to be a list")
    waiting = tuple(_parse_entry(item) for item in value["reminders"])
    past = tuple(_parse_reminder(item) for item in fired)
    ids = [entry.reminder.id for entry in waiting] + [old.id for old in past]
    used = [int(match[1]) for known in ids if (match := re.fullmatch(r"r(\d+)", known))]
    kept = value.get("next")
    first_free = max([1, *(number + 1 for number in used), kept if type(kept) is int else 1])
    return _State(first_free, waiting, past[-FIRED_KEPT:])


def _parse_entry(item: Any) -> _Entry:
    reminder = _parse_reminder(item)
    return _Entry(reminder, parse_time(str(item.get("first", item["due"]))), str(item.get("created", "")))


def _parse_reminder(item: Any) -> Reminder:
    if not isinstance(item, dict) or not all(isinstance(item.get(name), str) for name in ("id", "text", "due")):
        raise ValueError("a reminder needs an id, a text and a time")
    repeat = item.get("repeat", "none")
    if repeat not in get_args(Repeat):
        raise ValueError("a reminder repeats in a way that isn't known")
    return Reminder(item["id"], item["text"], parse_time(item["due"]), repeat)


def parse_time(text: str) -> datetime:
    time = datetime.fromisoformat(text)
    return time if time.tzinfo is None else time.astimezone().replace(tzinfo=None)
