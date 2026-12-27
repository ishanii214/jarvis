"""What stands around the conversation, in the page: every button does what it says, every gauge shows its number, and all of it with a running App too."""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import desk_data
from desk_data import GB, ICON, gauges, headlines, reminder, usual, weather
from devtools import HeadlessEdge, Page
from helpers import contents, wait_until
from jarvis.desk import desk as desks
from jarvis.desk.weather import City
from jarvis.pc.dry_run import DryRunPc
from jarvis.ui import bridge
from jarvis.ui.bridge import PARTS
from page_tools import card, new_page, send, settle, show, state, taken
from test_page_use import live, page, press, shown, text_of                                                              # noqa: F401

pytestmark = pytest.mark.window

TODAY = datetime.now()


def is_known(given: list[Any]) -> bool:
    """Whether Python would do anything with a call. It is only asked, nothing is done."""
    desk = desks.Desk.__new__(desks.Desk)
    desk._pc, desk._cities = object.__new__(DryRunPc), [City(str(n), "", 0.0, 0.0) for n in range(3)]
    return desk._what_to_do(tuple(given)) is not None


def test_no_name_is_taken_twice() -> None:
    """All scripts of the page are put into one. Of two functions with the same name only the last would be left, and nothing would say so."""
    names: list[str] = []
    for part in PARTS:
        if part.endswith(".js"):
            names += re.findall(r"^(?:async )?(?:function|class|const|let) +([\w$]+)", (Path(bridge.__file__).parent / part).read_text(encoding="utf-8"), re.MULTILINE)
    assert len(names) > 200 and {name for name in names if names.count(name) > 1} == set()


def calls(page: Page) -> list[list[Any]]:                                                                                 # noqa: F811
    """What the page has asked for since the last time. Python has to know every one of them."""
    given = page.run("window.taken.splice(0)")
    assert [call for call in given if call["name"] == "desk" and not is_known(call["given"])] == [], "nobody answers these"
    return [[call["name"], *call["given"]] for call in given]


def desk(*given: Any) -> list[list[Any]]:
    return [["desk", *given]]


def click(page: Page, selector: str) -> None:                                                                             # noqa: F811
    """A real click in the middle. What lies there has to be the button and nothing else."""
    place = page.run("""s => { const e = document.querySelector(s); if (!e) return "isn't there"; if (e.disabled) return "is disabled"; e.scrollIntoView({block: "nearest"});
      const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2, hit = document.elementFromPoint(x, y);
      return e.contains(hit) ? [x, y] : `is covered by ${hit?.outerHTML.slice(0, 80)}`; }""", selector)
    assert isinstance(place, list), f"{selector} {place}"
    page.click_at(*place)


def pop(page: Page) -> str:                                                                                               # noqa: F811
    """The title of what is open beside something."""
    return page.run('document.getElementById("pop").hidden ? "" : document.getElementById("pop-title").textContent')


def day_words(day: datetime) -> str:
    return f"{day:%A} {day.day} {day:%B}"


@pytest.fixture
def desktop(page: Page) -> Page:                                                                                          # noqa: F811
    """The page of an ordinary PC, with nothing asked for yet."""
    send(page, *usual(), {"type": "mic", "state": "on"}, {"type": "voice", "on": True}, {"type": "can_stop", "on": True},
         {"type": "voice_used", "text": "Voice: Callum", "can_open": True}, state("idle"))
    settle(page)
    assert all(call[:2] == ["desk", "icons"] or call == ["ready"] for call in calls(page))
    return page


# ---------------------------------------------------------------------------------------------------------------------
# Every button
# ---------------------------------------------------------------------------------------------------------------------

LINKS = ("Gmail", "WhatsApp", "YouTube", "Meet", "Calendar", "Instagram")
LAUNCHER = '!document.getElementById("launcher").hidden && document.querySelector("#launcher-tabs [aria-selected=true]").dataset.tab'
# The button, what the page then asks Python for, and what the owner sees: the title of what opens, or something that is true.
BUTTONS: dict[str, tuple[list[list[Any]], str]] = {
    "#new": ([["new_conversation"]], ""), "#large": ([], 'document.body.classList.contains("large")'), "#mic": ([["set_mic", False]], ""), "#voice": ([["set_voice", False]], ""),
    "#stop": ([["stop"]], ""), "#ring": ([["talk"]], ""), "#voice-name": ([["open_voice_panel"]], ""), "#send": ([["send_text", "Hello"]], ""),
    "#date": ([], f"pop: {day_words(TODAY)}"), "#clock": ([], "pop: Timer and reminders"), "#city": ([], "pop: Weather for"), "#links-edit": ([], "pop: Your links"),
    **{f"#{name}": (desk("programs", True), "pop: What is using this PC") for name in ("hungry", "cpu", "ram")},
    "#energy": (desk("windows_page", "battery"), ""), "#bin-open": (desk("windows_page", "bin"), ""), "#bin-empty": (desk("empty_bin"), ""),
    "#net": (desk("windows_page", "network"), ""), "#mute": (desk("mute", True), ""), "#refresh": (desk("refresh"), ""), "#full-screen": (desk("full_screen"), ""),
    "#news-language": (desk("news", "top", "hi"), ""), "#month-back": ([], "month: -1"), "#month-on": ([], "month: 1"),
    "#drives > :nth-child(1)": (desk("drive", "C:"), ""), "#drives > :nth-child(2)": (desk("drive", "D:"), ""),
    **{f"#links li:nth-child({n + 1}) button": ([["open_link", f"https://{name.lower()}.example/"]], "") for n, name in enumerate(LINKS)},
    **{f"#power [data-power={name}]": (desk("power", name), "") for name in ("shut_down", "restart", "sleep")}, "#power [data-power=lock]": (desk("lock"), ""),
    "#menu [data-open=programs]": (desk("apps"), f'({LAUNCHER}) === "programs"'), "#menu [data-open=folders]": ([], f'({LAUNCHER}) === "folders"'),
    "#menu [data-open=settings]": ([], f'({LAUNCHER}) === "settings"'),
    **{f"#favourites li:nth-child({n + 1}) button": (desk("open_app", f"app{n}"), "") for n in range(5)},
    **{f"#topics [data-topic={name}]": (desk("news", name, "en"), "") for name in ("top", "world", "business", "tech", "sport", "films", "science", "health")},
    **{f"#folders [data-folder={name}]": (desk("folder", name), "") for name in ("desktop", "documents", "downloads", "pictures")},
    **{f"[data-media={name}]": (desk("media", name), "") for name in ("previous", "play_pause", "next")},
    **{f"#headlines li:nth-child({n + 1}) button": ([["open_link", f"https://news.example/{n}"]], "") for n in range(6)},
    "#pages button:nth-child(3)": ([], 'document.querySelector("#pages button:nth-child(3)").getAttribute("aria-current") === "true"'),
    f"#days li:nth-child({TODAY.day}) button": ([], f"pop: {day_words(TODAY)}"), "#days li:nth-child(1) button": ([], f"pop: {day_words(TODAY.replace(day=1))}"),
    "#days li:nth-child(28) button": ([], f"pop: {day_words(TODAY.replace(day=28))}"),
}


