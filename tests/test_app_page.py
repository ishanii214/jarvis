"""The web app as a person uses it: the key, typing, talking, buttons for other apps, timers, memory, offline, updates."""
from __future__ import annotations

import base64
import io
import re
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import app_files
from app_page import ANDROID, IPHONE, MAC, idle, open_app, press_button, reload, say, talk, touch, words_of
from app_server import CLAUDE_KEY, FOLDER, AppServer
from devtools import HeadlessEdge, Tab

pytestmark = pytest.mark.window


@pytest.fixture(scope="module")
def edge(tmp_path_factory: pytest.TempPathFactory) -> Iterator[HeadlessEdge]:
    browser = HeadlessEdge(tmp_path_factory.mktemp("edge"))
    yield browser
    browser.close()


@pytest.fixture
def server() -> Iterator[AppServer]:
    with AppServer() as running:
        yield running
        assert not running.claude.violations and not running.eleven.violations and not running.violations


def state(page: Tab) -> str:
    return page.run("document.body.dataset.state")


def fine(page: Tab) -> None:
    """Nothing went wrong in the page that nobody meant to go wrong."""
    assert not [e for e in page.errors() if "status of 4" not in e and "status of 5" not in e and "ERR_" not in e]


# The key --------------------------------------------------------------------------------------------------------------

def test_the_first_start_asks_for_the_key(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server, has_key=False)
    assert state(page) == "no_key" and page.run("document.querySelector('#panel').open")
    text = page.run("document.querySelector('#panel').innerText")
    assert "only as safe as the iPhone itself" in text and "goes only to Anthropic" in text
    for given, answer in (("hello", "isn't a whole Claude key"), ("sk-ant-test-" + "x" * 32, "doesn't accept your key")):
        page.run("document.querySelector('#claude-key').focus(), document.querySelector('#claude-key').select()")
        page.type(given)
        page.key("Enter")
        page.wait("words => document.querySelector('#panel .status').textContent.includes(words)", answer)
    page.run("document.querySelector('#claude-key').value = ''")
    page.type(f"  {CLAUDE_KEY}\n")
    press_button(page, "Save key")
    page.wait("!document.querySelector('#panel').open")
    assert state(page) == "idle"
    reload(page)
    assert state(page) == "idle" and not page.run("document.querySelector('#panel').open")
    # It went where it belongs, in the header, and stands nowhere on the page or in an address.
    assert [r["headers"].get("x-api-key") for r in server.claude.requests][-1] == CLAUDE_KEY
    assert not [a for a in server.asked if CLAUDE_KEY in a]
    assert not page.run("key => document.documentElement.outerHTML.includes(key)", CLAUDE_KEY)
    assert CLAUDE_KEY not in str([e for e in page.events if e["method"].startswith(("Runtime.console", "Log."))])
    fine(page)
    page.close()
    assert server.claude.violations == ["R1: invalid api key"], "that was the made-up one"
    server.claude.violations.clear()


def test_safari_first_puts_the_app_on_the_home_screen(edge: HeadlessEdge, server: AppServer) -> None:
    """What is typed in Safari doesn't reach the app on the Home Screen, so the key comes after installing."""
    page = open_app(edge, server, has_key=False, is_installed=False)
    text = page.run("document.querySelector('#panel').innerText")
    assert "Add to Home Screen" in text and "Your key" not in text
    press_button(page, "Use it here in Safari instead", "#panel")
    assert page.run("Boolean(document.querySelector('#claude-key'))")
    page.close()


# Typing ---------------------------------------------------------------------------------------------------------------

