"""What stands around the conversation, seen from Python: what the desk measures and fetches, and what a click there does (jarvis/desk)."""
from __future__ import annotations

import gzip
import io
import json
import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from email.utils import format_datetime
from http.client import IncompleteRead, RemoteDisconnected
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

import psutil
import pytest

from helpers import wait_until
from jarvis.desk import desk as desks
from jarvis.desk import choices, gauges, news, programs, weather, web
from jarvis.desk.desk import Desk
from jarvis.desk.media import NOTHING
from jarvis.desk.rounds import Round
from jarvis.desk.web import WebProblem
from jarvis.paths import make_folders, read_environment
from jarvis.pc.base import PcProblem, WindowInfo
from jarvis.pc.dry_run import DryRunPc
from jarvis.plans import MOST_PLANS, Plans
from jarvis.power import PowerCountdown
from jarvis.reminders import Reminders
from jarvis.safety.approvals import Approvals
from jarvis.tools.apps import AppList
from jarvis.ui.told import Told
from running import Events

Event = dict[str, Any]


class NoPlayer:
    def look(self) -> Event:
        return dict(NOTHING)


def look_at_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """What is playing or plugged in here and the owner's wallpaper only matter to a test that is about them."""
    monkeypatch.setattr("jarvis.desk.media.NowPlaying", NoPlayer)
    monkeypatch.setattr("jarvis.desk.pictures._wallpapers", lambda: [])
    monkeypatch.setattr(desks, "plugged_in", lambda: [])


class Sample:
    """A desk with a PC that only writes down what it is told, and everything that it sends to the page."""

    def __init__(self, base: Path, *, trial: bool = True, loaded: bool = True, now: Callable[[], datetime] = datetime.now) -> None:
        env = read_environment({"JARVIS_DATA_DIR": str(base / "root"), "JARVIS_DRY_RUN": "1"})
        self.paths = env.paths
        make_folders(self.paths)
        self.events = Events()
        self.pc = DryRunPc(self.paths)
        self.answer: str | None = None
        self.power = PowerCountdown(self.pc, self.events.add, seconds=1)
        self.approvals = Approvals(self.events.add, self._opened, lambda card, answer: None, settle=0)
        self.reminders = Reminders(self.paths.reminders_file, lambda reminder, late: None, now)
        self.plans = Plans(self.paths.plans_file, now, lambda plan, is_late: False, lambda plan: None)
        self.desk = Desk(paths=self.paths, pc=self.pc, apps=AppList(), reminders=self.reminders, plans=self.plans, power=self.power, approvals=self.approvals,
                         emit=self.events.add, is_trial=trial)
        self.desk.start()
        if loaded:
            self.desk.loaded()

    def _opened(self, card: Any) -> None:
        if self.answer:
            threading.Thread(target=self.approvals.answer, args=(card.id, self.answer, "click"), daemon=True).start()

    def call(self, *given: Any) -> int:
        """A click. Gives back where its events begin."""
        mark = len(self.events)
        self.desk.call(given)
        return mark

    def done(self) -> None:
        """Waits until both hands have finished what was asked before."""
        for hands in (self.desk._hands, self.desk._slow):
            over = threading.Event()
            hands.do(over.set)
            assert over.wait(10)

    def actions(self) -> list[tuple[str, Any]]:
        """What Windows would have been told, without the looks at it."""
        if not self.paths.dry_run_log.exists():
            return []
        lines = [json.loads(line) for line in self.paths.dry_run_log.read_text(encoding="utf-8").splitlines()]
        looks = {"installed_apps", "windows", "volume", "brightness", "bin_content", "app_icon"}
        return [(line["action"], *line["args"].values()) for line in lines if line["action"] not in looks]

    def last(self, kind: str) -> Event:
        return [event for event in self.events.all if event["type"] == kind][-1]

    def hints(self, after: int = 0) -> list[str]:
        return [event["text"] for event in self.events.all[after:] if event["type"] == "hint"]

    def close(self) -> None:
        self.power.cancel()
        self.desk.stop()
        for thread in self.desk.threads:
            if thread.is_alive():
                thread.join(5)
        assert [thread.name for thread in self.desk.threads if thread.is_alive()] == []


@pytest.fixture
def sample(tmp_path: Path) -> Iterator[Callable[..., Sample]]:
    made: list[Sample] = []

    def make(folder: str = "one", **options: Any) -> Sample:
        made.append(Sample(tmp_path / folder, **options))
        return made[-1]

    yield make
    for each in made:
        each.close()


@pytest.fixture
def d(sample: Callable[..., Sample]) -> Sample:
    return sample()


# ---------------------------------------------------------------------------------------------------------------------
# What the page may ask for
# ---------------------------------------------------------------------------------------------------------------------

STRANGE = [
    (), (None,), (["lock"],), ({"lock": 1},), ("nonsense",), ("LOCK",), ("lock", 1), ("open_app",), ("open_app", 5), ("open_app", None), ("open_app", ["a"]), ("apps", 1),
    ("icons",), ("icons", "abc"), ("icons", ["a"] * 41), ("favourite", "DryRun.Word"), ("favourite", "DryRun.Word", 1), ("favourite", 1, True), ("folder", "windows"),
    ("folder", "../desktop"), ("folder", "home"), ("folder", ["desktop"]), ("windows_page", "cmd.exe"), ("windows_page", "ms-settings:"), ("windows_page", "C:\\"),
    ("drive", "C:\\Windows"), ("drive", "c:"), ("drive", "C"), ("drive", "C:\n"), ("drive", "\\\\server\\share"), ("volume",), ("volume", 101), ("volume", -1),
    ("volume", 50.5), ("volume", "50"), ("volume", True), ("volume", None), ("volume", [50]), ("volume", float("nan")), ("mute", 1), ("mute", "true"), ("mute",),
    ("brightness", 1000), ("brightness", False), ("media", "eject"), ("media",), ("remind", "x", "+1"), ("remind", "x", "+1", "hourly"), ("remind", 5, "+1", "none"),
    ("remind", "x", 1, "none"), ("remind", "x", "tomorrow", "none"), ("remind", "x", "+99999", "none"), ("remind", "x", "2026-13-01T10:00", "none"),
    ("remind", "x", "2026-12-26", "none"), ("remind", "x", "2026-12-26T10:00+05:30", "none"), ("remind", "  \n ", "+5", "none"), ("unremind", 1), ("power", "format"),
    ("power", "shut_down", "now"), ("power",), ("empty_bin", True), ("programs", "yes"), ("programs",), ("close_program", 5), ("find_city", "   "), ("find_city", 3),
    ("choose_city", 0), ("choose_city", -1), ("choose_city", "0"), ("news", "gossip", "en"), ("news", "top", "fr"), ("news", "top"), ("refresh", 1), ("add_link", "a"),
    ("add_link", "a", 1), ("remove_link",), ("full_screen", True), ("seen", 1), ("seen", None), ("seen",), ("look",), ("look", "beige"), ("look", "BLUE"), ("look", 1),
    ("look", ["blue"]), ("look", "blue", True), ("look_stays",), ("look_stays", 1), ("look_stays", "yes"), ("minimise", True), ("close", "now"), ("close", 1),
    ("note",), ("note", None), ("note", 5), ("note", ["a"]), ("note", "a", "b"), ("usb", True), ("usb", "E:"), ("picture",), ("picture", "delete"), ("picture", 1),
    ("picture", "next", 1), ("picture", "run"), ("picture", "run", 1), ("picture", "open", "C:\\"), ("picture", "folder", "windows"), ("picture", ["next"])]