def test_every_button_does_something(desktop: Page) -> None:
    """Each one that can be seen stands in the list above, is hit by the mouse, and does exactly what stands there."""
    seen = set(desktop.run("""names => { const known = new Set(names.flatMap(s => [...document.querySelectorAll(s)]));
      return [...document.querySelectorAll("main button, header button")].filter(b => b.checkVisibility() && !known.has(b) && !b.closest("#examples")
        && !b.closest("#days") && !b.closest("#pages")).map(b => b.outerHTML.slice(0, 90)); }""", list(BUTTONS)))
    assert seen == set(), "nobody has said what these are for"
    wrong = {}
    for name, (asks, shows) in BUTTONS.items():
        if name == "#send":
            desktop.run('document.getElementById("input").value = "Hello"')
        month = desktop.run('document.getElementById("month-name").textContent')
        click(desktop, name)
        settle(desktop, 0.03)
        got = [call for call in calls(desktop) if call[:2] != ["desk", "icons"]]
        kind, _, what = shows.partition(": ")
        if kind == "pop":
            is_shown = pop(desktop) == what
        elif kind == "month":
            by = int(what)
            first = (TODAY.replace(day=1) + timedelta(days=32 if by > 0 else -1)).replace(day=1)
            is_shown = desktop.run('document.getElementById("month-name").textContent') == f"{first:%B %Y}" != month
            click(desktop, "#month-on" if by < 0 else "#month-back")
        else:
            is_shown = desktop.run(shows) if shows else pop(desktop) == "" and not desktop.run(LAUNCHER)
        if got != asks or not is_shown:
            wrong[name] = got, pop(desktop), shows
        # Back to where it was
        if name == "#large":
            click(desktop, name)
        if pop(desktop) or desktop.run(LAUNCHER):
            desktop.key("Escape")
            settle(desktop, 0.03)
            assert pop(desktop) == "" and not desktop.run(LAUNCHER), name
        desktop.run('document.getElementById("input").value = ""; document.getElementById("send").blur()')
        calls(desktop)
        time.sleep(0.02)
    assert wrong == {}


def test_the_same_with_the_keyboard(desktop: Page) -> None:
    """Whoever can't use a mouse presses Enter. The ring has its own keys, see test_page_use."""
    wrong = {}
    for name, (asks, shows) in BUTTONS.items():
        if name in ("#send", "#ring", "#large", "#month-back", "#month-on"):
            continue
        desktop.run("s => document.querySelector(s).focus()", name)
        desktop.key("Enter")
        settle(desktop, 0.02)
        got = [call for call in calls(desktop) if call[:2] != ["desk", "icons"]]
        kind, _, what = shows.partition(": ")
        if got != asks or kind == "pop" and pop(desktop) != what:
            wrong[name] = got, pop(desktop)
        if pop(desktop) or desktop.run(LAUNCHER):
            desktop.key("Escape")
            settle(desktop, 0.02)
        calls(desktop)
    assert wrong == {}


# ---------------------------------------------------------------------------------------------------------------------
# Every gauge
# ---------------------------------------------------------------------------------------------------------------------

RINGS = """(() => { const part = e => parseFloat(e.getAttribute("stroke-dasharray"));
  return Object.fromEntries(["cpu", "ram", "energy", "clock", "date"].map(id => [id, [...document.querySelectorAll(`#${id} svg .value`)].map(e => [part(e), e.classList.contains("high")])])); })()"""


def texts(page: Page) -> dict[str, str]:                                                                                  # noqa: F811
    return page.run('Object.fromEntries([...document.querySelectorAll("[data-now]")].map(e => [e.dataset.now, e.textContent]))')


def test_the_gauges_show_their_numbers(page: Page) -> None:                                                               # noqa: F811
    threads = page.run("navigator.hardwareConcurrency")
    cores = [min(100, 7 * n + 3) for n in range(threads)]
    send(page, gauges(cpu=73, cores=cores, ghz=2.9, memory={"percent": 91, "used": 7.0, "total": 7.7}, swap={"percent": 38, "used": 6.1, "total": 16.0},
                      battery={"percent": 17, "charging": False, "minutes": 95}, on_for=2 * 86400 + 5 * 3600 + 60,
                      net={"down": 1_250_000, "up": 900, "all_down": 4_350_000_000, "all_up": 999}))
    time.sleep(1.1)         # the time since the start is counted with the clock
    now, rings = texts(page), page.run(RINGS)
    assert {name: now[name] for name in ("cpu", "ghz", "ram", "swap", "battery", "charging", "down", "up", "all-down", "all-up", "uptime")} == {
        "cpu": "73%", "ghz": "2.9 GHz", "ram": "91%", "swap": "38%", "battery": "17%", "charging": "1:35 left", "down": "1.2 MB/s", "up": "900 B/s", "all-down": "4.1 GB",
        "all-up": "999 B", "uptime": "2 d 5 h"}
    assert rings["cpu"] == [[73, False], *[[core, False] for core in cores]] and rings["ram"] == [[91, True], [38, False]] and rings["energy"] == [[17, True]]
    assert page.run('["cpu", "ram"].map(id => document.getElementById(id).getAttribute("aria-label"))') == [
        "Processor 73%. What is using it", "Memory 7 of 7.7 GB. What is using it"]
    send(page, gauges(cpu=0, cores=[0] * threads, memory={"percent": 50, "used": 4.0, "total": 8.0}, battery={"percent": 17, "charging": True, "minutes": None}, on_for=3660))
    time.sleep(1.1)
    now, rings = texts(page), page.run(RINGS)
    assert (now["cpu"], now["charging"], now["uptime"]) == ("0%", "Charging", "1 h 1 min") and rings["cpu"][0] == [0, False]
    assert rings["ram"][0] == [50, False] and rings["energy"] == [[17, False]], "one that is charging is no reason to worry"


