"""Speaking up first: a briefing in the morning, and a warning when something needs the owner.

It does without Claude, so it costs nothing and works in a moment.
"""

from __future__ import annotations

import ctypes
import threading
from collections import deque
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from jarvis import log
from jarvis.desk.web import WebProblem
from jarvis.language import language_of
from jarvis.lines import (
    BATTERY_LOW,
    DISK_FULL,
    GOOD_MORNING,
    HINDI_SKIES,
    MANY_REMINDERS,
    MONTHS,
    ONE_REMINDER,
    TAKE_UMBRELLA,
    TODAY_IS,
    WEATHER_NOW,
    WEEKDAYS,
    WHAT_IT_SAYS,
    Line,
)
from jarvis.store import SaveError, read_json, write_json

if TYPE_CHECKING:
    from pathlib import Path

    from jarvis.reminders import Reminder

EVERY = 30.0
MORNING = range(5, 12)
# Whoever has touched mouse or keyboard so many seconds ago is there to hear it.
IS_THERE = 90.0
RAIN_LIKELY = 50
# How often it asks for the weather, half a minute apart. After a start the network may need a moment.
WEATHER_TRIES = 3

LOW, VERY_LOW = 20, 8
FINE_AGAIN = 30
GIGABYTE = 1024**3
LEAST_FREE = 5 * GIGABYTE
LEAST_SHARE = 0.03
DAYS_BETWEEN = timedelta(days=7)
MOST_KEPT = 5

BRIEFING, BATTERY = "briefing", "battery"


@dataclass(frozen=True)
class _State:
    """briefed: the day of the last briefing. disks: when each drive was last said to be full."""

    briefed: str = ""
    disks: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Sources:
    """Where it looks. weather raises WebProblem. battery is None on a PC without one. is_engaged: the owner is in a call
    or something else in which nobody may speak up."""

    weather: Callable[[], dict[str, Any]]
    battery: Callable[[], tuple[int, bool] | None]
    disks: Callable[[], list[dict[str, Any]]]
    reminders: Callable[[], Sequence[Reminder]]
    idle: Callable[[], float]
    is_engaged: Callable[[], bool]