def test_only_what_has_the_right_shape_counts(d: Sample) -> None:
    """The page can only ask for what has a button. Everything else changes nothing and is no fault."""
    d.done()
    kinds = lambda: [event for event in d.events.all if event["type"] not in ("gauges", "reminders")]
    chosen = d.paths.data / "desk.json"
    before, written = kinds(), chosen.read_bytes()
    for given in STRANGE:
        d.desk.call(given)
    d.done()
    assert d.actions() == [] and kinds() == before and chosen.read_bytes() == written and d.reminders.active() == []
    d.call("lock")
    d.done()
    assert d.actions() == [("lock",)]


@pytest.mark.parametrize("given, told", [
    (("open_app", "DryRun.Notepad"), [("open_app", "Notepad")]), (("windows_page", "battery"), [("open_in_windows", "ms-settings:batterysaver")]),
    (("windows_page", "bin"), [("open_in_windows", "shell:RecycleBinFolder")]), (("drive", "C:"), [("open_in_windows", "C:\\")]),
    (("volume", 30), [("set_volume", 30), ("set_muted", False)]), (("volume", 0), [("set_volume", 0), ("set_muted", False)]), (("mute", True), [("set_muted", True)]),
    (("mute", False), [("set_muted", False)]), (("brightness", 100), [("set_brightness", 100)]), (("media", "play_pause"), [("media_key", "play_pause")]),
    (("media", "next"), [("media_key", "next")]), (("media", "previous"), [("media_key", "previous")]), (("media", "stop"), [("media_key", "stop")]),
    (("lock",), [("lock",)]), (("usb",), [("open_in_windows", "ms-settings:connecteddevices")])], ids=str)
def test_a_click_reaches_windows(d: Sample, given: tuple[Any, ...], told: list[tuple[Any, ...]]) -> None:
    d.call(*given)
    d.done()
    assert d.actions() == told


def test_every_folder_and_page_of_windows(d: Sample) -> None:
    for name in desks.FOLDERS:
        d.call("folder", name)
    for name in desks.WINDOWS_PAGES:
        d.call("windows_page", name)
    d.done()
    folders = [("open_path", str(getattr(d.paths, name))) for name in desks.FOLDERS]
    assert d.actions() == folders + [("open_in_windows", address) for address in desks.WINDOWS_PAGES.values()]
    assert all(address.startswith(("ms-settings:", "shell:")) for address in desks.WINDOWS_PAGES.values())


def test_the_page_shows_what_windows_then_says(d: Sample) -> None:
    d.call("volume", 30)
    d.done()
    assert d.last("sound") == {"type": "sound", "volume": 30, "muted": False}
    d.call("mute", True)
    d.done()
    assert d.last("sound") == {"type": "sound", "volume": 30, "muted": True}
    d.call("brightness", 70)
    d.done()
    assert d.last("brightness") == {"type": "brightness", "percent": 70}


def test_a_pc_that_refuses(d: Sample, monkeypatch: pytest.MonkeyPatch) -> None:
    """The owner reads one plain sentence, and the next click works again."""
    def refuse(*_: Any) -> None:
        raise PcProblem("Windows didn't change the brightness.")
    monkeypatch.setattr(d.pc, "set_brightness", refuse)
    mark = d.call("brightness", 70)
    d.done()
    assert d.hints(mark) == ["Windows didn't change the brightness."]
    monkeypatch.undo()
    d.call("brightness", 60)
    d.done()
    assert d.last("brightness")["percent"] == 60


def test_the_sound_follows_although_something_else_takes_long(d: Sample, monkeypatch: pytest.MonkeyPatch) -> None:
    """A slider that waits for the list of apps would feel broken."""
    go_on = threading.Event()
    monkeypatch.setattr(d.pc, "installed_apps", lambda: go_on.wait(10) and [])
    d.desk._apps = AppList()
    d.call("apps")
    d.call("volume", 11)
    try:
        wait_until(lambda: ("set_volume", 11) in d.actions(), 2, "the sound")
    finally:
        go_on.set()
    d.done()


@pytest.mark.parametrize("what, begins, refused", [("volume", {"type": "sound", "volume": 50, "muted": False}, "There is no loudspeaker."),
                                                   ("brightness", {"type": "brightness", "percent": 70}, "This screen doesn't let itself be dimmed.")])
def test_when_windows_refuses_the_slider_goes_back(d: Sample, monkeypatch: pytest.MonkeyPatch, what: str, begins: dict[str, Any], refused: str) -> None:
    """On the page it stands where it was put. Only what Windows says can bring it back, even if that is nothing new."""
    def refuse(percent: int) -> None:
        raise PcProblem(refused)
    monkeypatch.setattr(d.pc, "volume", lambda: (50, False))
    monkeypatch.setattr(d.pc, "brightness", lambda: 70)
    getattr(d.desk, f"_show_{'sound' if what == 'volume' else what}")()
    monkeypatch.setattr(d.pc, f"set_{what}", refuse)
    for _ in range(2):
        mark = d.call(what, 90)
        d.done()
        assert [event for event in d.events.all[mark:] if event["type"] == begins["type"]] == [begins] and refused in d.hints(mark)


# ---------------------------------------------------------------------------------------------------------------------
# What needs a yes
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("action, title, yes, running", [
    ("shut_down", "Shut down the PC?", "Yes, shut down", "Shutting down"), ("restart", "Restart the PC?", "Yes, restart", "Restarting"),
    ("sleep", "Put the PC to sleep?", "Yes, sleep", "Going to sleep")])