def test_the_clock(page: Page) -> None:                                                                                   # noqa: F811
    seen = set()
    for _ in range(12):
        before = datetime.now()
        shown_time, seconds, ring = page.run('[document.querySelector("#digital b").textContent, document.querySelector("#digital small").textContent, '
                                             'parseFloat(document.querySelectorAll("#clock .value")[0].getAttribute("stroke-dasharray"))]')
        seen.add(seconds)
        assert abs((datetime.strptime(f"{before:%Y-%m-%d} {shown_time}:{seconds}", "%Y-%m-%d %H:%M:%S") - before).total_seconds()) < 1.6
        assert abs(ring - int(seconds) / 60 * 100) < 0.01
        time.sleep(0.25)
    assert len(seen) >= 3, "it goes on every second"
    now = texts(page)
    assert (now["month"], now["day"], now["weekday"]) == (f"{TODAY:%B}", str(TODAY.day), f"{TODAY:%A}")
    assert page.run('document.querySelector("#days .today").textContent') == f"{TODAY.day:02d}"


INK = """way => { const c = document.querySelector(`[data-graph=${way}]`), d = c.getContext("2d").getImageData(0, 0, c.width, c.height).data, tops = [];
  for (let x = 0; x < c.width; x++) { let top = c.height; for (let y = c.height - 1; y >= 0; y--) if (d[(y * c.width + x) * 4 + 3] > 60) top = y; tops.push(1 - top / c.height); }
  return tops; }"""


def test_the_graphs_follow_the_traffic(page: Page) -> None:                                                               # noqa: F811
    """The newest second stands on the right, and the most of the last 90 seconds reaches the top."""
    speeds = [0] * 40 + [1_000_000] * 10 + [500_000] * 10
    for speed in speeds:
        page.run(f"jarvis.receive([{json.dumps(gauges(net={'down': speed, 'up': 0, 'all_down': 1, 'all_up': 1}))}])")
    tops = page.run(INK, "down")
    step = len(tops) / 89
    at = lambda seconds_ago: tops[int(len(tops) - 1 - seconds_ago * step)]
    assert at(15) > 0.85 and 0.35 < at(4) < 0.65 and at(40) < 0.15 and at(75) == 0, "nothing is drawn for the time before the start"
    assert max(page.run(INK, "up")) < 0.15


def test_drives_memory_and_bin(desktop: Page) -> None:
    rows = desktop.run("""[...document.querySelectorAll("#drives > *")].map(b => [b.querySelector("b").textContent, b.querySelector("span").textContent,
      Math.round(parseFloat(b.querySelector("i").style.width)), b.querySelector(".bar").classList.contains("high"), b.title])""")
    assert rows == [["C: Local Disk", "336 GB free", 29, False, "C: Local Disk: 139 GB of 475 GB in use. Open it"],
                    ["D: ESD-USB", "13.0 GB free", 59, False, "D: ESD-USB: 19.0 GB of 32.0 GB in use. Open it"]]
    assert desktop.run('[...document.querySelectorAll("#hungry li")].map(e => [e.querySelector("span").textContent, e.querySelector("b").textContent])') == [
        ["Google Chrome", "1.9 GB"], ["Claude", "1.8 GB"], ["Windows services", "640 MB"]]
    assert texts(desktop)["bin"] == "3 items\n4.3 MB"
    send(desktop, {"type": "bin", "items": 0, "bytes": 0}, {"type": "disks", "items": [{"drive": "C:", "name": "Local Disk", "removable": False, "free": 5 * GB, "total": 475 * GB}]})
    assert texts(desktop)["bin"] == "Empty" and desktop.run('document.getElementById("bin-empty").disabled')
    assert desktop.run('document.querySelectorAll("#drives .high").length') == 1, "a disk that is nearly full"


def test_the_weather(desktop: Page) -> None:
    now = texts(desktop)
    assert (now["degrees"], now["sky"], now["weather-time"]) == ("23°C", "Partly cloudy", "Updated 14:30") and desktop.run('document.getElementById("city").textContent') == "New Delhi"
    details = dict(desktop.run('[...document.querySelectorAll("#details div")].map(e => [e.querySelector("dt").textContent, e.querySelector("dd").textContent])'))
    assert details == {"Humidity:": "66%", "Feels like:": "24°", "Rain:": "2%", "Visibility:": "7 km", "Wind:": "9 km/h (SE)", "Sunrise:": "07:12", "Sunset:": "17:31",
                       "UV index:": "3.55", "Moon:": "Waning gibbous"}
    days = desktop.run('[...document.querySelectorAll("#forecast li")].map(e => [e.querySelector("b").textContent, e.querySelector(":scope > svg use").getAttribute("href"), e.querySelector("span").textContent, e.lastElementChild.previousElementSibling.textContent])')
    assert [day[0] for day in days] == ["Tomorrow"] + [f"{TODAY + timedelta(days=n):%A}" for n in range(2, 7)] and days[0][1:] == ["#s-rain", "22° / 8°12%", "Light rain"]
    # What was there stays when the connection is gone, and it says so.
    send(desktop, {"type": "no_weather", "city": "New Delhi", "region": "India", "text": "There is no connection."})
    now = texts(desktop)
    assert (now["degrees"], now["sky"], now["weather-time"]) == ("23°C", "Partly cloudy", "There is no connection.")
    # At night the moon shines, in its shape of that day.
    send(desktop, weather(is_day=False, sky="clear", words="Clear", moon=0.5))
    assert desktop.run('document.querySelectorAll("#sky svg circle").length') == 5


