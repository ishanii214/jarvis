"""The panel for Jarvis's voice and the name in the status line, as the owner sees and uses them (checks H19 and H21 of docs/FEATURE-1-ELEVENLABS.md)."""
from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from devtools import HeadlessEdge, Page
from fake_elevenlabs import FakeElevenLabs
from helpers import contents, wait_until
from page_tools import (SCRIPT, SIZES, VOICE_NAMES, VOICE_SCENES, LivePage, card, new_page, prepare_voice, send, settle, show, state,
                        taken)
from talking import Talker
from test_page import CONTRAST, LAYOUT
from test_page_use import Recorder, api, focus, page, press, shown, text_of                                              # noqa: F401

pytestmark = pytest.mark.window

FEW = [{"id": "a1", "name": "Arthur", "about": "male, en-british"}, {"id": "b2", "name": "Colin", "about": "male, British"}, {"id": "c3", "name": "Mum", "about": ""}]

INTRODUCTION = ("ElevenLabs can give Jarvis a more natural voice. That needs a key from your ElevenLabs account. Without one, Jarvis keeps its built-in voice. Open the key page, "
                "sign in and create a key. If you are asked what it may do, allow text to speech, speech to text and reading voices. Copy it straight away. The page shows it only "
                "once. Paste it here and save. Open the key page Your ElevenLabs key Save key")
ALWAYS = ('With ElevenLabs, what you say after "Hey Jarvis" or while Jarvis waits for your answer goes to ElevenLabs as sound, and so does the text Jarvis reads aloud. ElevenLabs '
          'keeps both in the history of your account. Until "Hey Jarvis", nothing you say leaves this PC. It uses the credit of that account, and a free account may not be enough. '
          "You have to be 18 or older. The key is kept in a file on this PC and is only ever sent to ElevenLabs.")
LATER = 'You can also do this later: press "Voice: built-in" at the bottom of the window.'
OPEN = 'document.getElementById("voice-panel").checkVisibility()'


def panel(**more: Any) -> dict[str, Any]:
    return {"type": "voice_panel", "open": True, "has_key": True, "message": "", "kind": "info", "voices": FEW, "chosen": "a1"} | more


NO_KEY = panel(has_key=False, voices=[], chosen="")


def used(text: str = "Voice: Arthur", can_open: bool = True) -> dict[str, Any]:
    return {"type": "voice_used", "text": text, "can_open": can_open}


def words(page: Page) -> str:
    """What stands in the panel, as it was written."""
    text = page.run("""(() => { const texts = document.createTreeWalker(document.getElementById("voice-panel"), NodeFilter.SHOW_TEXT), found = [];
      while (texts.nextNode()) if (texts.currentNode.data.trim() && texts.currentNode.parentElement.checkVisibility()) found.push(texts.currentNode.data);
      return found.join(" "); })()""")
    return re.sub(r"\s+", " ", text).strip().replace("ElevenLabs key:", "ElevenLabs key")


def controls(page: Page) -> list[tuple[str, str, bool]]:
    """What a screen reader finds in the panel: kind, name, and whether it is chosen."""
    nodes = page.call("Accessibility.getFullAXTree")["nodes"]
    state_of = lambda n: any(p["name"] == "checked" and p["value"].get("value") in (True, "true") for p in n.get("properties", []))
    return [(n["role"]["value"], n["name"]["value"], state_of(n)) for n in nodes if not n["ignored"] and n.get("role", {}).get("value") in ("button", "radio", "textbox")]


# ---------------------------------------------------------------------------------------------------------------------
# H21: how it looks. look.py makes the pictures for the eyes.
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("name", VOICE_SCENES)
def test_h21_nothing_is_cut_off(edge: HeadlessEdge, tmp_path: Path, size: str, name: str) -> None:
    page = new_page(edge, size)
    show(page, tmp_path)
    prepare_voice(page, name)
    found = page.run(LAYOUT)
    page.close()
    assert found == []


@pytest.mark.parametrize("name", ["voice key", "eight voices"])
def test_h21_contrast(page: Page, name: str) -> None:                                                                    # noqa: F811
    prepare_voice(page, name)
    for kind in ("info", "busy", "error", "ok"):
        send(page, panel(**VOICE_SCENES[name]) | {"kind": kind, "message": "Something to read."})
        settle(page, 0.2)
        result = page.run(CONTRAST)
        assert result["bad"] == [] and result["looked"] > 40