def test_power_asks_first(d: Sample, action: str, title: str, yes: str, running: str) -> None:
    mark = d.call("power", action)
    card = d.events.all[d.events.until("card", mark)]
    assert (card["title"], card["yes"], card["remember_label"]) == (title, yes, "")
    assert card["rows"] == [["What happens", "A 30 second countdown starts. You can stop it."]]
    time.sleep(0.3)
    assert d.actions() == [] and not d.power.running, "nothing before the yes"
    assert d.approvals.answer(card["id"], "yes", "click")
    assert d.events.all[d.events.until("countdown", mark)]["text"] == running
    wait_until(lambda: d.actions() == [("power", action)], 5, "the end of the countdown")


@pytest.mark.parametrize("answer", ["no", "stop"])
def test_power_without_a_yes(d: Sample, answer: str) -> None:
    mark = d.call("power", "shut_down")
    card = d.events.all[d.events.until("card", mark)]
    if answer == "no":
        assert d.approvals.answer(card["id"], "no", "click")
    else:
        d.desk.cancel()
    d.events.until("card_close", mark, id=card["id"])
    time.sleep(1.3)
    assert d.actions() == [] and d.events.find("countdown", mark) is None
    # It can be asked for again.
    mark = d.call("power", "sleep")
    d.events.until("card", mark)


def test_the_countdown_can_be_stopped(d: Sample) -> None:
    d.answer = "yes"
    mark = d.call("power", "restart")
    d.events.until("countdown", mark)
    assert d.power.cancel()
    time.sleep(1.3)
    assert d.actions() == [] and d.hints(mark) == ["Stopped. The PC stays on."]


def test_one_question_at_a_time(d: Sample) -> None:
    """Whoever clicks twice, or on another button, first answers the card that is there."""
    mark = d.call("power", "shut_down")
    card = d.events.all[d.events.until("card", mark)]
    for given in (("power", "shut_down"), ("power", "restart"), ("empty_bin",)):
        d.call(*given)
    d.done()
    time.sleep(0.2)
    assert d.hints(mark) == [desks.ANSWER_FIRST] * 3
    assert d.approvals.answer(card["id"], "no", "click")
    d.events.until("card_close", mark)
    time.sleep(0.3)
    assert len([event for event in d.events.all[mark:] if event["type"] == "card"]) == 1


def test_a_card_of_claude_comes_first(d: Sample) -> None:
    """While Claude waits for an answer, a click opens nothing that would jump up behind it."""
    other = desks._bin_card(1, 1)
    waiting = threading.Thread(target=d.approvals.ask, args=(other, desks.CancelToken()), daemon=True)
    waiting.start()
    d.events.until("card")
    mark = d.call("power", "sleep")
    d.done()
    assert d.hints(mark) == [desks.ANSWER_FIRST]
    d.approvals.answer(other.id, "no", "click")
    waiting.join(5)
    time.sleep(0.2)
    assert d.events.find("card", mark) is None


def test_emptying_the_bin(d: Sample) -> None:
    mark = d.call("empty_bin")
    card = d.events.all[d.events.until("card", mark)]
    assert (card["title"], card["yes"]) == ("Empty the Recycle Bin?", "Yes, delete for good")
    assert card["rows"] == [["In it", "3 items, 4.3 MB"], ["Warning", "This deletes them for good. Nobody can bring them back."]]
    assert d.actions() == []
    assert d.approvals.answer(card["id"], "yes", "voice")
    wait_until(lambda: d.hints(mark), 5, "the end")
    assert d.actions() == [("empty_bin",)] and d.last("bin") == {"type": "bin", "items": 0, "bytes": 0} and d.hints(mark) == ["The Recycle Bin is empty now."]
    mark = d.call("empty_bin")
    d.done()
    assert d.hints(mark) == ["The Recycle Bin is empty."] and d.events.find("card", mark) is None


def test_keeping_the_bin(d: Sample) -> None:
    d.answer = "no"
    mark = d.call("empty_bin")
    d.events.until("card_close", mark)
    time.sleep(0.2)
    assert d.actions() == []


# ---------------------------------------------------------------------------------------------------------------------
# Reminders
# ---------------------------------------------------------------------------------------------------------------------

def test_reminders(sample: Callable[..., Sample]) -> None:
    clock = [datetime(2026, 12, 26, 15, 0, 20)]
    d = sample(now=lambda: clock[0])
    d.call("remind", "  Call \n the dentist ", "2026-12-26T17:00", "none")
    d.call("remind", "Tea", "+10", "none")
    d.call("remind", "x" * 500, "2026-12-26T08:00", "weekdays")
    d.done()
    kept = d.reminders.active()
    assert [(r.text, r.due, r.repeat) for r in kept] == [("Tea", datetime(2026, 12, 26, 15, 10, 20), "none"), ("Call the dentist", datetime(2026, 12, 26, 17), "none"),
                                                         ("x" * 200, datetime(2026, 12, 28, 8), "weekdays")], "the 26th is a Saturday, so Monday comes next"
    shown = d.last("reminders")
    assert shown["past"] == [] and shown["items"][1] == {"id": kept[1].id, "text": "Call the dentist", "due": "2026-12-26T17:00:00", "repeat": "none"}
    mark = d.call("remind", "Too late", "2026-12-26T15:00", "none")
    d.done()
    assert d.hints(mark) == [desks.PAST] and len(d.reminders.active()) == 3
    d.call("unremind", kept[0].id)
    d.call("unremind", "r999")
    d.done()
    assert [r["text"] for r in d.last("reminders")["items"]] == ["Call the dentist", "x" * 200]


def test_reminders_have_a_limit(d: Sample) -> None:
    for n in range(desks.MOST_REMINDERS):
        d.reminders.add(f"Number {n}", datetime.now() + timedelta(days=1, minutes=n), "none")
    mark = d.call("remind", "One more", "+5", "none")
    d.done()
    assert d.hints(mark) == [desks.TOO_MANY] and len(d.reminders.active()) == desks.MOST_REMINDERS