def test_music(desktop: Page) -> None:
    place = 'parseFloat(document.querySelector("#player .track i").style.width)'
    assert (texts(desktop)["song"], texts(desktop)["artist"]) == ("Clair de lune", "Claude Debussy, Spotify")
    before, minutes = desktop.run(place), texts(desktop)["song-time"]
    assert re.fullmatch(r"1:0\d / 5:03", minutes)
    time.sleep(2.2)
    assert desktop.run(place) > before and texts(desktop)["song-time"] != minutes, "it goes on by itself between two looks"
    # An app that wrote the time down a minute ago, and plays faster than usual
    paused = {"type": "playing", "title": "Clair de lune", "artist": "", "app": "Spotify", "on": False, "at": 100, "as_of": int(time.time()) - 60, "speed": 1.5, "length": 303}
    send(desktop, paused | {"on": True})
    assert texts(desktop)["song-time"] in ("3:10 / 5:03", "3:11 / 5:03", "3:12 / 5:03")
    send(desktop, paused | {"on": True, "as_of": int(time.time()) - 86400})
    assert (texts(desktop)["song-time"], desktop.run(place)) == ("5:03 / 5:03", 100), "never more than there is"
    send(desktop, paused)
    before = texts(desktop)["song-time"]
    time.sleep(1.2)
    assert before == texts(desktop)["song-time"] == "1:40 / 5:03" and desktop.run('document.querySelector("[data-media=play_pause] use").getAttribute("href")') == "#i-play"
    send(desktop, paused | {"at": 4330, "length": 7300})
    assert texts(desktop)["song-time"] == "1:12:10 / 2:01:40", "a film"
    send(desktop, paused | {"title": "", "app": "", "at": 0, "length": 0})
    assert (texts(desktop)["song"], texts(desktop)["song-time"], desktop.run(place)) == ("Nothing is playing", "", 0)


# ---------------------------------------------------------------------------------------------------------------------
# Sound and brightness
# ---------------------------------------------------------------------------------------------------------------------

def slider_at(page: Page, name: str, part: float) -> tuple[float, float]:                                                 # noqa: F811
    left, top, width, height = page.run("id => { const r = document.getElementById(id).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }", name)
    assert height > 60 > width, "they stand upright"
    return left + width / 2, top + height * (1 - part)


def mouse(page: Page, kind: str, place: tuple[float, float]) -> None:                                                     # noqa: F811
    page.call("Input.dispatchMouseEvent", type=kind, x=place[0], y=place[1], button="left", buttons=0 if kind == "mouseReleased" else 1, clickCount=1)


def test_the_sound_follows_the_slider(desktop: Page) -> None:
    mouse(desktop, "mousePressed", slider_at(desktop, "volume", 0.65))
    for step in range(12):
        mouse(desktop, "mouseMoved", slider_at(desktop, "volume", 0.65 - step * 0.05))
        time.sleep(0.05)
    # What Windows says meanwhile doesn't pull it out of the owner's hand.
    send(desktop, {"type": "sound", "volume": 65, "muted": False})
    held = desktop.run('Number(document.getElementById("volume").value)')
    while_held = calls(desktop)
    mouse(desktop, "mouseReleased", slider_at(desktop, "volume", 0.1))
    settle(desktop)
    last = calls(desktop)
    assert held < 25 and 3 <= len(while_held) <= 8 and [call[:2] for call in while_held + last] == [["desk", "volume"]] * len(while_held + last)
    values = [call[2] for call in while_held + last]
    assert values == sorted(values, reverse=True) and values[-1] == desktop.run('Number(document.getElementById("volume").value)') and len(last) == 1
    assert texts(desktop)["volume"] == f"{values[-1]}%"
    send(desktop, {"type": "sound", "volume": 80, "muted": False})
    assert desktop.run('Number(document.getElementById("volume").value)') == 80


def test_the_sound_that_goes_back(desktop: Page) -> None:
    """Let go where it was taken: Windows still has to hear of it, because it followed the mouse on its way."""
    mouse(desktop, "mousePressed", slider_at(desktop, "volume", 0.65))
    settle(desktop)
    calls(desktop)
    for part in (0.5, 0.35, 0.5, 0.65):
        mouse(desktop, "mouseMoved", slider_at(desktop, "volume", part))
        time.sleep(0.03)
    value = desktop.run('Number(document.getElementById("volume").value)')
    mouse(desktop, "mouseReleased", slider_at(desktop, "volume", 0.65))
    settle(desktop)
    assert calls(desktop)[-1] == ["desk", "volume", value]
    send(desktop, {"type": "sound", "volume": 20, "muted": False})
    assert (desktop.run('Number(document.getElementById("volume").value)'), texts(desktop)["volume"]) == (20, "20%"), "it is free again"


def test_brightness_waits_for_the_end(desktop: Page) -> None:
    mouse(desktop, "mousePressed", slider_at(desktop, "brightness", 0.4))
    for step in range(8):
        mouse(desktop, "mouseMoved", slider_at(desktop, "brightness", 0.4 + step * 0.07))
        time.sleep(0.04)
    assert calls(desktop) == []
    mouse(desktop, "mouseReleased", slider_at(desktop, "brightness", 0.9))
    settle(desktop)
    asked = calls(desktop)
    assert len(asked) == 1 and asked[0][:2] == ["desk", "brightness"] and asked[0][2] >= 80 and asked[0][2] % 5 == 0


def test_the_sliders_with_the_keyboard(desktop: Page) -> None:
    desktop.run('document.getElementById("volume").focus()')
    desktop.key("ArrowUp")
    desktop.key("ArrowUp")
    settle(desktop)
    assert [call for call in calls(desktop)][-1] == ["desk", "volume", 67]
    desktop.run('document.getElementById("brightness").focus()')
    desktop.key("ArrowDown")
    settle(desktop)
    assert calls(desktop) == desk("brightness", 35)


def test_muted_and_without_sound(desktop: Page) -> None:
    send(desktop, {"type": "sound", "volume": 65, "muted": True})
    assert texts(desktop)["volume"] == "Off" and desktop.run('document.getElementById("mute").getAttribute("aria-pressed")') == "true"
    click(desktop, "#mute")
    assert calls(desktop) == desk("mute", False)
    send(desktop, {"type": "sound", "volume": None, "muted": False}, {"type": "brightness", "percent": None})
    assert desktop.run('["volume", "brightness", "mute"].every(id => document.getElementById(id).disabled)') and texts(desktop)["volume"] == texts(desktop)["brightness"] == "--"


# ---------------------------------------------------------------------------------------------------------------------
# Reminders and the timer
# ---------------------------------------------------------------------------------------------------------------------

