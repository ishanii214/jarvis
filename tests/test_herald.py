"""What Jarvis says without being asked: the briefing in the morning and the warnings."""
from __future__ import annotations

import ctypes
import json
import os
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from bench import real_bench
from jarvis.desk.web import WebProblem
from jarvis.desk.weather import SKIES
from jarvis.herald import BATTERY, BRIEFING, GIGABYTE, Herald, Sources, make_briefing
from jarvis.lines import HINDI_SKIES, Line
from jarvis.pc import engaged
from jarvis.reminders import Reminder
from running import Jarvis

MORNING = datetime(2026, 12, 28, 8, 15)
WEATHER = {"city": "Pune", "temperature": 19, "words": "Partly cloudy", "sky": "partly", "rain_chance": 10, "days": [{"high": 27}]}


def reminder(text: str, due: datetime) -> Reminder:
    return Reminder("r1", text, due, "none")


class House:
    """Everything that the herald looks at, and what it said."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.time = MORNING
        self.weather: Any = WEATHER
        self.battery: tuple[int, bool] | None = (80, False)
        self.disks: list[dict[str, Any]] = []
        self.reminders: list[Reminder] = []
        self.idle, self.is_free, self.is_engaged = 0.0, True, False
        self.told: list[tuple[str, Line]] = []
        self.aloud: list[bool] = []
        self.over: list[str] = []
        self.herald = self.start()

    def start(self, briefing: bool = True, warnings: bool = True) -> Herald:
        sources = Sources(self._weather, lambda: self.battery, lambda: self.disks, lambda: self.reminders, lambda: self.idle, lambda: self.is_engaged)
        self.herald = Herald(self.path, sources, lambda: self.time, lambda: self.is_free, self._tell, self.over.append, lambda: True, briefing, warnings)
        return self.herald

    def _tell(self, name: str, line: Line, aloud: bool) -> None:
        self.told.append((name, line))
        self.aloud.append(aloud)

    def _weather(self) -> dict[str, Any]:
        if isinstance(self.weather, Exception):
            raise self.weather
        return self.weather

    def names(self) -> list[str]:
        return [name for name, _ in self.told]


@pytest.fixture
def house(tmp_path: Path) -> House:
    return House(tmp_path / "herald.json")


def test_what_a_briefing_says() -> None:
    line = make_briefing(MORNING, WEATHER, [], True)
    assert line.en == "Good morning, sir. It's Monday, 28 December. In Pune it's 19 degrees now, partly cloudy, with a high of 27 today."
    assert line.hi.startswith("सुप्रभात। आज सोमवार, 28 दिसंबर है।") and "हल्के बादल हैं" in line.hi
    due = [reminder("call the bank", MORNING.replace(hour=10)), reminder("gym", MORNING.replace(hour=18)), reminder("rent", MORNING + timedelta(days=1))]
    line = make_briefing(MORNING, WEATHER | {"rain_chance": 70}, due, False)
    assert line.en.startswith("Good morning. ") and "chance of rain is 70 percent" in line.en
    assert line.en.endswith("You have 2 reminders today, the first at 10:15: call the bank.") and line.hi.endswith("पहला 10:15 बजे: call the bank।")
    assert make_briefing(MORNING, None, [], True).en == "Good morning, sir. It's Monday, 28 December."
    hindi = make_briefing(MORNING, WEATHER | {"rain_chance": None}, [reminder("दवा लेनी है", MORNING.replace(hour=9))], True)
    assert hindi.en.endswith("You have one reminder today, at 09:15.") and "दवा लेनी है" in hindi.hi


def test_every_sky_has_hindi_words() -> None:
    assert {sky for sky, _ in SKIES.values()} == set(HINDI_SKIES)


def test_once_a_morning(house: House) -> None:
    house.herald.look()
    house.herald.look()
    house.start().look()        # after a restart, too
    assert house.names() == [BRIEFING]
    house.time += timedelta(days=1)
    house.herald.look()
    assert house.names() == [BRIEFING] * 2


@pytest.mark.parametrize("change", [{"time": MORNING.replace(hour=4)}, {"time": MORNING.replace(hour=12)}, {"idle": 600.0}, {"is_free": False}, {"is_engaged": True}])
def test_not_now(house: House, change: dict[str, Any]) -> None:
    for name, value in change.items():
        setattr(house, name, value)
    house.herald.look()
    assert house.told == []
    house.time, house.idle, house.is_free, house.is_engaged = MORNING, 0.0, True, False
    house.herald.look()
    assert house.names() == [BRIEFING] and house.aloud == [True], "it is made up for as soon as the owner is there"


def test_without_the_internet(house: House) -> None:
    house.weather = WebProblem("offline")
    house.herald.look()
    house.herald.look()
    assert house.told == []
    house.herald.look()
    assert house.names() == [BRIEFING] and "degrees" not in house.told[0][1].en


def test_the_battery(house: House) -> None:
    house.start(briefing=False)
    for percent, is_charging, told in ((21, False, 0), (20, False, 1), (15, False, 1), (8, False, 2), (5, False, 2), (6, True, 2), (20, False, 3), (31, False, 3), (19, False, 4)):
        house.battery = percent, is_charging
        house.idle = 600.0      # also when nobody touches the PC
        house.herald.look()
        assert len(house.told) == told, percent
    assert set(house.names()) == {BATTERY} and house.over == [BATTERY] * 2 and "20 percent" in house.told[0][1].en
    house.battery = None
    house.herald.look()


def test_in_a_call_the_battery_is_only_shown(house: House) -> None:
    house.is_engaged, house.battery = True, (15, False)
    house.disks = [{"drive": "C:", "free": 1, "total": 500 * GIGABYTE, "removable": False}]
    house.herald.look()
    house.time = MORNING.replace(hour=15)
    house.herald.look()
    assert house.names() == [BATTERY] and house.aloud == [False]
    house.is_engaged = False
    house.herald.look()
    assert house.names() == [BATTERY, "disk-C"] and house.aloud[1]


def test_who_is_in_a_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engaged, "_is_screen_taken", lambda: False)
    for recording, is_so in ((set(), False), ({0}, False), ({os.getpid()}, False), ({os.getpid(), 4711}, True)):
        monkeypatch.setattr(engaged, "_who_records", lambda recording=recording: set(recording))
        assert engaged.is_engaged() == is_so


def test_windows_can_be_asked() -> None:
    ctypes.WinDLL("ole32").CoInitialize(None)
    assert isinstance(engaged._is_screen_taken(), bool) and all(isinstance(pid, int) for pid in engaged._who_records())
    assert engaged._process_in_front() >= 0


def test_a_full_drive(house: House) -> None:
    house.start(briefing=False)

    def drive(name: str, free: float, total: int = 500, removable: bool = False) -> dict[str, Any]:
        return {"drive": name, "free": int(free * GIGABYTE), "total": total * GIGABYTE, "removable": removable}

    house.disks = [drive("D:", 1, removable=True), drive("E:", 4, total=16), drive("F:", 9), drive("C:", 3.24)]
    house.herald.look()
    house.herald.look()
    (name, line), = house.told
    assert name == "disk-C" and "Drive C is almost full, with 3.2 gigabytes left" in line.en
    house.time += timedelta(days=8)
    house.start(briefing=False).look()
    assert len(house.told) == 2


def test_switched_off(house: House) -> None:
    house.battery = 5, False
    house.start(briefing=False, warnings=False).look()
    assert house.told == []


@pytest.mark.parametrize("content", ["{", "[]", '{"briefed": 1, "disks": {}}', '{"briefed": "x", "disks": {}}', '{"briefed": "", "disks": {"C:": 5}}'])
def test_a_damaged_file(tmp_path: Path, content: str) -> None:
    path = tmp_path / "herald.json"
    path.write_text(content)
    house = House(path)
    house.herald.look()
    assert house.names() == [BRIEFING] and json.loads(path.read_text())["briefed"] == "2026-12-28"


def test_the_tool(tmp_path: Path) -> None:
    bench = real_bench(tmp_path)
    assert "doesn't speak up" in bench.failure("speak_up")
    saved: list[dict[str, Any]] = []
    bench.services.herald = SimpleNamespace(briefing=True, warnings=True)
    bench.services.save_values = saved.append
    assert bench.text("speak_up") == "The morning briefing is on and the warnings are on." and saved == []
    assert bench.text("speak_up", briefing="off") == "The morning briefing is off and the warnings are on."
    assert bench.text("speak_up", briefing="on", warnings="off") == "The morning briefing is on and the warnings are off."
    assert saved == [{"morning_briefing": False}, {"morning_briefing": True, "warnings": False}]


def test_in_the_app(jarvis: Callable[..., Jarvis]) -> None:
    j = jarvis(settings={"morning_briefing": False})
    assert not j.app._herald.briefing and j.app._herald.warnings
    j.events.wait(j.app._may_speak_up, 20, "a quiet moment")
    mark = len(j.events)
    j.app._speak_up(BATTERY, Line("The battery is low.", "बैटरी कम है।"), True)
    j.events.until("notice", mark, id=BATTERY, text="The battery is low.")
    j.app._herald._over(BATTERY)
    j.events.until("notice_clear", mark, id=BATTERY)
    busy = j.send("play slow")
    j.events.until("reply_text", busy)
    assert not j.app._may_speak_up()
    j.stop(busy)
    j.ask("say Yes.")
    contexts = [message["content"][0]["text"] for message in j.bodies[-1]["messages"] if message["role"] == "user"]
    assert ["The battery is low." in context for context in contexts] == [True, False], "Claude hears of it once"