def test_jobs_that_jarvis_does(sample: Callable[..., Sample]) -> None:
    """They stand in the same list, and their words are the owner's order."""
    clock = [datetime(2026, 12, 26, 15, 0, 20)]
    d = sample(now=lambda: clock[0])
    d.call("remind", "Call the dentist", "2026-12-26T17:00", "none")
    d.call("plan", "  Tell me \n the news ", "2026-12-26T08:00", "weekdays")
    d.done()
    plan, = d.plans.active()
    assert (plan.text, plan.due, plan.repeat, plan.words, plan.is_own, plan.needs_owner) == ("Tell me the news", datetime(2026, 12, 28, 8), "weekdays", ("Tell me the news",), True, False)
    assert d.last("reminders")["items"] == [{"id": "r1", "text": "Call the dentist", "due": "2026-12-26T17:00:00", "repeat": "none"},
                                            {"id": "j1", "text": "Tell me the news", "due": "2026-12-28T08:00:00", "repeat": "weekdays", "job": True}]
    mark = d.call("plan", "Too late", "2026-12-26T15:00", "none")
    d.call("plan", "  ", "2026-12-27T15:00", "none")
    d.call("plan", "x", "tomorrow", "none")
    d.call("plan", "x", "2026-12-27T15:00", "hourly")
    d.done()
    assert d.hints(mark) == [desks.PAST] and len(d.plans.active()) == 1
    d.call("unremind", "j1")
    d.done()
    assert d.plans.active() == [] and [r["id"] for r in d.last("reminders")["items"]] == ["r1"]


def test_jobs_have_a_limit(d: Sample) -> None:
    for n in range(MOST_PLANS):
        d.plans.add(f"Number {n}", datetime.now() + timedelta(days=1, minutes=n), "none")
    mark = d.call("plan", "One more", "+5", "none")
    d.done()
    assert d.hints(mark) == [desks.TOO_MANY_PLANS] and len(d.plans.active()) == MOST_PLANS


def test_what_claude_reminds_of_is_shown_too(d: Sample) -> None:
    """There is one list, whoever puts something on it."""
    d.reminders.add("From the conversation", datetime.now() + timedelta(hours=1), "none")
    d.events.wait(lambda: any(r["text"] == "From the conversation" for e in d.events.all if e["type"] == "reminders" for r in e["items"]), 5, "the reminder")


# ---------------------------------------------------------------------------------------------------------------------
# What the owner chooses
# ---------------------------------------------------------------------------------------------------------------------

def test_favourites(sample: Callable[..., Sample]) -> None:
    d = sample()
    d.done()
    usual = [app["name"] for app in d.last("desk")["favourites"]]
    assert usual == ["Visual Studio Code", "Spotify", "Word", "Notepad", "Calculator", "Microsoft Edge"], "those of the usual ones that are installed"
    d.call("favourite", "DryRun.Word", False)
    d.call("favourite", "DryRun.VisualStudio2022", True)
    d.call("favourite", "DryRun.VisualStudio2022", True)
    d.call("favourite", "Nobody.KnowsThis", True)
    d.done()
    chosen = ["Visual Studio Code", "Spotify", "Notepad", "Calculator", "Microsoft Edge", "Visual Studio 2022"]
    assert [app["name"] for app in d.last("desk")["favourites"]] == chosen
    # The next start knows them, but only when the list of apps is there.
    again = sample(loaded=False)
    again.done()
    assert again.last("desk")["favourites"] == [] and again.last("desk")["has_apps"] is False
    again.desk.loaded()
    assert [app["name"] for app in again.last("desk")["favourites"]] == chosen and again.last("desk")["has_apps"] is True


def test_favourites_have_a_limit(d: Sample) -> None:
    d.call("favourite", "DryRun.VisualStudio2022", True)
    d.done()
    assert len(d.last("desk")["favourites"]) == 7
    d.desk._apps._apps.append(type(d.desk._apps._apps[0])("Eighth", "DryRun.Eighth"))
    mark = d.call("favourite", "DryRun.Eighth", True)
    d.done()
    assert d.hints(mark) == [desks.MANY_FAVOURITES]


def test_an_app_that_is_gone(d: Sample) -> None:
    mark = d.call("open_app", "DryRun.Gone")
    d.done()
    assert d.hints(mark) == [desks.NO_SUCH_APP] and d.actions() == []


@pytest.mark.parametrize("name, typed, kept", [
    ("GitHub", "github.com", {"name": "GitHub", "url": "https://github.com"}), ("", "https://news.example/today", {"name": "news.example", "url": "https://news.example/today"}),
    ("  My \n page ", " http://localhost:3000/ ", {"name": "My page", "url": "http://localhost:3000/"}), ("n" * 60, "a.example", {"name": "n" * 24, "url": "https://a.example"}),
    ("Search", "https://shop.example/find?q=tea", {"name": "Search", "url": "https://shop.example/find?q=tea"})])
def test_a_new_link(d: Sample, name: str, typed: str, kept: dict[str, str]) -> None:
    d.call("add_link", name, typed)
    d.done()
    assert d.last("desk")["links"][-1] == kept


@pytest.mark.parametrize("typed", ["javascript:alert(1)", "file:///C:/Windows", "C:\\Windows\\notepad.exe", "ftp://a.example", "https://user:word@a.example", "two words.example",
                                   "ms-settings:", "", "   ", "x" * 3000, "data://text/html,hi"])
def test_what_is_no_link(d: Sample, typed: str) -> None:
    d.done()
    before = d.last("desk")["links"]
    mark = d.call("add_link", "Name", typed)
    d.done()
    assert d.hints(mark) == [desks.NOT_A_LINK] and d.last("desk")["links"] == before


def test_links_have_a_limit_and_can_go(d: Sample) -> None:
    for n in range(4):
        mark = d.call("add_link", f"Link {n}", f"https://{n}.example/")
        d.done()
    links = d.last("desk")["links"]
    assert len(links) == 8 and d.hints(mark) == [] or d.hints(mark) == [desks.MANY_LINKS] and len(links) == 8
    d.call("remove_link", links[0]["url"])
    d.done()
    assert d.last("desk")["links"] == links[1:]
    d.call("add_link", "Other name", links[1]["url"])
    d.done()
    now = d.last("desk")["links"]
    assert [link["url"] for link in now].count(links[1]["url"]) == 1 and now[-1]["name"] == "Other name", "the same address again only gets the new name"


@pytest.mark.parametrize("damage", ["{", "[]", '{"city": 5}', '{"city": {"name": "X"}, "links": [], "favourites": null, "topic": "top", "language": "en", "full_screen": false}', "\x00"])
def test_a_damaged_file_of_choices(sample: Callable[..., Sample], tmp_path: Path, damage: str) -> None:
    """It is kept under another name, and the window starts with the usual choices."""
    folder = tmp_path / "one" / "root" / "data"
    folder.mkdir(parents=True)
    (folder / "desk.json").write_text(damage, encoding="utf-8")
    d = sample()
    d.done()
    assert len(d.last("desk")["links"]) == 6 and [file.read_text(encoding="utf-8") for file in folder.glob("desk.json.damaged-*")] == [damage]
    d.call("news", "sport", "hi")
    d.done()
    assert json.loads((folder / "desk.json").read_text(encoding="utf-8"))["topic"] == "sport"


