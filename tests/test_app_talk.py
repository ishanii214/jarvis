"""Talking to the web app with ElevenLabs: the microphone is a recording that the browser plays to itself, and tests\\app_server.py
hears it. Nothing is heard in the room, and nothing leaves this PC."""
from __future__ import annotations

import array
import json
import random
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_page import ANDROID, idle, open_app, press_button, say, talk, touch, words_of
from app_server import ELEVEN_KEY, AppServer
from devtools import HeadlessEdge, Tab

pytestmark = pytest.mark.window

SPOKEN = Path(__file__).parent / "recordings" / "hindi-pratham-3-1.0.wav"
SPEECH_SECONDS = 2.28


def recording(folder: Path, speech: bool) -> Path:
    """Half a second of a quiet room, somebody speaking, and the quiet room again."""
    noise = random.Random(4)
    room = lambda seconds: array.array("h", (round(noise.gauss(0, 12)) for _ in range(round(seconds * 16_000))))      # noqa: E731
    sound = room(0.5)
    if speech:
        with wave.open(str(SPOKEN)) as file:
            sound.frombytes(file.readframes(file.getnframes()))
    sound += room(25)
    path = folder / f"microphone-{speech}.wav"
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, 16_000, 0, "NONE", ""))
        out.writeframes(sound.tobytes())
    return path


def browser(folder: Path, speech: bool) -> HeadlessEdge:
    # Edge takes a % in the name for the mark that the recording isn't to be played again and again.
    return HeadlessEdge(folder / "edge", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                        f"--use-file-for-fake-audio-capture={recording(folder, speech)}%noloop")


@pytest.fixture(scope="module")
def edge(tmp_path_factory: pytest.TempPathFactory) -> Iterator[HeadlessEdge]:
    running = browser(tmp_path_factory.mktemp("talk"), speech=True)
    yield running
    running.close()


@pytest.fixture
def server() -> Iterator[AppServer]:
    with AppServer() as running:
        running.hears = ["say Nine o'clock, sir."]
        yield running
        assert not running.claude.violations and not running.eleven.violations and not running.violations


def notices(page: Tab) -> str:
    return page.run("document.querySelector('#notices').innerText")


def hold_until(page: Tab, words: str) -> None:
    """A finger that stays on the rings until these words have been heard."""
    touch(page, "#ring", 0.3, while_down=lambda: page.wait("words => document.querySelector('#hint').textContent.startsWith(words)", words, seconds=15))


def spoken(server: AppServer) -> list[dict[str, Any]]:
    return [r for r in server.eleven.requests if "/text-to-speech/" in r["path"]]


def test_touch_once_and_speak(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server, has_eleven=True)
    touch(page, "#ring")
    page.wait("document.body.dataset.state === 'listening'")
    assert page.run("document.body.dataset.ear") == "on"
    page.wait("document.querySelector('#hint').textContent.startsWith('say')")
    page.wait("document.querySelectorAll('.reply').length === 1", seconds=15)
    page.wait("document.body.dataset.state === 'speaking'", seconds=15)
    page.wait("document.body.dataset.state === 'idle'", seconds=15)
    assert words_of(server)[1] == "say Nine o'clock, sir." and words_of(server)[0].endswith("Input: spoken\n</context>")
    [heard] = server.sockets
    assert heard["loud"] > 1 and not heard["asked_to_finish"], "the end of the sentence was noticed without help"
    [said] = spoken(server)
    assert "/voice000000000000007/stream" in said["path"] and said["body"]["text"] == "Nine o'clock, sir."
    assert not page.run("said.length + recognitions.length"), "the voice and the ears of the browser aren't needed"
    assert page.run("document.body.dataset.ear") == "off"
    page.close()


def test_hold_and_let_go(edge: HeadlessEdge, server: AppServer) -> None:
    server.live = "no_end"
    server.hears = ["say Done."]
    page = open_app(edge, server, has_eleven=True)
    hold_until(page, "say Done.")
    page.wait("document.querySelectorAll('.reply').length === 1", seconds=15)
    idle(page)
    assert server.sockets[0]["asked_to_finish"] and server.sockets[0]["loud"] < 2.2, "it ends with the finger and not with the sentence"
    assert words_of(server)[1] == "say Done."
    page.close()


@pytest.mark.parametrize("live", ["no_end", "deaf", "broken", "closed"])
def test_it_finds_the_end_itself_when_elevenlabs_does_not(edge: HeadlessEdge, server: AppServer, live: str) -> None:
    """Every way in which the live recognition can fail ends with the words all the same. If there are none, the whole
    recording is sent once more, as one file."""
    server.live = live
    # The stand-in reads the question back. After that the app would listen again, and hear the same recording again.
    page = open_app(edge, server, has_eleven=True, settings={"listensAgain": False})
    touch(page, "#ring")
    page.wait("document.querySelectorAll('.reply').length === 1", seconds=25)
    idle(page)
    whole = [r for r in server.eleven.requests if r["path"].startswith("/v1/speech-to-text")]
    if live == "no_end":
        assert words_of(server)[1] == "say Nine o'clock, sir." and not whole
    else:
        assert words_of(server)[1] == "What time is it?" and len(whole) == 1, "the usual words of the stand-in"
    page.close()