def test_a_question_and_its_answer(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    say(page, "say Good evening, sir. It is nine.")
    idle(page)
    assert "Good evening, sir. It is nine." in talk(page)
    context, words = words_of(server)
    assert re.fullmatch(r"<context>\nNow: \w+ \d+ \w+ 20\d\d, \d\d:\d\d \(UTC[+-]\d\d:\d\d\)\nInput: typed\n</context>", context)
    assert words == "say Good evening, sir. It is nine."
    headers = server.claude.requests[-1]["headers"]
    assert headers["anthropic-dangerous-direct-browser-access"] == "true" and headers["anthropic-version"] == "2026-10-21"
    body = server.claude.requests[-1]["body"]
    assert body["model"] == "claude-opus-5-6" and body["stream"] and body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert not page.run("said.length"), "a typed question gets a silent answer"
    say(page, "say And the second one.")
    idle(page)
    first, second = (server.claude.requests[n]["body"] for n in (-2, -1))
    assert second["messages"][:len(first["messages"])] == first["messages"], "nothing before the new message may change"
    assert second["system"] == first["system"] and second["tools"] == first["tools"]
    fine(page)
    page.close()


def test_markdown_becomes_elements_and_never_html(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    say(page, "say **Bold** <img src=x onerror=alert(1)> [a page](https://example.com/) [bad](javascript:alert(1)) *see [b](https://example.org/b)* 2*3")
    idle(page)
    assert page.run("document.querySelector('.reply .text strong').textContent") == "Bold"
    assert not page.run("document.querySelectorAll('.reply .text img').length")
    assert page.run("[...document.querySelectorAll('.reply .text a')].map(a => a.href)") == ["https://example.com/", "https://example.org/b"]
    assert "Bold <img src=x onerror=alert(1)> a page (example.com) [bad](javascript:alert(1)) see b (example.org) 2*3" in talk(page)
    page.close()


def test_a_web_search_shows_its_steps_and_its_sources(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    say(page, "play search")
    idle(page)
    assert "Searching the web" in page.run("document.querySelector('.steps').textContent")
    links = page.run("[...document.querySelectorAll('.sources a')].map(a => [a.href, a.rel, a.target])")
    assert links and all(rel == "noopener noreferrer" and target == "_blank" for _, rel, target in links)
    fine(page)
    page.close()


@pytest.mark.parametrize(("scenario", "words"), [
    ("status_401", "doesn't accept your key"), ("status_402", "has no credit"), ("status_429", "too many requests"), ("status_529", "very busy"),
    ("cut", "broke off"), ("refuse", "safety check stopped"), ("too_long", "length limit"), ("status_spend", "spending limit"),
    ("event_error", "very busy"),
])
def test_every_trouble_is_told_in_plain_words(edge: HeadlessEdge, server: AppServer, scenario: str, words: str) -> None:
    page = open_app(edge, server)
    say(page, f"play {scenario}")
    page.wait("document.querySelector('.problem') !== null", seconds=40)
    idle(page)
    text = page.run("document.querySelector('.problem').innerText")
    assert words in text and "Ask again" in text and "sk-ant" not in text
    # The next question works, so the history is whole again.
    say(page, "say It goes on.")
    page.wait("document.querySelector('#log').innerText.includes('It goes on.\\n') || document.querySelectorAll('.reply .text').length > 1")
    idle(page)
    page.close()


def test_stopping(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    say(page, "play slow")
    page.wait("document.querySelector('.reply .text')?.textContent.length > 5")
    assert not page.run("document.querySelector('#stop').hidden") and page.run("document.querySelector('#send').hidden")
    page.click("#stop")
    idle(page, 5)
    assert "Stopped" in talk(page)
    server.claude.wait(lambda: server.claude.hung_up >= 1)
    say(page, "say Still here.")
    idle(page)
    assert "owner stopped me" in str(server.claude.requests[-1]["body"]["messages"][1])
    fine(page)
    page.close()


# Buttons for other apps -------------------------------------------------------------------------------------------------

def make(page: Tab, tool: str, given: str) -> dict[str, str] | None:
    """Lets Claude call a tool. Returns the card that is on the screen then."""
    say(page, f"call {tool} {given}")
    idle(page)
    card: dict[str, str] | None = page.run("""(() => {
        const card = document.querySelector("#ready .card:last-child"), button = card?.querySelector(".large");
        return card && {text: card.innerText, href: button.href ?? "", label: button.textContent}; })()""")
    return card


def store(page: Tab, work: str) -> Any:
    """Does something with what the app keeps on the device."""
    return page.run(f"(async () => {{ const kept = await import('{FOLDER}js/store.js'); {work} }})()")


@pytest.mark.parametrize(("agent", "tool", "given", "href", "words"), [
    (IPHONE, "message", '{"app": "whatsapp", "number": "+91 98765 43210", "name": "Mum", "text": "On my way & hungry?"}',
     "https://wa.me/919876543210?text=On%20my%20way%20%26%20hungry%3F", "You press send there."),
    (IPHONE, "message", '{"app": "sms", "number": "+919876543210", "text": "On my way"}', "sms:+919876543210&body=On%20my%20way", "You press send there."),
    (ANDROID, "message", '{"app": "sms", "number": "+919876543210", "text": "On my way"}', "sms:+919876543210?body=On%20my%20way", "You press send there."),
    (ANDROID, "message", '{"app": "whatsapp", "text": "Hi"}', "https://wa.me/?text=Hi", "you choose the person there"),
    (IPHONE, "call", '{"number": "112"}', "tel:112", "asks once more"),
    (ANDROID, "call", '{"number": "+919876543210", "name": "Mum"}', "tel:+919876543210", "green button"),
    (IPHONE, "email", '{"to": "a@example.com", "subject": "Hello", "text": "One\\nTwo"}', "mailto:a@example.com?subject=Hello&body=One%0D%0ATwo", "You press send there."),
    (IPHONE, "open_map", '{"place": "Pune station", "directions": true, "by": "transit"}',
     "https://maps.apple.com/directions?destination=Pune%20station&mode=transit", "Apple Maps with the route"),
    (ANDROID, "open_map", '{"place": "Pune station", "directions": false}', "https://www.google.com/maps/search/?api=1&query=Pune%20station", "Google Maps"),
    (IPHONE, "search_in", '{"where": "youtube", "words": "lofi & rain"}', "https://www.youtube.com/results?search_query=lofi%20%26%20rain", "YouTube"),
    (ANDROID, "open_address", '{"address": "example.com/shop", "name": "The shop"}', "https://example.com/shop", "Opens this page"),
])
def test_one_large_button_that_says_what_it_does(edge: HeadlessEdge, server: AppServer, agent: str, tool: str, given: str, href: str, words: str) -> None:
    page = open_app(edge, server, agent=agent)
    card = make(page, tool, given)
    assert card and card["href"] == href and words in card["text"]
    result = server.claude.requests[-1]["body"]["messages"][-1]["content"][0]
    assert card["label"] in str(result["content"]) and not result.get("is_error")
    assert "Nothing has been opened, sent or saved yet." in str(result["content"])
    fine(page)
    page.close()


def test_claude_learns_which_buttons_were_touched(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    make(page, "message", '{"app": "whatsapp", "number": "+919876543210", "name": "Mum", "text": "Hi"}')
    page.click("#ready .card .large")
    assert page.run("left") == ["https://wa.me/919876543210?text=Hi"]
    assert "Opened at" in page.run("document.querySelector('#ready .card').innerText")
    make(page, "call", '{"number": "112"}')
    assert re.search(r'"Open WhatsApp" \(WhatsApp message to Mum\): touched at \d\d:\d\d', words_of(server)[0])
    # The first card has gone to its place in the conversation, and the next one stands near the thumb.
    assert page.run("[document.querySelectorAll('#ready .card').length, document.querySelectorAll('#log .card').length]") == [1, 1]
    say(page, "say Thanks.")
    idle(page)
    assert '"Call 112" (Call 112): not touched' in words_of(server)[0] and "WhatsApp" not in words_of(server)[0]
    page.close()


@pytest.mark.parametrize(("tool", "given", "why"), [
    ("message", '{"app": "whatsapp", "number": "9876543210", "text": "Hi"}', "country code"), ("call", '{"number": "*#06#"}', "isn't a phone number"),
    ("open_address", '{"address": "javascript:alert(1)", "name": "x"}', "web address"), ("open_address", '{"address": "https://a:b@example.com/", "name": "x"}', "normal web address"),
    ("set_timer", '{"seconds": 0}', "1 second"), ("set_reminder", '{"at": "2020-01-01T10:00", "text": "x"}', "over already"),
    ("set_reminder", '{"at": "2027-02-30T10:00", "text": "x"}', "local time"), ("add_to_calendar", '{"title": "x", "start": "tomorrow"}', "local time"),
    ("remember", '{"fact": "The PIN of my card is 4929 1234 5678 9012 and CVV 123"}', "password"), ("cancel_reminder", '{"id": "r9"}', "no reminder"),
])
def test_what_is_refused(edge: HeadlessEdge, server: AppServer, tool: str, given: str, why: str) -> None:
    page = open_app(edge, server)
    assert make(page, tool, given) is None
    result = server.claude.requests[-1]["body"]["messages"][-1]["content"][0]
    assert result["is_error"] and why in result["content"][0]["text"]
    fine(page)
    page.close()


def test_the_calendar(edge: HeadlessEdge, server: AppServer) -> None:
    given = '{"title": "Doctor", "start": "2027-01-15T09:00", "place": "Pune", "alarm": 30}'
    page = open_app(edge, server, agent=ANDROID)
    card = make(page, "add_to_calendar", given)
    assert card and card["href"].startswith("https://calendar.google.com/calendar/render?action=TEMPLATE&text=Doctor&dates=20270115T")
    assert "Friday 15 January at 09:00" in card["text"] and "30 minutes before" in card["text"]
    page.close()
    page = open_app(edge, server)
    page.run("navigator.canShare = () => true; window.shared = []; navigator.share = async what => { shared.push(await what.files[0].text()); }")
    card = make(page, "add_to_calendar", given)
    assert card and card["label"] == "Add to calendar"
    page.click("#ready .card .large")
    page.wait("shared.length === 1")
    assert "SUMMARY:Doctor" in page.run("shared[0]") and "TRIGGER:-PT30M" in page.run("shared[0]")
    page.close()


# Timers, memory, conversations ------------------------------------------------------------------------------------------

def test_a_timer_counts_and_rings(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    say(page, 'call set_timer {"seconds": 3, "label": "tea"}')
    page.wait("document.querySelector('#timers li')?.innerText.includes('tea')")
    assert re.search(r"0:0[1-3]", page.run("document.querySelector('#timers').innerText"))
    page.wait("document.querySelector('#alarm').open", seconds=8)
    assert "tea" in page.run("document.querySelector('#alarm').innerText") and not page.run("document.querySelectorAll('#timers li').length")
    page.wait("said.length === 1", seconds=8)
    assert page.run("said[0].text") == "Your timer for tea is up."
    press_button(page, "In 5 more minutes", "#alarm")
    assert not page.run("document.querySelector('#alarm').open")
    assert re.search(r"[45]:\d\d", page.run("document.querySelector('#timers').innerText"))
    reload(page)
    assert "tea" in page.run("document.querySelector('#timers').innerText"), "a timer goes on when the app is opened again"
    press_button(page, "Take away: tea", "#timers")
    assert page.run("document.querySelector('#timers').hidden")
    fine(page)
    page.close()


def test_what_was_missed_is_told_at_the_next_start(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    store(page, "await kept.write('reminders', {items: [{id: 'r1', kind: 'reminder', text: 'Call Mum', at: Date.now() - 600000, made: 0}], next: 2});")
    reload(page)
    page.wait("document.querySelector('#notices').innerText.includes('Call Mum')")
    assert not page.run("document.querySelector('#alarm').open")
    page.close()


def test_it_is_ready_only_when_everything_is_there(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    say(page, "say The first answer.")
    idle(page)
    store(page, "await kept.write('reminders', {items: [{id: 'r1', kind: 'timer', text: 'tea', at: Date.now() + 600000, made: 0}], next: 2});")
    page.call("Page.addScriptToEvaluateOnNewDocument", source="""new MutationObserver(() => {
        if (document.body && document.body.dataset.state !== 'starting') window.first ??= ['#timers', '#talk'].map(one => document.querySelector(one).innerText).join(' ');
    }).observe(document, {subtree: true, attributes: true, attributeFilter: ['data-state']});""")
    reload(page)
    first = page.run("window.first")
    assert "tea" in first and "The first answer." in first, "what was there before is there as soon as the page says that it is ready"
    page.close()


def test_facts_are_remembered_and_forgotten(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    say(page, 'call remember {"fact": "Mum\'s number is +919876543210."}')
    idle(page)
    page.click("#new")
    say(page, "say Hello.")
    idle(page)
    assert "[m1] Mum's number is +919876543210." in server.claude.requests[-1]["body"]["system"][0]["text"]
    page.click("#settings")
    press_button(page, "What Jarvis remembers1 fact", "#panel")
    press_button(page, "Forget: Mum's number is +919876543210.", "#panel")
    assert "Nothing yet" in page.run("document.querySelector('#panel').innerText")
    page.close()


def test_conversations_stay_and_go(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    say(page, "say The first answer.")
    idle(page)
    reload(page)
    assert "The first answer." in talk(page), "the conversation goes on after the app was closed"
    say(page, "say The second answer.")
    idle(page)
    assert len(server.claude.requests[-1]["body"]["messages"]) == 3
    page.click("#new")
    assert page.run("document.body.classList.contains('empty')")
    say(page, "say A new one.")
    idle(page)
    assert len(server.claude.requests[-1]["body"]["messages"]) == 1
    page.click("#settings")
    press_button(page, "Earlier conversationsRead, carry on, delete", "#panel")
    page.wait("document.querySelectorAll('#panel .facts li').length === 2")
    page.click("#panel .facts li:nth-child(2) .words")
    page.wait("!document.querySelector('#panel').open")
    assert "The second answer." in talk(page) and "A new one." not in talk(page)
    page.click("#settings")
    press_button(page, "Forget everythingKeys, settings, facts and conversations", "#panel")
    page.run("window.isOld = true")
    press_button(page, "Forget everything now", "#panel")
    page.wait("!window.isOld && document.body?.dataset.state === 'no_key'")
    left, chosen, *more = store(page, "return [await kept.allTalks(), ...await Promise.all(['settings', 'memory', 'reminders'].map(name => kept.read(name, null)))];")
    assert left == [] and more == [None, None]
    # The new start has already kept which colour it shows, and nothing else.
    assert not chosen or not any(chosen[name] for name in ("claudeKey", "elevenKey", "elevenVoice", "deviceVoices"))
    fine(page)
    page.close()


def test_a_photo_goes_along(edge: HeadlessEdge, server: AppServer, tmp_path: Path) -> None:
    from PIL import Image

    file = tmp_path / "photo.jpg"
    exif = Image.Exif()
    exif[0x010E] = "where it was taken"
    Image.new("RGB", (4000, 3000), "#884422").save(file, exif=exif)
    page = open_app(edge, server)
    node = page.call("DOM.querySelector", nodeId=page.call("DOM.getDocument")["root"]["nodeId"], selector="#from-pictures")["nodeId"]
    page.call("DOM.setFileInputFiles", files=[str(file)], nodeId=node)
    page.wait("document.querySelectorAll('#photos li').length === 1")
    say(page, "say A brown wall.")
    idle(page)
    [image] = [b for b in server.claude.requests[-1]["body"]["messages"][-1]["content"] if b["type"] == "image"]
    data = base64.b64decode(image["source"]["data"])
    with Image.open(io.BytesIO(data)) as sent:
        assert max(sent.size) == 1568 and image["source"]["media_type"] == "image/jpeg" and not sent.getexif()
    assert b"where it was taken" not in data
    assert page.run("document.querySelectorAll('.you img').length === 1 && document.querySelector('#photos').hidden")
    fine(page)
    page.close()


# Talking with what the browser has itself ---------------------------------------------------------------------------------

def test_touch_and_speak(edge: HeadlessEdge, server: AppServer) -> None:
    """On an iPhone without ElevenLabs: a short touch, its own end, and an answer that is read aloud."""
    page = open_app(edge, server, hears=("say Nine o'clock, sir. Shall I set an alarm?\n\nNot this.", ""))
    touch(page, "#ring")
    page.wait("['listening', 'opening'].includes(document.body.dataset.state)", seconds=5)
    page.wait("said.length === 2")
    idle(page)
    assert "Input: spoken, heard as English" in words_of(server)[0]
    assert [s["text"] for s in page.run("said")] == ["Nine o'clock, sir.", "Shall I set an alarm?"]
    assert page.run("said[0].voice") == "Daniel", "a British voice, if there is one"
    assert page.run("recognitions[0].lang") == "en-GB" and page.run("recognitions.length") == 1, "an iPhone doesn't listen again by itself"
    fine(page)
    page.close()


def test_hold_and_speak_on_android(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server, agent=ANDROID, hears=("say Done, sir. Anything else?", ""), stays_open=True)
    touch(page, "#ring", 0.8)
    page.wait("said.length === 2")
    # Jarvis has asked something, so it listens again.
    page.wait("recognitions.length === 2")
    idle(page)
    assert "Input: spoken" in words_of(server)[0]
    page.close()


def test_hindi(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server, agent=ANDROID, language="hi-IN", hears=("say नमस्ते। 9 बजे हैं।", ""))
    assert "हिन्दी" in page.run("document.querySelector('#language').textContent")
    touch(page, "#ring")
    page.wait("said.length === 2")
    assert page.run("recognitions[0].lang") == "hi-IN" and page.run("said[1]") == {"text": "नौ बजे हैं।", "lang": "hi-IN", "voice": "Lekha"}
    assert "heard as Hindi" in words_of(server)[0]
    idle(page)
    page.click("#language")
    assert "English" in page.run("document.querySelector('#language').textContent")
    page.close()


@pytest.mark.parametrize(("hears", "words"), [(("not-allowed",), "may not use the microphone"), (("deaf",), "known fault of iOS 27"),
                                                (("service-not-allowed",), "switch on Dictation"), (("network",), "there is no connection")])
def test_when_it_cannot_hear(edge: HeadlessEdge, server: AppServer, hears: tuple[str, ...], words: str) -> None:
    page = open_app(edge, server, hears=hears)
    touch(page, "#ring")
    page.wait("words => document.querySelector('#notices').innerText.includes(words)", words, seconds=30)
    assert state(page) == "idle"
    page.close()


def test_a_touch_right_after_the_start_counts(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server, hears=("not-allowed",))
    page.run("void (performance.now = () => 300)")
    touch(page, "#ring")
    page.wait("document.querySelector('#notices').innerText.includes('may not use the microphone')", seconds=10)
    page.close()


def test_a_browser_that_cannot_listen_says_so(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server, hears=(), agent=ANDROID)
    assert "can't listen by itself" in page.run("document.querySelector('#hint').textContent")
    touch(page, "#ring")
    page.wait("document.querySelector('#notices').innerText.includes('ElevenLabs key')")
    page.close()


def test_a_touch_stops_the_voice_at_once(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server, speaks=3000, settings={"readAloud": "always"})
    say(page, "say One. Two. Three. Four.")
    page.wait("document.body.dataset.state === 'speaking'")
    touch(page, "#ring")
    page.wait("document.body.dataset.state === 'idle'", seconds=2)
    assert page.run("said.length") == 1 and not page.run("recognitions.length")
    page.close()


# Without a connection, and a new version ----------------------------------------------------------------------------------

def test_it_opens_without_a_connection(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    say(page, "say Kept on the device.")
    idle(page)
    page.wait("navigator.serviceWorker.controller !== null", seconds=20)
    server.is_off = True
    page.call("Network.emulateNetworkConditions", offline=True, latency=0, downloadThroughput=-1, uploadThroughput=-1)
    reload(page)
    page.wait("document.body.dataset.state === 'offline'")
    assert "Kept on the device." in talk(page) and page.run("document.querySelector('#state').textContent") == "No connection"
    assert page.run("getComputedStyle(document.querySelector('#top')).display") == "flex", "the style sheet is there, too"
    say(page, "Hello?")
    page.wait("document.querySelector('.problem')?.innerText.includes(\"can't reach Claude\")", seconds=20)
    server.is_off = False
    page.call("Network.emulateNetworkConditions", offline=False, latency=0, downloadThroughput=-1, uploadThroughput=-1)
    page.close()


def test_a_new_version_arrives(edge: HeadlessEdge, server: AppServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "app"
    shutil.copytree(app_files.APP, root)
    server.root = root
    page = open_app(edge, server)
    page.wait("navigator.serviceWorker.controller !== null", seconds=20)
    before = page.run("(async () => (await import('/some/where/jarvis/js/updates.js')).versionOf())()")
    main = root / "index.html"
    main.write_text(main.read_text(encoding="utf-8").replace("<h1>Jarvis</h1>", "<h1>Jarvis 2</h1>"), encoding="utf-8")
    monkeypatch.setattr(app_files, "APP", root)
    worker = root / "sw.js"
    worker.write_text(app_files.stamped(worker.read_text(encoding="utf-8")), encoding="utf-8")
    page.run("window.isOld = true")
    page.run("(async () => { await (await navigator.serviceWorker.getRegistration()).update(); })()")
    # Nothing is going on, so it loads itself again with the new files.
    page.wait("!window.isOld && document.querySelector('h1')?.textContent === 'Jarvis 2'", seconds=30)
    page.wait("document.body.dataset.state === 'idle'")
    after = page.run("(async () => (await import('/some/where/jarvis/js/updates.js')).versionOf())()")
    assert before and after and before != after
    assert page.run("(async () => (await caches.keys()).length)()") == 1
    page.close()


def test_a_browser_that_is_too_old_is_told(edge: HeadlessEdge, server: AppServer) -> None:
    """js/main.js can't even be read there, so it takes nothing back."""
    page = open_app(edge, server)
    # The page lets nobody put a script into it, so without this the test couldn't either.
    page.call("Page.setBypassCSP", enabled=True)
    reload(page)
    look = """() => new Promise((done, fail) => { const again = document.createElement("script"); again.src = "js/old.js"; again.onload = done; again.onerror = fail; document.body.append(again); })
                       .then(() => document.querySelector("#state").textContent)"""
    assert page.run(f"({look})()") == "Ready"
    assert page.run(f"delete Array.prototype.findLastIndex; ({look})()") == "This browser is too old"
    page.close()


def test_no_other_site_can_show_it_inside(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server, agent=MAC, touch=False)
    # The rules of the page itself forbid a frame, so this looks from a page without rules.
    page.call("Page.navigate", url=server.origin + FOLDER + "manifest.webmanifest")
    page.wait("location.pathname.endsWith('.webmanifest') && document.readyState === 'complete'")
    page.run("address => { const frame = document.createElement('iframe'); frame.id = 'inside'; frame.src = address; document.body.append(frame); }",
             server.origin + FOLDER)
    page.wait("document.querySelector('#inside').contentDocument?.body?.textContent === \"Jarvis can't be shown inside another page.\"")
    page.close()


def test_time_passes(edge: HeadlessEdge, server: AppServer) -> None:
    """A conversation that is long over isn't carried on by accident."""
    page = open_app(edge, server)
    say(page, "say Yesterday.")
    idle(page)
    store(page, "const [talk] = await kept.allTalks(); talk.changed -= 9 * 3600000; await kept.keepTalk(talk);")
    reload(page)
    assert page.run("document.body.classList.contains('empty')")
    page.close()