def test_a_file_that_cannot_be_written(d: Sample, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jarvis.store.os.replace", lambda *_: (_ for _ in ()).throw(PermissionError(13, "in use", "desk.json", 32)))
    monkeypatch.setattr("jarvis.store.WRITE_PAUSE", 0)
    mark = d.call("news", "sport", "hi")
    d.done()
    assert d.hints(mark) == ["What you chose for the window couldn't be saved: another program is using the file. Close that program and try again."]


def test_full_screen_is_remembered(sample: Callable[..., Sample]) -> None:
    d = sample()
    assert d.desk.is_full_screen, "until somebody chooses the frame"
    wanted: list[bool | None] = []
    d.desk.turn_full_screen = lambda on: wanted.append(on) or False
    d.call("full_screen")
    d.done()
    assert not d.desk.is_full_screen and not sample().desk.is_full_screen and wanted == [None], "a click asks for the other one"
    assert d.desk.show_full_screen(True) is False and not d.desk.is_full_screen and wanted == [None, True], "what counts is what the window says"


def test_the_window_is_put_away_and_closed(d: Sample) -> None:
    """In full screen there is no frame with buttons for that, so the page has its own."""
    d.call("minimise")
    d.call("close")
    d.done()
    done: list[str] = []
    d.desk.minimise_window, d.desk.close_window = lambda: done.append("away"), lambda: done.append("closed")
    d.call("minimise")
    d.call("close")
    d.done()
    assert done == ["away", "closed"], "and nothing happened before there was a window"


def test_two_choices_at_the_same_moment(tmp_path: Path) -> None:
    """The owner clicks while a tool of Claude's changes something else. Neither of the two gets lost."""
    kept = choices.ChoiceFile(tmp_path / "desk.json")
    both = [threading.Thread(target=lambda: [kept.change(topic=topic) for topic in ("sport", "world") * 20]),
            threading.Thread(target=lambda: [kept.change(language=language) for language in ("en", "hi") * 20])]
    for each in both:
        each.start()
    for each in both:
        each.join()
    again = choices.ChoiceFile(tmp_path / "desk.json").now
    assert (kept.now.topic, kept.now.language) == (again.topic, again.language) == ("world", "hi")


# ---------------------------------------------------------------------------------------------------------------------
# The web: what goes out, and what comes back
# ---------------------------------------------------------------------------------------------------------------------

def report(**other: Any) -> dict[str, Any]:
    """What Open-Meteo answers, cut down to what is asked for."""
    days = [f"2026-12-{day}" for day in range(26, 32)] + ["2027-01-01", "2027-01-02"]
    return {"current": {"time": "2026-12-26T15:15", "temperature_2m": 22.6, "apparent_temperature": 21.4, "relative_humidity_2m": 41, "precipitation": 0.0, "weather_code": 2,
                        "is_day": 1, "pressure_msl": 1014.4, "wind_speed_10m": 7.6, "wind_direction_10m": 314, "visibility": 4240.0} | other,
            "daily": {"time": days, "weather_code": [0, 1, 45, 61, 75, 95, 3, 1234], "temperature_2m_max": [22.7] * 8, "temperature_2m_min": [-0.4] * 8,
                      "sunrise": [f"{day}T07:12" for day in days], "sunset": [f"{day}T17:31" for day in days], "precipitation_probability_max": [0, 5, None, 80, 90, 100, 0, 0],
                      "uv_index_max": [3.55] * 8}}


FEED = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Top stories</title>%s</channel></rss>"""


def item(title: str, source: str = "The Example Times", link: str = "https://news.google.com/rss/articles/CBMi?oc=5", at: str = "Sat, 26 Dec 2026 09:00:00 GMT") -> str:
    return f"<item><title>{title}</title><link>{link}</link><pubDate>{at}</pubDate><source url='https://x.example'>{source}</source></item>"


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, Any]]]:
    """Stands in for the web. Gives back every request."""
    requests: list[tuple[str, dict[str, Any]]] = []
    answers = {weather.FORECAST: json.dumps(report()).encode(),
               weather.PLACES: json.dumps({"results": [{"name": "Pune", "admin1": "Maharashtra", "country": "India", "latitude": 18.51957, "longitude": 73.85535}]}).encode()}

    def fetch(address: str, query: dict[str, Any]) -> bytes:
        requests.append((address, dict(query)))
        if address.startswith(news.FEED):
            return (FEED % (item("One bridge - The Example Times") + item("Two bridges"))).encode()
        return answers[address]

    monkeypatch.setattr(weather, "fetch", fetch)
    monkeypatch.setattr(news, "fetch", fetch)
    look_at_nothing(monkeypatch)
    return requests


def test_the_weather(sample: Callable[..., Sample], asked: list[tuple[str, dict[str, Any]]]) -> None:
    d = sample(trial=False)
    shown = d.events.all[d.events.until("weather")]
    assert {name: shown[name] for name in ("city", "region", "as_of", "temperature", "feels", "humidity", "wind", "wind_from", "sight", "sky", "words", "sunrise", "sunset", "uv",
                                           "rain_chance", "is_day")} == {
        "city": "New Delhi", "region": "India", "as_of": "15:15", "temperature": 23, "feels": 21, "humidity": 41, "wind": 8, "wind_from": "NW", "sight": 4.2, "sky": "partly",
        "words": "Partly cloudy", "sunrise": "07:12", "sunset": "17:31", "uv": 3.55, "rain_chance": 0, "is_day": True}
    assert [(day["name"], day["date"], day["sky"], day["words"], day["rain_chance"]) for day in shown["days"]] == [
        ("Today", "26 Dec", "clear", "Clear", 0), ("Tomorrow", "27 Dec", "clear", "Mostly clear", 5), ("Monday", "28 Dec", "fog", "Fog", None),
        ("Tuesday", "29 Dec", "rain", "Light rain", 80), ("Wednesday", "30 Dec", "snow", "Heavy snow", 90), ("Thursday", "31 Dec", "storm", "Thunderstorm", 100),
        ("Friday", "1 Jan", "cloud", "Overcast", 0), ("Saturday", "2 Jan", "cloud", "Unknown", 0)]
    place = next(query for address, query in asked if address == weather.FORECAST)
    assert (place["latitude"], place["longitude"]) == (28.62, 77.21) and set(place) == {"latitude", "longitude", "timezone", "forecast_days", "current", "daily"}


def test_another_city(sample: Callable[..., Sample], asked: list[tuple[str, dict[str, Any]]]) -> None:
    d = sample(trial=False)
    d.events.until("weather")
    mark = d.call("find_city", "  pune ")
    found = d.events.all[d.events.until("cities", mark)]
    assert found == {"type": "cities", "items": [{"name": "Pune", "region": "Maharashtra, India"}], "text": ""}
    mark = d.call("choose_city", 0)
    shown = d.events.all[d.events.until("weather", mark)]
    assert (shown["city"], shown["region"]) == ("Pune", "Maharashtra, India")
    assert (weather.PLACES, {"name": "pune", "count": 6, "language": "en", "format": "json"}) in asked
    assert [(query["latitude"], query["longitude"]) for address, query in asked if address == weather.FORECAST][-1] == (18.52, 73.86), "a place to about a kilometre"
    assert json.loads((d.paths.data / "desk.json").read_text(encoding="utf-8"))["city"]["name"] == "Pune"


def test_no_such_city(d: Sample, monkeypatch: pytest.MonkeyPatch) -> None:
    d.desk._is_trial = False
    monkeypatch.setattr(weather, "fetch", lambda *_: b"{}")
    mark = d.call("find_city", "Xyzzy")
    assert d.events.all[d.events.until("cities", mark)] == {"type": "cities", "items": [], "text": 'No place called "Xyzzy" was found.'}


def test_the_news(sample: Callable[..., Sample], asked: list[tuple[str, dict[str, Any]]], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(news, "country_of_this_pc", lambda: "IN")
    d = sample(trial=False)
    shown = d.events.all[d.events.until("news")]
    assert (shown["topic"], shown["language"]) == ("top", "en") and shown["items"] == [
        {"title": title, "source": "The Example Times", "url": "https://news.google.com/rss/articles/CBMi?oc=5", "at": 1798275600} for title in ("One bridge", "Two bridges")]
    mark = d.call("news", "sport", "hi")
    d.events.until("desk", mark, topic="sport", language="hi")
    d.events.until("news", mark, topic="sport", language="hi")
    assert [request for request in asked if request[0].startswith(news.FEED)] == [
        (news.FEED, {"hl": "en-IN", "gl": "IN", "ceid": "IN:en"}), (f"{news.FEED}/headlines/section/topic/SPORTS", {"hl": "hi", "gl": "IN", "ceid": "IN:hi"})]


def test_strange_news(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever writes a headline can put anything into it. It stays text, and only links to https count."""
    feed = FEED % "".join([
        item("&lt;img src=x onerror=alert(1)&gt; news"), item("Not a web page", link="javascript:alert(1)"), item("Not safe", link="http://a.example/"), item("", source="Nobody"),
        item("w" * 5000), item("Without a time", at="yesterday"), "<item></item>"])
    monkeypatch.setattr(news, "fetch", lambda *_: feed.encode())
    found = news.headlines("top", "en")
    assert [(headline["title"][:40], headline["at"] > 0) for headline in found] == [("<img src=x onerror=alert(1)> news", True), ("w" * 40, True), ("Without a time", False)]
    assert len(found[1]["title"]) == news.LONGEST_HEADLINE
    monkeypatch.setattr(news, "fetch", lambda *_: (FEED % "".join(item(f"Number {n}") for n in range(99))).encode())
    assert len(news.headlines("top", "en")) == news.MOST_HEADLINES
    for broken in (b"", b"<html><body>Sign in", b"\xff\xfe\x00", b"<!DOCTYPE x [<!ENTITY a SYSTEM 'file:///C:/Windows/win.ini'>]><rss>&a;</rss>"):
        monkeypatch.setattr(news, "fetch", lambda *_, broken=broken: broken)
        with pytest.raises(WebProblem, match="The news can't be read"):
            news.headlines("top", "en")


@pytest.mark.parametrize("answer", [b"", b"<html>", b"[]", b"5", b"{}", json.dumps({"current": {}, "daily": {}}).encode(), json.dumps(report(temperature_2m=None)).encode(),
                                    json.dumps(report(weather_code=[1])).encode()])
def test_strange_weather(monkeypatch: pytest.MonkeyPatch, answer: bytes) -> None:
    monkeypatch.setattr(weather, "fetch", lambda *_: answer)
    with pytest.raises(WebProblem):
        weather.forecast(weather.City("X", "Y", 1.0, 2.0))


def test_without_internet(sample: Callable[..., Sample], monkeypatch: pytest.MonkeyPatch) -> None:
    """It says so, tries again after a minute, and shows the weather when the connection is back."""
    is_back = threading.Event()

    def fetch(address: str, query: dict[str, Any]) -> bytes:
        if not is_back.is_set():
            raise WebProblem("There is no connection.")
        return json.dumps(report()).encode() if address == weather.FORECAST else (FEED % item("Back")).encode()
    monkeypatch.setattr(weather, "fetch", fetch)
    monkeypatch.setattr(news, "fetch", fetch)
    monkeypatch.setattr("jarvis.desk.media.NowPlaying", NoPlayer)
    monkeypatch.setattr(desks, "WEB_AGAIN", 0.3)
    d = sample(trial=False)
    assert d.events.all[d.events.until("no_weather")] == {"type": "no_weather", "city": "New Delhi", "region": "India", "text": "There is no connection."}
    assert d.events.all[d.events.until("no_news")] == {"type": "no_news", "topic": "top", "language": "en", "text": "There is no connection."}
    is_back.set()
    d.events.until("weather", seconds=5)
    d.events.until("news", seconds=5)


def test_the_connection_is_back_and_the_weather_the_same(sample: Callable[..., Sample], asked: list[tuple[str, dict[str, Any]]], monkeypatch: pytest.MonkeyPatch) -> None:
    """The window says that there is no connection, so it has to hear of the weather although nothing in it is new. A new page is told the same."""
    d = sample(trial=False)
    d.events.until("weather")
    with_connection, told = weather.fetch, Told()

    def fetch(*_: Any) -> bytes:
        raise WebProblem("There is no connection.")
    monkeypatch.setattr(weather, "fetch", fetch)
    mark = d.call("refresh")
    d.events.until("no_weather", mark)
    for event in d.events.all:
        told.add(event)
    assert [event["type"] for event in told.again() if "weather" in event["type"]] == ["weather", "no_weather"]
    monkeypatch.setattr(weather, "fetch", with_connection)
    mark = d.call("refresh")
    told.add(d.events.all[d.events.until("weather", mark)])
    assert [event["type"] for event in told.again() if "weather" in event["type"]] == ["weather"]


@pytest.mark.parametrize("trouble", [IncompleteRead(b"half"), RemoteDisconnected("gone"), TimeoutError(), URLError("no such name"), ConnectionResetError()])
def test_an_answer_that_breaks_off(monkeypatch: pytest.MonkeyPatch, trouble: Exception) -> None:
    def refuse(*_: Any, **__: Any) -> None:
        raise trouble
    monkeypatch.setattr(web, "urlopen", refuse)
    with pytest.raises(WebProblem, match="There is no connection"):
        web.fetch(weather.FORECAST, {})


def test_an_answer_that_is_packed(monkeypatch: pytest.MonkeyPatch) -> None:
    packed = gzip.compress(b"news " * 100)
    answers = iter([packed, packed[:-9], packed[:12] + b"\xff" * 30, b"plain"])

    class Answer(io.BytesIO):
        headers = {"Content-Encoding": "gzip"}
    monkeypatch.setattr(web, "urlopen", lambda *_, **__: Answer(next(answers)))
    assert web.fetch(news.FEED, {}) == b"news " * 100
    for _ in range(3):
        with pytest.raises(WebProblem):
            web.fetch(news.FEED, {})


def test_what_a_request_tells_the_site(monkeypatch: pytest.MonkeyPatch) -> None:
    """The place and the topic, and nothing about the owner or this PC."""
    seen: list[Any] = []

    class Answer:
        headers: dict[str, str] = {}

        def __enter__(self) -> Answer:
            return self

        def __exit__(self, *_: object) -> None:
            pass

        def read(self, most: int) -> bytes:
            return json.dumps(report()).encode()

    monkeypatch.setattr(web, "urlopen", lambda request, timeout: seen.append((request, timeout)) or Answer())
    weather.forecast(weather.City("Secret village", "Hidden region", 1.23, 4.56))
    request, seconds = seen[0]
    parts = urlsplit(request.full_url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == weather.FORECAST and seconds == web.SECONDS and request.data is None
    assert parse_qs(parts.query)["latitude"] == ["1.23"] and "Secret" not in request.full_url and "Hidden" not in request.full_url
    assert set(request.header_items()) == {("Accept-encoding", "gzip")}


def test_a_trial_never_leaves_this_pc(sample: Callable[..., Sample], asked: list[tuple[str, dict[str, Any]]]) -> None:
    d = sample()
    for given in (("refresh",), ("news", "sport", "en"), ("find_city", "Pune"), ("choose_city", 0)):
        d.call(*given)
    d.done()
    time.sleep(0.5)
    assert asked == [] and d.last("cities")["items"] == [] and "dry run" in d.last("cities")["text"].lower()


# ---------------------------------------------------------------------------------------------------------------------
# The gauges and the programs, with the real PC
# ---------------------------------------------------------------------------------------------------------------------

def test_the_gauges_tell_the_truth() -> None:
    measured = gauges.Gauges()
    time.sleep(1)
    now = measured.look()
    memory, swap, disk = psutil.virtual_memory(), psutil.swap_memory(), psutil.disk_usage("C:\\")
    assert abs(now["memory"]["percent"] - memory.percent) <= 3 and abs(now["memory"]["total"] - memory.total / 1024**3) < 0.1
    assert abs(now["swap"]["total"] - swap.total / 1024**3) < 0.3 and 0 <= now["swap"]["percent"] <= 100
    assert len(now["cores"]) == psutil.cpu_count() and all(0 <= core <= 100 for core in now["cores"]) and abs(now["cpu"] - sum(now["cores"]) / len(now["cores"])) <= 1
    assert abs(now["on_for"] - (time.time() - psutil.boot_time())) < 60 or now["on_for"] > 0, "Windows counts from the last start, psutil from the last full one"
    battery = psutil.sensors_battery()
    assert (now["battery"] is None) == (battery is None) and (battery is None or abs(now["battery"]["percent"] - battery.percent) <= 1
                                                             and now["battery"]["charging"] == battery.power_plugged)
    system = next(drive for drive in gauges.disks() if drive["drive"] == "C:")
    assert system["total"] == disk.total and abs(system["free"] - disk.free) < 200_000_000 and not system["removable"]


def test_the_speed_of_the_processor_is_the_one_of_the_task_manager(monkeypatch: pytest.MonkeyPatch) -> None:
    """psutil answers with a fixed number here, whatever the processor does. Windows counts what it really runs at, in percent of its usual speed."""
    speed = gauges._Speed()
    time.sleep(0.5)
    now, usual = speed.look(), psutil.cpu_freq().max / 1000
    assert now is not None and 0.1 <= now <= usual * 5
    percent = iter([35.0, 131.6, 0.0])

    def counted(counter: Any, form: int, kind: None, found: Any) -> int:
        found._obj.value = next(percent)
        return 0

    monkeypatch.setattr(speed, "_pdh", SimpleNamespace(PdhCollectQueryData=lambda query: 0, PdhGetFormattedCounterValue=counted))
    speed._usual = 1.19
    assert [speed.look() for _ in range(3)] == [0.4, 1.6, None]


def test_a_pc_that_does_not_count_its_speed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gauges, "PERFORMANCE", r"\No Such Thing(_Total)\Nothing")
    measured = gauges.Gauges()
    time.sleep(0.2)
    look = measured.look()
    assert look["ghz"] is None and 0 <= look["cpu"] <= 100


def test_the_traffic(monkeypatch: pytest.MonkeyPatch) -> None:
    amounts, clock = iter([(1_000_000, 50_000), (1_500_000, 50_000), (200, 10)]), iter([10.0, 12.0, 13.0])
    monkeypatch.setattr(gauges.time, "monotonic", lambda: next(clock))
    flow = gauges._Flow(lambda: next(amounts))
    assert flow.look() == (250_000, 0) and flow.all == (1_500_000, 50_000)
    assert flow.look() == (0, 0) and flow.all == (200, 10), "the network was started anew"


def test_the_programs() -> None:
    """What is listed is running, the biggest first, and only what has a window can be asked to close."""
    class Windows:
        def windows(self) -> list[WindowInfo]:
            return [WindowInfo(1, "Title", "Python.exe", "The Python of this test")]
    listed = programs.programs(Windows())
    running = {(p.info["name"] or "").lower() for p in psutil.process_iter(["name"])}
    assert 5 <= len(listed) <= programs.MOST_BY_MEMORY + programs.MOST_BY_PROCESSOR
    assert [entry["memory"] for entry in listed] == sorted((entry["memory"] for entry in listed), reverse=True)
    assert len({entry["program"].lower() for entry in listed} - running) <= 1, "one of them may have ended in the meantime"
    assert all(entry["can_close"] == (entry["program"].lower() == "python.exe") for entry in listed)


def test_closing_a_program(d: Sample, monkeypatch: pytest.MonkeyPatch) -> None:
    """Notepad of the dry run asks whether to save, so it stays. Nothing is ever ended by force."""
    monkeypatch.setattr(programs, "CLOSING_SECONDS", 0.5)
    mark = d.call("close_program", "SPOTIFY.exe")
    d.done()
    assert d.hints(mark) == ["Spotify is closed."] and d.actions() == [("close_window", 2)]
    mark = d.call("close_program", "notepad.exe")
    d.done()
    assert d.hints(mark) == ["Notepad is still open. It may be asking you to save something."]
    mark = d.call("close_program", "spotify.exe")
    d.done()
    assert d.hints(mark) == ["It has no open window any more."]


def test_the_list_of_programs_is_made_only_while_it_is_open(d: Sample) -> None:
    time.sleep(0.5)
    assert d.events.find("programs") is None
    mark = d.call("programs", True)
    d.events.until("programs", mark, seconds=6)
    d.events.until("programs", d.events.until("programs", mark) + 1, seconds=6)
    d.call("programs", False)
    d.done()
    time.sleep(1.2)
    mark = len(d.events)
    time.sleep(2.5)
    assert d.events.find("programs", mark) is None


# ---------------------------------------------------------------------------------------------------------------------
# Coming back every few seconds, and resting
# ---------------------------------------------------------------------------------------------------------------------

def test_the_gauges_rest_while_nobody_can_see_them(d: Sample) -> None:
    d.events.until("gauges", d.events.until("gauges") + 1, seconds=5)
    d.call("seen", False)
    d.done()
    time.sleep(0.3)
    mark = len(d.events)
    time.sleep(2.5)
    assert d.events.find("gauges", mark) is None
    mark = d.call("seen", True)
    began = time.monotonic()
    d.events.until("gauges", mark, seconds=2)
    assert time.monotonic() - began < 0.7, "they are there at once when the window comes back"


def test_a_round() -> None:
    done, wanted = [], [True]
    turn = Round("test", 60, lambda: done.append(time.monotonic()), lambda: wanted[0])
    turn.start()
    wait_until(lambda: len(done) == 1, 2)
    turn.call()
    wait_until(lambda: len(done) == 2, 2, "at once when it is called")
    wanted[0] = False
    turn.call()
    time.sleep(0.2)
    assert len(done) == 2, "not while nobody wants it"
    turn.stop()
    turn.thread.join(2)
    assert not turn.thread.is_alive()


def test_a_round_says_when_it_comes_back() -> None:
    done: list[float] = []
    turn = Round("test", 60, lambda: done.append(1) or 0.05, lambda: True)
    turn.start()
    wait_until(lambda: len(done) >= 4, 2)
    turn.stop()
    turn.thread.join(2)


def test_trouble_in_a_round_is_told_once(monkeypatch: pytest.MonkeyPatch) -> None:
    told: list[str] = []
    monkeypatch.setattr("jarvis.desk.rounds.log.error", told.append)
    count = [0]

    def job() -> None:
        count[0] += 1
        if count[0] not in (4, 5):
            raise RuntimeError
    turn = Round("test", 0.02, job, lambda: True)
    turn.start()
    wait_until(lambda: count[0] >= 10, 3)
    turn.stop()
    turn.thread.join(2)
    assert told == ["desk-test", "desk-test"], "once before it worked, and once when it broke again"


def test_the_sliders_follow_the_keys_of_the_pc(sample: Callable[..., Sample], asked: list[tuple[str, dict[str, Any]]], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desks, "BRIGHTNESS_EVERY", 0.05)
    monkeypatch.setattr(desks, "SOUND_EVERY", 0.05)
    d = sample(trial=False)
    d.events.until("brightness")
    d.events.until("sound")
    mark = len(d.events)
    d.pc.set_brightness(35)
    d.pc.set_volume(12)
    wait_until(lambda: d.last("brightness")["percent"] == 35 and d.last("sound")["volume"] == 12, 3, "what the keys have changed")
    assert len([event for event in d.events.all[mark:] if event["type"] in ("brightness", "sound")]) == 2


@pytest.mark.parametrize("nothing", [lambda: None, lambda: (_ for _ in ()).throw(PcProblem("Windows doesn't answer."))])
def test_a_screen_that_cannot_be_dimmed(d: Sample, monkeypatch: pytest.MonkeyPatch, nothing: Callable[[], None]) -> None:
    """The slider rests. Nobody is told again and again, and it is looked for less often."""
    monkeypatch.setattr(d.pc, "brightness", nothing)
    monkeypatch.setattr(d.pc, "volume", lambda: (_ for _ in ()).throw(PcProblem("no loudspeaker")))
    mark = len(d.events)
    assert [d.desk._show_brightness(), d.desk._show_brightness(), d.desk._show_sound(), d.desk._show_sound()] == [desks.NOT_THERE_AGAIN] * 4
    assert d.events.all[mark:] == [{"type": "brightness", "percent": None}, {"type": "sound", "volume": None, "muted": False}]


def test_the_same_is_not_told_twice(d: Sample) -> None:
    """Except for a slider, which has already moved and waits for an answer."""
    def told(*given: Any) -> int:
        mark = len(d.events)
        for _ in range(3):
            d.call(*given)
        d.done()
        return len([event for event in d.events.all[mark:] if event["type"] in ("sound", "brightness", "desk")])
    assert told("mute", False) <= 1 and told("mute", True) == 1 and told("news", "world", "en") == 1
    assert told("volume", 50) == 3 and told("brightness", 40) == 3


def test_the_weekday_of_a_headline() -> None:
    """The times in a feed are written as in an e-mail."""
    moment = datetime.fromisoformat("2026-12-26T14:30:00+05:30")
    assert news._seconds(format_datetime(moment)) == round(moment.timestamp()) and news._seconds(None) == news._seconds("soon") == 0


def test_the_moon() -> None:
    """Checked against the almanac: new on 9 December 2026, full on 24 December 2026."""
    age = lambda day, hour: weather.moon_age(datetime(2026, 12, day, hour, tzinfo=weather.UTC))
    assert min(age(9, 1), 1 - age(9, 1)) < 0.03 and abs(age(24, 1) - 0.5) < 0.03