class Herald:
    """The thread `herald` looks twice a minute whether there is something to say."""

    def __init__(
        self,
        path: Path,
        sources: Sources,
        now: Callable[[], datetime],
        is_free: Callable[[], bool],
        tell: Callable[[str, Line, bool], None],
        over: Callable[[str], None],
        says_sir: Callable[[], bool],
        briefing: bool,
        warnings: bool,
    ) -> None:
        """is_free: Jarvis is ready and does nothing else. tell: shows a line under an id, and says it if that is True.
        over: what was told under this id doesn't hold any more."""
        self.briefing, self.warnings = briefing, warnings
        self._path = path
        self._sources = sources
        self._now = now
        self._is_free = is_free
        self._tell = tell
        self._over = over
        self._says_sir = says_sir
        self._state: _State = read_json(path, _parse, _State()).value
        self._kept: deque[tuple[str, Line]] = deque(maxlen=MOST_KEPT)
        self._battery_told = 100
        self._tries = 0
        self._is_stopping = threading.Event()
        self.threads = (threading.Thread(target=self._run, name="herald", daemon=True),)

    def start(self) -> None:
        self.threads[0].start()

    def stop(self) -> None:
        self._is_stopping.set()

    def later(self, name: str, line: Line) -> None:
        """Tells it as soon as the owner is there. What is told already stays."""
        self._kept.append((name, line))

    def _run(self) -> None:
        # Who is using the microphone is asked for through COM.
        ctypes.WinDLL("ole32").CoInitialize(None)
        while not self._is_stopping.wait(EVERY):
            try:
                self.look()
            except Exception:
                log.error("herald")

    def look(self) -> None:
        if not self._is_free():
            return
        if self.warnings:
            self._look_at_battery()
        if self._sources.idle() > IS_THERE:
            return
        if self._kept:
            if not self._sources.is_engaged():
                self._tell(*self._kept.popleft(), True)
            return
        now = self._now()
        if self.briefing and now.hour in MORNING and self._state.briefed != now.date().isoformat():
            self._brief(now)
        elif self.warnings:
            self._look_at_disks(now)

    def _brief(self, now: datetime) -> None:
        if self._sources.is_engaged():
            return
        report = None
        try:
            report = self._sources.weather()
        except WebProblem:
            self._tries += 1
            if self._tries < WEATHER_TRIES:
                return
        self._tries = 0
        # Before it is said: rather no briefing than one every half minute.
        self._keep(replace(self._state, briefed=now.date().isoformat()))
        self._tell(BRIEFING, make_briefing(now, report, self._sources.reminders(), self._says_sir()), True)

    def _look_at_battery(self) -> None:
        found = self._sources.battery()
        if not found:
            return
        percent, is_charging = found
        if is_charging or percent >= FINE_AGAIN:
            if self._battery_told < 100:
                self._over(BATTERY)
            self._battery_told = 100
            return
        limit = VERY_LOW if percent <= VERY_LOW else LOW
        if percent <= limit < self._battery_told:
            self._battery_told = limit
            # This can't wait. In a call it is only shown.
            self._tell(BATTERY, BATTERY_LOW.filled(n=percent), not self._sources.is_engaged())

    def _look_at_disks(self, now: datetime) -> None:
        for disk in self._sources.disks():
            drive, free = disk["drive"], disk["free"]
            if disk["removable"] or free > LEAST_FREE or free > disk["total"] * LEAST_SHARE:
                continue
            told = self._state.disks.get(drive)
            if told and now - datetime.fromisoformat(told) < DAYS_BETWEEN:
                continue
            if self._sources.is_engaged():
                return
            self._keep(replace(self._state, disks={**self._state.disks, drive: now.isoformat(timespec="seconds")}))
            gigabytes = f"{free / GIGABYTE:.1f}"
            self._tell(f"disk-{drive[:1]}", DISK_FULL.filled(drive=drive[:1], n=gigabytes), True)
            return

    def _keep(self, state: _State) -> None:
        self._state = state
        # If this doesn't work, it is said once more after the next start.
        with suppress(SaveError):
            write_json(self._path, {"format": 1, **asdict(state)})


def make_briefing(now: datetime, report: dict[str, Any] | None, reminders: Sequence[Reminder], says_sir: bool) -> Line:
    """Greeting, day, weather, and what is to be done today."""
    day = Line(f"{now:%A}, {now.day} {now:%B}", f"{WEEKDAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]}")
    parts = [GOOD_MORNING.filled(sir=", sir" if says_sir else ""), TODAY_IS.filled(day=day)]
    if report:
        sky = Line(report["words"].lower(), HINDI_SKIES.get(report["sky"], HINDI_SKIES["cloud"]))
        high = report["days"][0]["high"]
        parts.append(WEATHER_NOW.filled(city=report["city"], n=report["temperature"], sky=sky, high=high))
        if (report["rain_chance"] or 0) >= RAIN_LIKELY:
            parts.append(TAKE_UMBRELLA.filled(n=report["rain_chance"]))
    today = [reminder for reminder in reminders if now <= reminder.due and reminder.due.date() == now.date()]
    if today:
        first = today[0]
        time = f"{first.due:%H:%M}"
        # The voice for English can't read a Hindi text.
        text = WHAT_IT_SAYS.format(first.text)
        about = Line(text if language_of(first.text) in ("en", None) else "", text)
        line = ONE_REMINDER if len(today) == 1 else MANY_REMINDERS
        parts.append(line.filled(n=len(today), time=time, about=about))
    return Line(" ".join(part.en for part in parts), " ".join(part.hi for part in parts))


def _parse(value: Any) -> _State:
    briefed, disks = (value.get("briefed"), value.get("disks")) if isinstance(value, dict) else (None, None)
    if not isinstance(briefed, str) or not isinstance(disks, dict):
        raise ValueError("not what Jarvis has said by itself")
    if briefed:
        date.fromisoformat(briefed)
    for told in disks.values():
        if not isinstance(told, str):
            raise ValueError("a drive needs the time when it was told")
        datetime.fromisoformat(told)
    return _State(briefed, disks)