@pytest.mark.parametrize(("live", "words"), [("quota_exceeded", "no credit left"), ("auth_error", "doesn't accept your key")])
def test_an_account_that_does_not_work(edge: HeadlessEdge, server: AppServer, live: str, words: str) -> None:
    server.live = live
    page = open_app(edge, server, has_eleven=True, agent=ANDROID, hears=("say With its own ears.", ""))
    touch(page, "#ring")
    page.wait("words => document.querySelector('#notices').innerText.includes(words)", words, seconds=15)
    assert ELEVEN_KEY not in notices(page)
    # The next time it listens with what the browser has.
    touch(page, "#ring")
    page.wait("document.querySelectorAll('.reply').length === 1", seconds=10)
    assert page.run("recognitions.length") >= 1
    idle(page)
    page.close()


def test_the_voice_of_the_device_steps_in(edge: HeadlessEdge, server: AppServer) -> None:
    server.eleven.plan("speak", "no_credit")
    page = open_app(edge, server, has_eleven=True, settings={"readAloud": "always"})
    say(page, "say One. Two.")
    page.wait("said.length === 2", seconds=15)
    assert "no credit left" in notices(page) and "speaks with the voice of this device" in notices(page)
    assert [s["text"] for s in page.run("said")] == ["One.", "Two."] and len(spoken(server)) == 1
    page.close()


def test_speech_that_comes_in_drips_or_breaks_off(edge: HeadlessEdge, server: AppServer) -> None:
    server.eleven.plan("speak", "drip", "cut", "fine")
    page = open_app(edge, server, has_eleven=True, settings={"readAloud": "always"})
    say(page, "say One. Two. Three.")
    page.wait("document.body.dataset.state === 'speaking'", seconds=15)
    page.wait("document.body.dataset.state === 'idle'", seconds=40)
    assert "One. Two. Three." in talk(page)
    page.close()


def test_a_press_stops_the_voice_and_listens(edge: HeadlessEdge, server: AppServer) -> None:
    server.hears = ["say Nine o'clock, sir."]
    page = open_app(edge, server, has_eleven=True, settings={"readAloud": "always"})
    say(page, "say " + "This is a long sentence that takes a while to be read. " * 4)
    page.wait("document.body.dataset.state === 'speaking'", seconds=15)
    hold_until(page, "say N")
    page.wait("document.querySelectorAll('.reply').length === 2", seconds=15)
    idle(page)
    assert words_of(server)[1] == "say Nine o'clock, sir."
    page.close()


def test_the_key_and_the_choice_of_a_voice(edge: HeadlessEdge, server: AppServer) -> None:
    page = open_app(edge, server)
    page.click("#settings")
    press_button(page, "VoiceThe voice of this iPhone", "#panel")
    page.run("document.querySelector('#eleven-key').focus()")
    page.type("sk_" + "f" * 48)
    page.key("Enter")
    page.wait("document.querySelector('#panel .status').textContent.includes(\"doesn't accept your key\")")
    page.run("document.querySelector('#eleven-key').value = ''")
    page.type(ELEVEN_KEY)
    page.key("Enter")
    page.wait("document.querySelectorAll('#panel .choices input[name=Voice]').length > 2")
    assert page.run("document.querySelector('input[name=Voice]:checked').closest('label').querySelector('b').textContent") == "Arthur"
    page.run("document.querySelectorAll('input[name=Voice]')[1].click()")
    press_button(page, "Listen to it", "#panel")
    server.eleven.wait(lambda: len(spoken(server)) == 1)
    chosen = page.run("document.querySelectorAll('input[name=Voice]')[1].value")
    assert f"/{chosen}/stream" in spoken(server)[0]["path"]
    kept = page.run("(async () => (await import('/some/where/jarvis/js/store.js')).read('settings'))()")
    assert kept["elevenVoice"]["id"] == chosen and ELEVEN_KEY not in json.dumps([a for a in server.asked])
    page.close()
    assert server.eleven.violations == ["GET /v2/voices?page_size=100: the key is missing or wrong"], "that was the made-up one"
    server.eleven.violations.clear()


def test_nothing_said(tmp_path: Path, server: AppServer) -> None:
    running = browser(tmp_path, speech=False)
    try:
        page = open_app(running, server, has_eleven=True)
        touch(page, "#ring")
        page.wait("document.body.dataset.state === 'listening'")
        page.wait("document.body.dataset.state === 'idle'", seconds=14)
        assert "didn't hear anything" in page.run("document.querySelector('#hint').textContent")
        assert not server.claude.requests and not notices(page)
        page.close()
    finally:
        running.close()