def test_the_timer(desktop: Page) -> None:
    click(desktop, "#clock")
    assert desktop.run('document.activeElement.getAttribute("aria-label")') == "For what"
    press(desktop, "5 min", "#pop-body")
    desktop.type("  tea ")
    press(desktop, "10 min", "#pop-body")
    assert calls(desktop) == [["desk", "remind", "Your 5 minute timer is up", "+5", "none"]] + desk("remind", "tea", "+10", "none")
    desktop.run("""document.querySelector('#pop-body [aria-label="Minutes"]').focus()""")
    for typed in ("0", "1441", "2.5", ""):
        desktop.run("t => { document.activeElement.value = t; }", typed)
        desktop.key("Enter")
        settle(desktop, 0.03)
        assert calls(desktop) == [], typed
    desktop.run("""document.querySelector('#pop-body [aria-label="Minutes"]').focus()""")
    desktop.type("7")
    desktop.key("Enter")
    settle(desktop)
    assert calls(desktop) == desk("remind", "Your 7 minute timer is up", "+7", "none")
    # What comes back is in the list at once, and the clock counts down.
    send(desktop, {"type": "reminders", "items": [reminder(1, "Call the dentist", 90), reminder(9, "Tea", 5)], "past": []})
    assert "Tea" in text_of(desktop, "#pop-body ul") and re.fullmatch(r"[0-5]:\d\d", texts(desktop)["timer"]) and "Tea" in texts(desktop)["next"]


def test_deleting_asks_twice(desktop: Page) -> None:
    click(desktop, "#clock")
    press(desktop, "Delete", "#pop-body li:first-child")
    assert calls(desktop) == [] and "Sure?" in text_of(desktop, "#pop-body ul")
    press(desktop, "Sure?", "#pop-body")
    assert calls(desktop) == desk("unremind", "r1")
    press(desktop, "Delete", "#pop-body li:first-child")
    time.sleep(4.2)
    assert "Sure?" not in text_of(desktop, "#pop-body ul"), "after four seconds the first click is forgotten"
    press(desktop, "Delete", "#pop-body li:first-child")
    assert calls(desktop) == []


def test_a_reminder_for_a_day(desktop: Page) -> None:
    click(desktop, "#month-on")
    day = (TODAY.replace(day=1) + timedelta(days=32)).replace(day=15)
    click(desktop, "#days li:nth-child(15) button")
    assert pop(desktop) == day_words(day) and ("No reminders on this day." in text_of(desktop, "#pop-body") or "Water the plants" in text_of(desktop, "#pop-body"))
    press(desktop, "Add reminder", "#pop-body")
    assert calls(desktop) == [], "about what?"
    desktop.run("""document.querySelector('#pop-body [aria-label="What"]').focus()""")
    desktop.type("Pay the rent")
    desktop.run("""document.querySelector('#pop-body [aria-label="Time"]').value = "18:30"; document.querySelector('#pop-body [aria-label="How often"]').value = "monthly";
      document.querySelector('#pop-body [aria-label="What"]').focus()""")
    desktop.key("Enter")
    settle(desktop)
    assert calls(desktop) == desk("remind", "Pay the rent", f"{day:%Y-%m-%d}T18:30", "monthly")
    send(desktop, {"type": "reminders", "items": [{"id": "r7", "text": "Pay the rent", "due": f"{day:%Y-%m-%d}T18:30:00", "repeat": "monthly"}], "past": []})
    assert "18:30 Pay the rent" in text_of(desktop, "#pop-body ul") and desktop.run('[...document.querySelectorAll("#days .busy")].map(e => e.textContent)') == ["15"]
    click(desktop, "#pop-close")
    assert pop(desktop) == "" and desktop.run("document.activeElement.textContent") == "15", "back to the day that was clicked"
    click(desktop, "#month-on")
    assert desktop.run('[...document.querySelectorAll("#days .busy")].map(e => e.textContent)') == ["15"], "it comes back every month"


def test_a_day_that_is_over(desktop: Page) -> None:
    click(desktop, "#month-back")
    click(desktop, "#days li:nth-child(3) button")
    assert text_of(desktop, "#pop-body") == "Nothing is left of that day." and desktop.run('document.querySelectorAll("#pop-body input").length') == 0


@pytest.mark.parametrize("repeat, first, on", [
    ("daily", "2027-01-30", [30, 31]), ("weekdays", "2027-01-01", [1, 4, 5, 6, 7, 8, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22, 25, 26, 27, 28, 29]),
    ("weekly", "2027-01-05", [5, 12, 19, 26]), ("monthly", "2026-12-31", [31]), ("yearly", "2026-01-09", [9]), ("none", "2027-01-20", [20])])
def test_the_days_with_reminders(page: Page, repeat: str, first: str, on: list[int]) -> None:                              # noqa: F811
    """January 2027, which begins on a Friday."""
    months = (2027 - TODAY.year) * 12 + 1 - TODAY.month
    for _ in range(abs(months)):
        click(page, "#month-on" if months > 0 else "#month-back")
    assert page.run('document.getElementById("month-name").textContent') == "January 2027"
    send(page, {"type": "reminders", "items": [{"id": "r1", "text": "x", "due": f"{first}T09:00:00", "repeat": repeat}], "past": []})
    assert page.run('[...document.querySelectorAll("#days .busy")].map(e => Number(e.textContent))') == on


def test_the_31st_in_a_shorter_month(page: Page) -> None:                                                                 # noqa: F811
    months = (2027 - TODAY.year) * 12 + 2 - TODAY.month
    for _ in range(abs(months)):
        click(page, "#month-on" if months > 0 else "#month-back")
    send(page, {"type": "reminders", "items": [{"id": "r1", "text": "x", "due": "2026-12-31T09:00:00", "repeat": "monthly"}], "past": []})
    assert page.run('[...document.querySelectorAll("#days .busy")].map(e => Number(e.textContent))') == [28] and page.run('document.querySelectorAll("#days li").length') == 28


def test_the_days_with_the_arrow_keys(desktop: Page) -> None:
    """One stop for the Tab key, not 31. A reminder that comes meanwhile doesn't take the focus away."""
    stops = 'document.querySelectorAll("#days button:not([tabindex=\\"-1\\"])").length'
    assert desktop.run(stops) == 1
    desktop.run('document.querySelector("#days button[tabindex=\\"0\\"]").focus()')
    where = "Number(document.activeElement.textContent)"
    assert desktop.run(where) == TODAY.day
    desktop.key("Home")
    assert desktop.run(where) == 1
    desktop.key("ArrowRight")
    desktop.key("ArrowRight")
    assert desktop.run(where) == 3 and desktop.run(stops) == 1
    send(desktop, {"type": "reminders", "items": [], "past": []})
    assert desktop.run(where) == 3
    desktop.key("ArrowLeft")
    desktop.key("End")
    assert desktop.run(where) == desktop.run('document.querySelectorAll("#days li").length')
    desktop.key("ArrowRight")
    assert desktop.run(where) == desktop.run('document.querySelectorAll("#days li").length'), "there is nothing behind the last one"


# ---------------------------------------------------------------------------------------------------------------------
# Opening things
# ---------------------------------------------------------------------------------------------------------------------