@pytest.mark.parametrize("size, most", [("small", 130), ("normal", 200), ("large", 200)])
def test_h21_the_status_line(edge: HeadlessEdge, tmp_path: Path, size: str, most: int) -> None:
    page = new_page(edge, size)
    show(page, tmp_path)
    prepare_voice(page, "status line")
    height, width, whole, cut, title = page.run("""(e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
      return [r.height, r.width, e.textContent, s.textOverflow === "ellipsis" && e.scrollWidth > e.clientWidth, e.title]; })(document.getElementById("voice-name"))""")
    assert (height, whole, cut, title) == (20, f"Voice: {VOICE_NAMES[0]}", True, "Choose Jarvis's voice") and width == pytest.approx(most, abs=0.5)
    left = page.run("""["14:32", "82%, charging", "100%", "6.1 of 7.7 GB", "Voice: ", "under $0.01"].map(words => {
      const all = [...document.querySelectorAll("body *")].filter(e => e.checkVisibility() && e.textContent.includes(words) && ![...e.children].some(c => c.textContent.includes(words)));
      const last = all.at(-1).getBoundingClientRect(); return [last.left, last.top]; })""")
    assert [x for x, _ in left] == sorted(x for x, _ in left) and max(y for _, y in left) - min(y for _, y in left) < 8, left
    cost = page.run("""(e => [e.textContent.replace(/\\s+/g, " ").trim(), e.title])([...document.querySelectorAll("[title]")].find(e => e.textContent.includes("under $0.01")))""")
    assert cost == ["Claude, estimated under $0.01", "What Claude has cost since Jarvis started. ElevenLabs isn't included."]
    page.close()


def test_h21_a_name_is_only_text(page: Page) -> None:                                                                    # noqa: F811
    prepare_voice(page, "eight voices")
    send(page, used(f"Voice: {SCRIPT}"))
    assert page.run('[...document.querySelectorAll("#voice-list bdi")].map(e => e.textContent)') == VOICE_NAMES
    assert page.run('document.getElementById("voice-name").textContent') == f"Voice: {SCRIPT}"
    assert page.run('document.querySelectorAll("#voice-panel img, #voice-name *").length') == 0
    # What makes text run backwards ends with the name.
    row = page.run("""(() => { const bdi = [...document.querySelectorAll("#voice-list bdi")].at(-1), range = document.createRange(); let next = bdi;
      while (!(next = next.nextSibling || next.parentElement.nextSibling).textContent.includes("male")) ;
      range.selectNodeContents(next); return [getComputedStyle(bdi).unicodeBidi, range.getBoundingClientRect().left >= bdi.getBoundingClientRect().right - 1]; })()""")
    assert row == ["isolate", True]


# ---------------------------------------------------------------------------------------------------------------------
# 7.2 and 7.3: the words, the buttons and the messages
# ---------------------------------------------------------------------------------------------------------------------

def test_the_words_of_the_voice_panel(page: Page) -> None:                                                               # noqa: F811
    ids = "voice-name voice-panel voice-title voice-open voice-key voice-save voice-status voice-list voice-library voice-change voice-built-in voice-done voice-later".split()
    assert page.run("ids => ids.filter(id => document.querySelectorAll('#' + id).length !== 1)", ids) == [] and not shown(page, "#voice-panel")
    assert text_of(page, "#voice-name") == "Voice: built-in" and page.run('document.getElementById("voice-name").disabled') is True
    send(page, NO_KEY)
    assert words(page) == f"Jarvis's voice {INTRODUCTION} {ALWAYS} Skip for now {LATER}"
    assert page.run('(e => [e.type, e.autocomplete, e.placeholder, getComputedStyle(e).colorScheme.includes("dark")])(document.getElementById("voice-key"))') == \
        ["password", "off", "Press Ctrl+V to paste it", True]
    assert page.run('document.getElementById("voice-panel").getAttribute("role")') == "dialog"
    send(page, panel())
    assert words(page) == ("Jarvis's voice Arthur male, en-british Listen Colin male, British Listen Mum Listen Open the voice library Use another key "
                           f"{ALWAYS} Use the built-in voice Done")
    found = controls(page)
    assert [(kind, chosen) for kind, _, chosen in found if kind == "radio"] == [("radio", True), ("radio", False), ("radio", False)]
    assert [name.split()[0] for kind, name, _ in found if kind == "radio"] == ["Arthur", "Colin", "Mum"] and all(re.search("[A-Za-z]{2}", name) for _, name, _ in found)
    send(page, panel(chosen="b2"))
    assert [chosen for kind, _, chosen in controls(page) if kind == "radio"] == [False, True, False]
    send(page, panel(chosen=""))
    assert not any(chosen for _, _, chosen in controls(page))
    page.click("#voice-change")
    settle(page)
    assert words(page) == f"Jarvis's voice {INTRODUCTION} {ALWAYS} Use the built-in voice Done"
    send(page, panel(kind="error", message="Say <b>something</b>."))
    assert shown(page, "#voice-key") and text_of(page, "#voice-status") == "Say <b>something</b>."


def test_the_buttons_of_the_voice_panel(page: Page) -> None:                                                             # noqa: F811
    send(page, used(), state("idle"))
    page.click("#voice-name")
    page.wait("window.taken.some(t => t.name === 'open_voice_panel')")
    send(page, NO_KEY)
    page.click("#voice-open")
    page.click("#voice-key")
    page.type("sk_" + "5" * 30)
    page.click("#voice-save")
    page.wait("window.taken.some(t => t.name === 'save_voice_key')")
    send(page, NO_KEY | {"kind": "busy", "message": "Checking the key..."})
    assert page.run('[document.getElementById("voice-key").value, document.getElementById("voice-save").disabled]') == ["", True]
    assert "5" * 30 not in page.run("document.documentElement.outerHTML + [...document.querySelectorAll('input, textarea')].map(e => e.value)")
    send(page, panel())
    page.click("#voice-library")
    press(page, "Listen", "#voice-list > :nth-child(2)")
    page.click('#voice-list > :nth-child(2) input[type="radio"]')
    page.wait("window.taken.some(t => t.name === 'choose_voice')")
    send(page, panel(kind="busy", message="One moment..."))
    assert page.run('[...document.querySelectorAll("#voice-list button")].map(e => e.disabled)') == [True] * 3
    send(page, panel(chosen="b2", kind="ok", message="Jarvis now speaks as Colin."))
    assert page.run('[...document.querySelectorAll("#voice-list button")].map(e => e.disabled)') == [False] * 3
    page.click("#voice-built-in")
    page.click("#voice-done")
    page.wait("window.taken.some(t => t.name === 'close_voice_panel')")
    page.key("Escape")
    page.wait("window.taken.filter(t => t.name === 'close_voice_panel').length === 2")
    send(page, panel(open=False))
    assert not shown(page, "#voice-panel")
    page.key("Escape")
    page.wait("window.taken.some(t => t.name === 'stop')")
    assert [(t["name"], t["given"]) for t in page.run("window.taken") if t["name"] != "ready"] == [
        ("open_voice_panel", []), ("open_voice_page", ["key"]), ("save_voice_key", ["sk_" + "5" * 30]), ("open_voice_page", ["library"]), ("hear_voice", ["b2"]), ("choose_voice", ["b2"]),
        ("use_built_in_voice", []), ("close_voice_panel", []), ("close_voice_panel", []), ("stop", [])]


def test_when_the_name_can_be_pressed(page: Page) -> None:                                                               # noqa: F811
    """The panel would cover a card or a running countdown. One that is only planned doesn't count."""
    off = lambda: page.run('document.getElementById("voice-name").disabled')
    planned = {"type": "countdown", "text": "Going to sleep", "seconds": 30, "at": "21:10"}
    for event, expected in ((used(), False), (card(), True), (used("Voice: Dev"), True), ({"type": "card_close", "id": "c1"}, False), (planned, False), (planned | {"at": ""}, True),
                            (used(), True), ({"type": "countdown_close"}, False), (used("Voice: built-in", can_open=False), True), (planned, True), ({"type": "countdown_close"}, True),
                            (used("Voice: built-in"), False)):
        send(page, event)
        assert off() is expected, event