def test_the_list_of_apps(desktop: Page) -> None:
    click(desktop, "#menu [data-open=programs]")
    assert "Getting the list" in text_of(desktop, "#launcher-note")
    send(desktop, desk_data.apps(60))
    assert desktop.run('document.querySelectorAll("#launcher-list li").length') == 60 and "60 apps" in text_of(desktop, "#launcher-note")
    settle(desktop, 0.3)
    asked = [name for call in calls(desktop) if call[:2] == ["desk", "icons"] for name in call[2]]
    assert 6 < len(asked) < 60 and len(set(asked)) == len(asked), "icons only for those that can be seen"
    send(desktop, {"type": "icon", "id": asked[0], "picture": ICON})
    assert desktop.run("id => document.querySelectorAll(`#launcher [data-icon=\"${id}\"] img`).length", asked[0]) == 1
    desktop.type("note")
    settle(desktop)
    names = desktop.run('[...document.querySelectorAll("#launcher-list .name")].map(e => e.textContent)')
    assert names and all("note" in name.lower() for name in names)
    desktop.key("Enter")
    settle(desktop)
    assert calls(desktop)[-1] == ["desk", "open_app", "app2"] and not desktop.run(LAUNCHER)
    assert desktop.run("document.activeElement.id") == "input", "the next words go to Jarvis"


def test_an_app_beside_the_core(desktop: Page) -> None:
    click(desktop, "#menu [data-open=programs]")
    send(desktop, desk_data.apps(12))
    calls(desktop)
    star = "id => { const b = document.querySelector(`#launcher-list [data-app=\"${id}\"] .star`); b.click(); return b.getAttribute('aria-pressed'); }"
    assert desktop.run(star, "app0") == "true" and desktop.run(star, "app5") == "false"
    assert [call for call in calls(desktop) if call[1] == "favourite"] == [["desk", "favourite", "app0", False], ["desk", "favourite", "app5", True]]


@pytest.mark.parametrize("tab", ["folders", "settings"])
def test_every_place_in_the_launcher(desktop: Page, tab: str) -> None:
    """Python knows all of them, and there is none that only Python knows."""
    asked = []
    count = 0
    while True:
        click(desktop, f"#menu [data-open={tab}]")
        names = desktop.run('[...document.querySelectorAll("#launcher-list .open")].map(e => e.textContent)')
        if count == len(names):
            break
        count += 1
        desktop.run("n => document.querySelectorAll('#launcher-list .open')[n].click()", count - 1)
        asked += calls(desktop)
    places = {tuple(call[1:]) for call in asked}
    if tab == "folders":
        assert places == {("folder", name) for name in desks.FOLDERS} | {("windows_page", "pc"), ("windows_page", "bin")}
    else:
        assert places == {("windows_page", name) for name in desks.WINDOWS_PAGES if name not in ("pc", "bin")}


def test_what_is_using_this_pc(desktop: Page) -> None:
    click(desktop, "#ram")
    assert calls(desktop) == desk("programs", True) and "Looking what is running" in text_of(desktop, "#pop-body")
    send(desktop, desk_data.programs())
    rows = desktop.run('[...document.querySelectorAll("#pop-body li")].map(e => e.innerText.replace(/\\s+/g, " "))')
    assert len(rows) == 14 and rows[0] == "Program 0 CPU 100% 97.6 GB Close" and "Close" not in rows[1], "one without a window can't be asked to close"
    press(desktop, "Close", "#pop-body li:first-child")
    send(desktop, desk_data.programs())
    assert calls(desktop) == [] and "Sure?" in text_of(desktop, "#pop-body li:first-child"), "the new list doesn't take the button away"
    press(desktop, "Sure?", "#pop-body")
    assert calls(desktop) == desk("close_program", "program0.exe")
    desktop.key("Escape")
    assert calls(desktop) == desk("programs", False) and desktop.run("document.activeElement.id") == "ram"


def test_another_city(desktop: Page) -> None:
    click(desktop, "#city")
    desktop.key("Enter")
    assert calls(desktop) == []
    desktop.type("Pune")
    desktop.key("Enter")
    settle(desktop)
    assert calls(desktop) == desk("find_city", "Pune") and "Searching" in text_of(desktop, "#pop-body ul")
    send(desktop, {"type": "cities", "items": [], "text": 'No place called "Pune" was found.'})
    assert "No place called" in text_of(desktop, "#pop-body ul")
    send(desktop, desk_data.cities())
    desktop.run('document.querySelectorAll("#pop-body .choice")[2].click()')
    assert calls(desktop) == desk("choose_city", 2) and pop(desktop) == "" and texts(desktop)["weather-time"] == "Getting the weather"


def test_links(desktop: Page) -> None:
    click(desktop, "#links-edit")
    desktop.type("github.com")
    desktop.run("""document.querySelector('#pop-body [aria-label="Name"]').focus()""")
    desktop.type("GitHub")
    desktop.key("Enter")
    settle(desktop)
    assert calls(desktop) == desk("add_link", "GitHub", "github.com") and desktop.run('[...document.querySelectorAll("#pop-body input")].every(e => !e.value)')
    press(desktop, "Remove", "#pop-body li:nth-child(2)")
    press(desktop, "Sure?", "#pop-body")
    assert calls(desktop) == desk("remove_link", "https://whatsapp.example/")


# ---------------------------------------------------------------------------------------------------------------------
# The news
# ---------------------------------------------------------------------------------------------------------------------

def titles(page: Page) -> list[str]:                                                                                      # noqa: F811
    return page.run('[...document.querySelectorAll("#headlines .title")].map(e => e.textContent)')


def test_the_pages_of_the_news(edge: HeadlessEdge, tmp_path: Path) -> None:
    """They turn by themselves, and stand still while the mouse is on them. For this page, a second is over after a twentieth of one."""
    page = new_page(edge)                                                                                                 # noqa: F811
    page.call("Page.addScriptToEvaluateOnNewDocument", source="const later = window.setTimeout; window.setTimeout = (job, time, ...more) => later(job, time / 20, ...more);")
    show(page, tmp_path)
    send(page, *usual())
    first = titles(page)
    assert first[0].startswith("1. ") and len(first) >= 4
    page.wait("one => document.querySelector('#headlines .title')?.textContent !== one", first[0], seconds=5)
    assert titles(page)[0].startswith(f"{len(first) + 1}. ")
    x, y = page.run('(r => [r.left + 20, r.top + 20])(document.getElementById("headlines").getBoundingClientRect())')
    page.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y)
    now = titles(page)
    time.sleep(3.5)
    assert titles(page) == now
    assert page.errors() == []
    page.close()