def test_notices_lead_to_the_panel(page: Page) -> None:                                                                  # noqa: F811
    notice = {"type": "notice", "id": "elevenlabs-news", "text": "ElevenLabs no longer lets Jarvis use the voice Arthur, so Jarvis has picked Colin.", "action": "voice_panel",
              "action_label": "Choose a voice", "link": ""}
    send(page, notice)
    press(page, "Choose a voice", "#notices")
    page.wait("window.taken.some(t => t.name === 'open_voice_panel')")
    send(page, notice | {"id": "elevenlabs", "action": "link", "action_label": "Open ElevenLabs", "link": "https://elevenlabs.io/app"})
    press(page, "Open ElevenLabs", "#notices")
    page.wait("window.taken.some(t => t.name === 'open_link')")
    assert taken(page, "open_link") == [["https://elevenlabs.io/app"]]


# ---------------------------------------------------------------------------------------------------------------------
# F7: without a mouse
# ---------------------------------------------------------------------------------------------------------------------

def round_trip(page: Page) -> list[str]:                                                                                 # noqa: F811
    """Where Tab leads while the panel is open, until it begins again. What the panel covers may not come."""
    way: list[str] = []
    for _ in range(30):
        page.key("Tab")
        if page.run("document.activeElement === document.body"):
            continue
        assert page.run('document.getElementById("voice-panel").contains(document.activeElement)'), f"behind the panel, after {way}"
        name = page.run('(e => e.type === "radio" ? "radio" : e.id || e.textContent.trim())(document.activeElement)')
        if way and name == way[0] and len(way) > 2:
            return way
        way.append(name)
        if name != "radio":
            focus(page)
    raise AssertionError(f"no end: {way}")


@pytest.mark.parametrize("size", ["normal", "small"])
def test_f07_the_voice_panel(edge: HeadlessEdge, tmp_path: Path, size: str) -> None:
    page = new_page(edge, size)
    show(page, tmp_path)
    prepare_voice(page, "status line")
    page.run('document.getElementById("stop").disabled = false; document.getElementById("stop").focus()')
    page.key("Tab")
    assert focus(page) == "voice-name", "it comes after Stop"
    send(page, NO_KEY)
    way = round_trip(page)
    start = way.index("voice-open")
    assert way[start:] + way[:start] == ["voice-open", "voice-key", "voice-save", "voice-done"]
    send(page, panel(chosen="b2"))
    way = round_trip(page)
    start = way.index("radio")
    assert way[start:] + way[:start] == ["radio", "Listen", "Listen", "Listen", "voice-library", "voice-change", "voice-built-in", "voice-done"] or way.count("Listen") == 3
    page.run("""document.querySelector('#voice-list input[value="b2"]')?.focus()""")
    page.key("ArrowDown")
    page.wait("window.taken.some(t => t.name === 'choose_voice')")
    assert taken(page, "choose_voice") == [["c3"]]
    send(page, panel(open=False))
    assert focus(page) == "input"
    page.close()


# ---------------------------------------------------------------------------------------------------------------------
# F6: the seven new methods, and what they lead to
# ---------------------------------------------------------------------------------------------------------------------

def test_f06_good_calls_for_the_voice(api: tuple[Any, Recorder, Recorder]) -> None:                                      # noqa: F811
    methods, app, sender = api
    for name, given in (("open_voice_panel", ()), ("close_voice_panel", ()), ("use_built_in_voice", ()), ("open_voice_page", ("key",)), ("open_voice_page", ("library",)),
                        ("save_voice_key", ("x" * 500,)), ("choose_voice", ("y" * 64,)), ("hear_voice", ("z",))):
        assert getattr(methods, name)(*given) is None
    assert sender.calls == [] and app.calls == [("open_voice_panel",), ("close_voice_panel",), ("use_built_in_voice",), ("open_voice_page", "key"), ("open_voice_page", "library"),
                                                ("save_voice_key", "x" * 500), ("choose_voice", "y" * 64), ("hear_voice", "z")]


@pytest.mark.parametrize("name, given", [
    ("open_voice_page", ("",)), ("open_voice_page", ("https://evil.example/",)), ("open_voice_page", (None,)), ("open_voice_page", (["key"],)), ("open_voice_page", ("KEY",)),
    ("save_voice_key", ("x" * 501,)), ("save_voice_key", (None,)), ("save_voice_key", ({},)), ("save_voice_key", (5,)), ("choose_voice", ("y" * 65,)), ("choose_voice", (None,)),
    ("choose_voice", (["a1"],)), ("hear_voice", ("y" * 65,)), ("hear_voice", (True,)), ("hear_voice", ({"id": "a1"},)), ("_post", ("open_voice_panel", ("a1",))), ("_post", ("choose_voice", ())),
    ("_post", ("close_voice_panel", (1,))),
])
def test_f06_bad_calls_for_the_voice(api: tuple[Any, Recorder, Recorder], name: str, given: tuple[Any, ...]) -> None:   # noqa: F811
    methods, app, sender = api
    assert getattr(methods, name)(*given) is None and app.calls == [] and sender.calls == []


# ---------------------------------------------------------------------------------------------------------------------
# H19, with a running App
# ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def live(edge: HeadlessEdge, talker: Callable[..., Talker], tmp_path: Path) -> Iterator[Callable[..., LivePage]]:
    made: list[LivePage] = []

    def make(**options: Any) -> LivePage:
        made.append(LivePage(new_page(edge), talker(start=False, **options), tmp_path))
        return made[-1]

    yield make
    errors = []
    for each in made:
        errors += each.page.errors()
        each.close()
        each.page.close()
    assert errors == []


def test_h19_the_first_run_in_the_window(live: Callable[..., LivePage], eleven: FakeElevenLabs) -> None:
    p = live(key=None, voice_key=None, settings={})
    page, j = p.page, p.jarvis
    page.wait('document.getElementById("key-panel").checkVisibility()')
    assert page.run('document.getElementById("voice-name").disabled') is True or not page.run(OPEN)
    page.click("#key-input")
    page.type(j.fake.key)
    page.click("#key-save")
    page.wait(f'!document.getElementById("key-panel").checkVisibility() && {OPEN}', seconds=40)
    assert words(page) == f"Jarvis's voice {INTRODUCTION} {ALWAYS} Skip for now {LATER}" and eleven.requests == []
    page.click("#voice-open")
    wait_until(lambda: j.paths.dry_run_log.exists() and "https://elevenlabs.io/app/developers/api-keys" in contents(j.paths.dry_run_log), 5)
    page.click("#voice-done")
    page.wait(f"!{OPEN}")
    page.wait('document.body.dataset.state === "idle"', seconds=60)
    time.sleep(1)
    assert not page.run(OPEN) and eleven.requests == []
    page.click("#voice-name")
    page.wait(OPEN)
    page.key("Escape")
    page.wait(f"!{OPEN}")
    # A card closes it and can be answered.
    page.click("#voice-name")
    page.wait(OPEN)
    j.app.send_text("call read_clipboard {}", False)
    page.wait(f'document.getElementById("card").checkVisibility() && !{OPEN}')
    assert page.run('document.getElementById("voice-name").disabled') is True
    page.run("new Promise(done => setTimeout(done, 800))")
    page.click("#card-yes")
    j.events.until("card_close", 0, 5, answer="yes")
    page.wait('!document.getElementById("voice-name").disabled')


def test_h18_a_key_and_a_choice_in_the_window(live: Callable[..., LivePage], eleven: FakeElevenLabs) -> None:
    p = live(voice_key=None, settings={})
    page, j = p.page, p.jarvis
    page.wait('document.body.dataset.state === "idle"', seconds=60)
    page.click("#voice-name")
    page.wait(OPEN)
    page.click("#voice-key")
    page.type(eleven.key)
    page.click("#voice-save")
    page.wait('document.getElementById("voice-status").textContent === "The key works. Jarvis now speaks as Arthur."', seconds=20)
    page.wait('document.querySelectorAll("#voice-list bdi").length === 7')
    assert text_of(page, "#voice-name") == "Voice: Arthur" and [chosen for kind, _, chosen in controls(page) if kind == "radio"] == [True] + [False] * 6
    j.wait_until_silent()
    press(page, "Listen", "#voice-list > :nth-child(6)")
    wait_until(lambda: j.heard()[-1:] == ["E1"], 15, "the sample of Grace")
    page.click('#voice-list > :nth-child(6) input[type="radio"]')
    page.wait('document.getElementById("voice-status").textContent === "Jarvis now speaks as Grace."')
    page.click("#voice-library")
    wait_until(lambda: "https://elevenlabs.io/app/voice-library" in contents(j.paths.dry_run_log), 5)
    page.click("#voice-built-in")
    page.wait('document.getElementById("voice-name").textContent === "Voice: built-in"')
    assert not any(chosen for _, _, chosen in controls(page))
    page.key("Escape")
    page.wait(f"!{OPEN}")
    assert eleven.key not in page.run("document.documentElement.outerHTML") and eleven.key not in str(p.scripts)