def test_another_topic(desktop: Page) -> None:
    click(desktop, "#topics [data-topic=sport]")
    send(desktop, next(event for event in usual() if event["type"] == "desk") | {"topic": "sport"})
    assert text_of(desktop, "#headlines") == "Getting the news" and desktop.run('document.querySelector("#topics [aria-selected=true]").textContent') == "Sport"
    late = {"type": "news", "topic": "top", "language": "en", "as_of": 1, "items": headlines(5, "Late", "x")}
    send(desktop, late)
    assert text_of(desktop, "#headlines") == "Getting the news", "what comes for the topic before doesn't count any more"
    send(desktop, late | {"topic": "sport", "items": []})
    assert text_of(desktop, "#headlines") == "There is no news here."
    send(desktop, late | {"topic": "sport", "items": headlines(5, "In time", "x")})
    assert titles(desktop)[0] == "1. In time"
    send(desktop, {"type": "no_news", "topic": "sport", "language": "en", "text": "There is no connection."})
    assert titles(desktop)[0] == "1. In time", "old news are better than none"


# ---------------------------------------------------------------------------------------------------------------------
# What strangers have written, and what lies on top
# ---------------------------------------------------------------------------------------------------------------------

def test_strange_names_stay_text(page: Page) -> None:                                                                     # noqa: F811
    """Whoever names an app, a song, a drive or a headline can't bring a script or a picture into the window."""
    bad = '<img src=x onerror="window.hit = 1">'
    send(page, *usual(), {"type": "desk", "links": [{"name": bad, "url": "https://a.example/"}], "favourites": [{"id": bad, "name": bad}], "topic": "top", "language": "en", "has_apps": True},
         {"type": "disks", "items": [{"drive": "C:", "name": bad, "removable": False, "free": 1, "total": 2}]}, {"type": "hungry", "items": [{"name": bad, "memory": 5}]},
         {"type": "playing", "title": bad, "artist": bad, "app": bad, "on": True, "at": 1, "length": 9}, weather(city=bad, region=bad, words=bad),
         {"type": "news", "topic": "top", "language": "en", "as_of": 1, "items": [{"title": bad, "source": bad, "url": "https://a.example/", "at": 0}]},
         {"type": "reminders", "items": [reminder(1, bad, 30)], "past": []})
    seen = page.run('["links", "favourites", "drives", "hungry", "player", "headlines", "next-up", "city", "sky-words"].map(id => document.getElementById(id).textContent.includes("<img src=x"))')
    assert seen == [True] * 9
    click(page, "#cpu")
    send(page, {"type": "programs", "items": [{"program": bad, "name": bad, "cpu": 1, "memory": 1, "can_close": True}]})
    assert "<img src=x" in text_of(page, "#pop-body")
    click(page, "#city")
    send(page, {"type": "cities", "items": [{"name": bad, "region": bad}], "text": ""})
    assert "<img src=x" in text_of(page, "#pop-body")
    click(page, "#menu [data-open=programs]")
    send(page, {"type": "apps", "items": [{"id": bad, "name": bad}]})
    assert "<img src=x" in text_of(page, "#launcher-list")
    assert page.run("[window.hit, document.querySelectorAll('img[src=\"x\"]').length]") == [None, 0]


def test_a_card_comes_first(desktop: Page) -> None:
    """Whatever lies open closes when Jarvis asks something, so that the question can't be missed. The PC around it goes on."""
    click(desktop, "#clock")
    send(desktop, state("approval"), card())
    assert pop(desktop) == "" and shown(desktop, "#card")
    click(desktop, "#menu [data-open=folders]")
    assert desktop.run(LAUNCHER) == "folders", "in the wide window there is room beside the card"
    calls(desktop)
    desktop.key("Escape")
    assert calls(desktop) == [["answer_card", "c1", "no"]], "for a card, Esc is a clear no"


def test_a_click_beside_it_closes_it(desktop: Page) -> None:
    click(desktop, "#clock")
    desktop.click_at(*desktop.run('(r => [r.left + r.width / 2, r.top + 4])(document.getElementById("log").getBoundingClientRect())'))
    assert pop(desktop) == ""
    click(desktop, "#clock")
    click(desktop, "#clock")
    assert pop(desktop) == "", "the same click again closes it"


def test_what_opens_stays_inside_the_window(edge: HeadlessEdge, tmp_path: Path) -> None:
    """Also when its button stands at the edge, and when the window becomes smaller meanwhile."""
    for size in ("small", "here"):
        page = new_page(edge, size)                                                                                       # noqa: F811
        show(page, tmp_path)
        send(page, *usual())
        outside = {}
        names = ("#clock", "#city", "#links-edit", "#cpu", "#days li:nth-child(1) button", "#days li:last-child button")
        seen = [name for name in names if page.run("s => document.querySelector(s).checkVisibility()", name)]
        assert len(seen) == {"small": 4, "here": 6}[size]
        for name in seen:
            click(page, name)
            if name == "#cpu":
                send(page, desk_data.programs())
            box = page.run('(r => [r.left, r.top, innerWidth - r.right, innerHeight - r.bottom].map(Math.round))(document.getElementById("pop").getBoundingClientRect())')
            if min(box) < 0:
                outside[name] = box
            page.key("Escape")
        assert outside == {}, size
        assert page.errors() == []
        page.close()


def test_the_page_says_when_nobody_can_see_it(desktop: Page) -> None:
    hide = 'is => { Object.defineProperty(document, "hidden", {get: () => is, configurable: true}); document.dispatchEvent(new Event("visibilitychange")); }'
    desktop.run(hide, True)
    assert calls(desktop) == desk("seen", False)
    desktop.run(hide, False)
    assert calls(desktop) == desk("seen", True)


# ---------------------------------------------------------------------------------------------------------------------
# With a running App, which only writes down what it would do to the PC
# ---------------------------------------------------------------------------------------------------------------------

def agree(page: Page) -> None:                                                                                            # noqa: F811
    """A click on the yes of a card that the owner has had in front of them long enough."""
    page.run("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 750))))")          # from its first frame on
    click(page, "#card-yes")


def told(p: Any) -> list[tuple[Any, ...]]:
    """What Windows would have been told."""
    if not p.jarvis.paths.dry_run_log.exists():
        return []
    lines = [json.loads(line) for line in contents(p.jarvis.paths.dry_run_log).splitlines()]
    looks = {"installed_apps", "windows", "volume", "brightness", "bin_content", "app_icon", "clipboard_text"}
    return [(line["action"], *line["args"].values()) for line in lines if line["action"] not in looks]


@pytest.fixture
def running(live: Callable[..., Any]) -> Any:                                                                             # noqa: F811
    p = live(settings={})
    p.page.wait('document.body.dataset.state === "idle"', seconds=60)
    p.page.wait('document.querySelectorAll("#favourites li").length === 6 && document.querySelector("#cpu b").textContent !== "--"')
    return p


def test_real_clicks_reach_windows(running: Any) -> None:
    page = running.page                                                                                                   # noqa: F811
    click(page, "#favourites li:nth-child(4) button")
    wait_until(lambda: ("open_app", "Notepad") in told(running), 5, "the app")
    page.wait('document.getElementById("line").textContent === "Opening Notepad."')
    click(page, "#folders [data-folder=downloads]")
    click(page, "#energy")
    click(page, "[data-media=next]")
    click(page, "#power [data-power=lock]")
    done = [("open_app", "Notepad"), ("open_path", str(running.jarvis.paths.downloads)), ("open_in_windows", "ms-settings:batterysaver"), ("media_key", "next"), ("lock",)]
    wait_until(lambda: told(running) == done, 5, "the rest")
    click(page, "#menu [data-open=programs]")
    page.wait('document.querySelectorAll("#launcher-list li").length === 7')
    page.type("calc")
    page.key("Enter")
    wait_until(lambda: told(running)[-1] == ("open_app", "Calculator"), 5, "the calculator")
    click(page, "#links li:nth-child(3) button")
    wait_until(lambda: told(running)[-1] == ("open_url", "https://www.youtube.com/"), 5, "the link")


def test_shutting_down_and_changing_ones_mind(running: Any) -> None:
    """A click, the card, a yes, the countdown over the conversation, and Stop it."""
    page = running.page                                                                                                   # noqa: F811
    click(page, "#power [data-power=shut_down]")
    page.wait('document.getElementById("card").checkVisibility() && document.body.dataset.state === "approval"')
    assert text_of(page, "#card-title") == "Shut down the PC?" and "30 second countdown" in text_of(page, "#card-body")
    page.key("Escape")
    page.wait('!document.getElementById("card").checkVisibility()')
    time.sleep(0.3)
    assert not running.jarvis.app._power.running
    click(page, "#power [data-power=shut_down]")
    page.wait('document.getElementById("card").checkVisibility()')
    agree(page)
    page.wait('document.getElementById("countdown").checkVisibility()')
    assert running.jarvis.app._power.running and "Shutting down" in text_of(page, "#countdown")
    click(page, "#countdown-stop")
    page.wait('!document.getElementById("countdown").checkVisibility()')
    assert not running.jarvis.app._power.running and told(running) == []


def test_the_bin(running: Any) -> None:
    page = running.page                                                                                                   # noqa: F811
    send(page, {"type": "bin", "items": 3, "bytes": 4_500_000})           # a dry run doesn't look by itself
    click(page, "#bin-empty")
    page.wait('document.getElementById("card").checkVisibility()')
    assert "for good" in text_of(page, "#card") and "3 items, 4.3 MB" in text_of(page, "#card-body")
    # Words that were meant for something else, and come just as the card opens, don't delete anything.
    page.click("#input")
    page.type("yes")
    page.key("Enter")
    page.wait('document.getElementById("line").textContent.startsWith("Answer the card first")')
    assert told(running) == [] and page.run('[document.getElementById("card").checkVisibility(), document.getElementById("input").value]') == [True, "yes"]
    agree(page)
    page.wait('document.querySelector("[data-now=bin]").textContent === "Empty"')
    assert told(running) == [("empty_bin",)]


def test_a_timer_with_everything_behind_it(running: Any) -> None:
    """The reminder of a click is the same as one from the conversation: Claude finds it, and it is there after a new start."""
    page, j = running.page, running.jarvis                                                                                # noqa: F811
    click(page, "#clock")
    page.type("Turn off the oven")
    press(page, "1 min", "#pop-body")
    page.wait('document.querySelector("[data-now=next]").textContent.includes("Turn off the oven")')
    assert re.fullmatch(r"0:\d\d|1:00", texts(page)["timer"])
    assert [r.text for r in j.app._reminders.active()] == ["Turn off the oven"] and "Turn off the oven" in contents(j.paths.reminders_file)
    turn = j.ask("call list_reminders {}")
    assert any("Turn off the oven" in json.dumps(body, ensure_ascii=False) for body in j.bodies) and turn.problems == []
    page.key("Escape")
    # A page that had to be loaded again is told everything once more.
    before = texts(page)
    page.run("jarvis.receive([{type: 'gauges', cpu: 1, cores: [], ghz: null, memory: {percent: 1, used: 1, total: 1}, swap: {percent: 1, used: 1, total: 1}, net: {down: 1, up: 1, all_down: 1, all_up: 1}, battery: null, on_for: 1}])")
    page.wait('document.querySelector("#ram b").textContent !== "1%"')
    assert texts(page)["next"] == before["next"]


def test_the_sound_from_the_window_to_windows(running: Any) -> None:
    page = running.page                                                                                                   # noqa: F811
    running.jarvis.app.use_desk(("mute", False))                          # in a dry run nobody has asked for the sound yet
    page.wait('!document.getElementById("volume").disabled')
    page.click_at(*slider_at(page, "volume", 0.8))
    wait_until(lambda: any(action[0] == "set_volume" for action in told(running)), 5, "the sound")
    page.wait('/^(7[5-9]|8[0-5])%$/.test(document.querySelector("[data-now=volume]").textContent)')
    settle(page, 0.3)
    value = [action[1] for action in told(running) if action[0] == "set_volume"][-1]
    assert page.run('Number(document.getElementById("volume").value)') == value and 75 <= value <= 85


def test_a_page_that_is_loaded_again(running: Any, tmp_path: Path) -> None:
    page = running.page                                                                                                   # noqa: F811
    show(page, tmp_path)
    page.run('window.toPython(JSON.stringify(["ready", []]))')
    page.wait('document.querySelectorAll("#favourites li").length === 6 && document.querySelector("#cpu b").textContent !== "--"')
    page.wait('document.querySelectorAll("#links li").length === 6 && document.body.dataset.state === "idle"')
