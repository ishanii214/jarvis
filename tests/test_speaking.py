"""ElevenLabs speaks (checks H1, H6 to H11, H17, H20 and H24 of docs/FEATURE-1-ELEVENLABS.md): an App with both fakes. The output tells who has said what."""
from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

from fake_elevenlabs import FakeElevenLabs
from helpers import wait_until
from talking import CHOSEN, IN_ENGLISH, OUT, VOICE, Talker

ONE, TWO, THREE, FOUR = "The first one is short.", "Here comes the second one.", "The third follows that.", "And this is the very last."
REPLY = f"say {ONE} {TWO} {THREE}"
FOR_NOW = "for now. It tries again by itself."
SPEAKS, WITHOUT = f"speaks with its built-in voice{IN_ENGLISH}", f"speaks and listens without it{IN_ENGLISH}"
STATUS = {"built-in": "Voice: built-in", "named": "Voice: Arthur"}


def say(j: Talker, text: str = REPLY) -> int:
    """A reply from its first to its last sound. Gives back where its events begin."""
    mark = j.send(text)
    j.events.until("state", mark, 30, state="speaking")
    j.wait_until_silent()
    return mark


def bodies(eleven: FakeElevenLabs, since: int = 0) -> list[dict[str, Any]]:
    return [request["body"] for request in eleven.of("speak")[since:]]


# ---------------------------------------------------------------------------------------------------------------------
# H6 and H7: all well
# ---------------------------------------------------------------------------------------------------------------------

def test_h06_four_sentences(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    say(j, f"{REPLY} {FOUR}")
    full = {"model_id": "eleven_flash_v2_5", "apply_text_normalization": "on"}
    assert bodies(eleven) == [{"text": ONE, **full}, *({"text": b, "previous_text": a, **full} for a, b in ((ONE, TWO), (TWO, THREE), (THREE, FOUR)))]
    asked = eleven.of("speak")
    assert {r["path"] for r in asked} == {f"/v1/text-to-speech/{VOICE}/stream"} and eleven.most_at_once == 1
    assert all(after["at"] >= before["ended"] for before, after in zip(asked, asked[1:])), "the next sentence was asked for too early"
    assert j.heard() == ["E0", "E1", "E2", "E3"] and j.piper.texts == [] and j.notices == {} and j.name_shown == STATUS["named"]
    assert j.output().tobytes() == b"".join(eleven.sound(n) for n in range(4))          # silence takes its time, but isn't written into the file
    # The next reply begins afresh.
    say(j, "say Something else now.")
    assert bodies(eleven, 4) == [{"text": "Something else now.", **full}]


def test_h06_the_settings_count(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker(settings={"voice_id": "voice000000000000005", "voice_name": "", "voice_model": "eleven_v3"}).ready("Voice: ElevenLabs")
    say(j, f"say {ONE}")
    [asked] = eleven.of("speak")
    assert asked["path"] == "/v1/text-to-speech/voice000000000000005/stream" and asked["body"]["model_id"] == "eleven_v3" and j.heard() == ["E0"]


def test_h07_heard_before_it_is_complete(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    say(j, f"say {ONE}")                        # the connection is there now
    eleven.speed = 2
    before = len(j.output())
    j.send("say " + "This sentence is exactly sixty letters long, and that is it."[:60])
    wait_until(lambda: len(eleven.of("speak")) == 2 and "began" in eleven.of("speak")[1], 10, "the second request")
    asked = eleven.of("speak")[1]
    wait_until(lambda: np.any(j.output()[before:]), 5, "its sound")
    heard = time.monotonic()
    late = heard - (asked["began"] + 0.25 / 2)
    assert late <= 0.5, f"{late:.2f} s after the first quarter of a second was sent"
    j.wait_until_silent()
    assert len(asked["body"]["text"]) == 60 and asked["ended"] - asked["began"] > 1.3 and heard < asked["ended"], "it was only heard when all of it was there"
    assert j.heard(before) == ["E1"]


# ---------------------------------------------------------------------------------------------------------------------
# H8: Stop
# ---------------------------------------------------------------------------------------------------------------------

LONG = "This one goes on for a good while, so that there is time enough to stop it somewhere in the middle of it all."


@pytest.mark.parametrize("play", ["late", "stall", "fine"])
def test_h08_stop(talker: Callable[..., Talker], eleven: FakeElevenLabs, play: str) -> None:
    j = talker().ready()
    say(j, f"say {ONE}")
    eleven.speed = 1.5 if play == "fine" else 10
    eleven.plan("speak", play)
    before = len(j.output())
    j.send(f"say {LONG} {TWO}")
    wait_until(lambda: len(eleven.of("speak")) == 2, 10, "the request")
    if play == "late":
        time.sleep(1)
    else:
        wait_until(lambda: len(j.output()) > before + OUT, 10, "a second of its sound")
    hung_up = eleven.hung_up
    pressed = time.monotonic()
    j.app.stop_everything()
    eleven.wait(lambda: eleven.hung_up > hung_up, 1.0)
    time.sleep(max(0.0, pressed + 0.5 - time.monotonic()))
    size = np.flatnonzero(j.output())[-1]
    time.sleep(1.5)
    assert np.flatnonzero(j.output())[-1] == size, "it still speaks 0.5 s after Stop"
    assert j.piper.texts == [] and j.notices == {} and len(eleven.of("speak")) == 2
    eleven.speed = 10
    after = len(j.output())
    say(j)
    assert j.heard(after) == ["E2", "E3", "E4"] and j.notices == {}


# ---------------------------------------------------------------------------------------------------------------------
# H9 and H10: what can go wrong
# ---------------------------------------------------------------------------------------------------------------------

PASSING = {"offline": "can't be reached", "timeout": "is answering too slowly", "busy": "is getting too many requests from your account", "server": "has a problem on its side"}
OPEN_PANEL, ACCOUNT = "Open the voice panel", "https://elevenlabs.io/app"


def notice_of(reason: str) -> tuple[str, str]:
    """The id and the text of section 6, for speaking."""
    if reason in PASSING:
        both = reason == "offline"
        return ("elevenlabs" if both else "elevenlabs-speak"), f"ElevenLabs {PASSING[reason]}, so Jarvis {WITHOUT if both else SPEAKS} {FOR_NOW}"
    return {
        "bad_key": ("elevenlabs", f"ElevenLabs no longer accepts your key, so Jarvis {WITHOUT}. Create a new key and paste it in the voice panel."),
        "no_permission": ("elevenlabs-speak", f"Your ElevenLabs key isn't allowed to turn text into speech, so Jarvis {SPEAKS}. Allow it on the ElevenLabs key page and start "
                                              "Jarvis again, or paste another key in the voice panel."),
        "no_credit": ("elevenlabs", f"Your ElevenLabs account has no credit left, or its plan doesn't include this, so Jarvis {WITHOUT}. Check your plan on the ElevenLabs "
                                    "site. Jarvis tries again every hour."),
        "bad_answer": ("elevenlabs-speak", f"Jarvis can't use what ElevenLabs sends back, so it {SPEAKS} until the next start."),
    }[reason]


# play: the reason, and how many times the sentence is asked for
FAILURES = {
    "gone": ("offline", 2), "late": ("timeout", 1), "stall": ("timeout", 1), "cut": ("offline", 1), "empty": ("bad_answer", 2), "sse": ("bad_answer", 2),
    "mp3": ("bad_answer", 2), "wav": ("bad_answer", 2), "hiss": ("bad_answer", 2), "page": ("bad_answer", 2), "busy": ("busy", 2), "broken": ("server", 2), "moved": ("server", 2),
    "bad_key": ("bad_key", 1), "no_permission": ("no_permission", 1), "old_permission": ("no_permission", 1), "no_credit": ("no_credit", 1), "old_credit": ("no_credit", 1),
    "too_long": ("", 1),
}


@pytest.mark.parametrize("play", FAILURES)
def test_h09_the_second_sentence_fails(talker: Callable[..., Talker], eleven: FakeElevenLabs, play: str) -> None:
    reason, times = FAILURES[play]
    j = talker().ready()
    eleven.plan("speak", "fine", *[play] * times)
    say(j)
    # Half of the sound is there when it stands still, so the second sentence has begun before anybody can know that its end won't come.
    begun = ["E1..."] if play == "stall" else []
    assert j.heard() == ["E0", *begun, f"P {TWO}", f"P {THREE}"], j.eleven.requests
    assert [body["text"] for body in bodies(eleven)] == [ONE] + [TWO] * times
    if reason:
        number, text = notice_of(reason)
        assert {i: n["text"] for i, n in j.notices.items()} == {number: text} and j.name_shown == STATUS["built-in"]
        button = j.notices[number].get("action", ""), j.notices[number].get("link", ""), j.notices[number].get("link_label", "")
        print("the button:", button)
    else:
        assert j.notices == {} and j.name_shown == STATUS["named"]
    # The rest: nothing is sent, except after too_long, which only counts for the rest of that reply.
    asked, before = len(eleven.requests), len(j.output())
    say(j, f"say {FOUR}")
    if reason:
        assert j.heard(before) == [f"P {FOUR}"] and len(eleven.requests) == asked and len(j.notices) == 1
    else:
        assert j.heard(before) == [f"E{len(eleven.of('speak')) - 1}"]


@pytest.mark.parametrize("play", ["cut", "stall"])
def test_h09_it_breaks_off_while_it_is_heard(talker: Callable[..., Talker], eleven: FakeElevenLabs, play: str) -> None:
    """Its beginning is heard twice: that is better than losing its end."""
    j = talker().ready()
    eleven.plan("speak", play)
    say(j, f"say {LONG} {TWO}")
    assert j.heard() == ["E0...", f"P {LONG}", f"P {TWO}"] and len(eleven.of("speak")) == 1
    assert list(j.notices) == ["elevenlabs" if play == "cut" else "elevenlabs-speak"]


def test_h09_slower_than_it_plays(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    eleven.plan("speak", "fine", "drip")
    say(j, f"say {ONE} {LONG} {THREE}")
    assert j.heard() == ["E0", "E1", f"P {THREE}"]
    number, text = notice_of("timeout")
    assert {i: n["text"] for i, n in j.notices.items()} == {number: text}


REPEATS = {"gone": "full", "busy": "full", "broken": "full", "moved": "full", "empty": "whole", "sse": "whole", "mp3": "whole", "wav": "whole", "hiss": "whole", "page": "whole",
           "field": "modest", "unknown": "modest", "model": "text"}


@pytest.mark.parametrize("play", REPEATS)
def test_h10_once_is_no_trouble(talker: Callable[..., Talker], eleven: FakeElevenLabs, play: str) -> None:
    form = REPEATS[play]
    j = talker().ready()
    eleven.plan("speak", "fine", play)
    say(j)
    asked = eleven.of("speak")
    assert j.heard() == ["E0", "E2", "E3"] and j.piper.texts == [] and j.name_shown == STATUS["named"]
    assert [r["body"]["text"] for r in asked] == [ONE, TWO, TWO, THREE]
    model = {"model_id": "eleven_flash_v2_5"}

    def expected(text: str, before: str) -> dict[str, str]:
        return {"full": {"text": text, "previous_text": before, "apply_text_normalization": "on", **model}, "modest": {"text": text, **model}, "text": {"text": text}}.get(
            form, {"text": text, "previous_text": before, "apply_text_normalization": "on", **model})

    assert [r["body"] for r in asked[2:]] == [expected(TWO, ONE), expected(THREE, TWO)]
    assert [r["path"].endswith("/stream") for r in asked] == [True, True, form != "whole", form != "whole"]
    if form == "text":
        assert {i: n["text"] for i, n in j.notices.items()} == {"elevenlabs-news": "ElevenLabs doesn't offer your account the model eleven_flash_v2_5, so it uses its standard "
                                                                "one. You can change voice_model in data\\settings.json."}
    else:
        assert j.notices == {}
    say(j, f"say {FOUR}")
    assert eleven.of("speak")[-1]["path"].endswith("/stream") is (form != "whole") and j.heard()[-1] == "E4"


# ---------------------------------------------------------------------------------------------------------------------
# H11: an outage
# ---------------------------------------------------------------------------------------------------------------------

def test_h11_an_outage(talker: Callable[..., Talker], eleven: FakeElevenLabs, monkeypatch: pytest.MonkeyPatch) -> None:
    rest = 4.0
    monkeypatch.setattr("jarvis.voice.outage.FIRST_REST", rest)
    j = talker().ready()
    eleven.plan("speak", *["gone"] * 40)
    sentences = [f"Sentence {name} of the outage." for name in ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")]
    for text in sentences:
        say(j, f"say {text}")
    assert j.heard() == [f"P {text}" for text in sentences]
    shown = [e for e in j.events.all if e["type"] == "notice" and e["id"].startswith("elevenlabs")]
    assert len(shown) == 1 and list(j.notices) == ["elevenlabs"] and j.name_shown == STATUS["built-in"]
    # Two requests each time, and between those times nothing: first 4 s, then 8 s.
    tries = [r["at"] for r in eleven.of("speak")]
    assert len(tries) % 2 == 0 and len(tries) >= 4, tries
    pauses = [round(later - earlier, 1) for earlier, later in zip(tries[1::2], tries[2::2])]
    assert pauses[0] >= rest and all(pause >= 2 * rest for pause in pauses[1:2]) and all(later - earlier < 1 for earlier, later in zip(tries[::2], tries[1::2])), pauses

    # It works again. The reply in which the rest ends goes on with Piper, the next one is ElevenLabs.
    eleven._plans["speak"].clear()
    asked = len(eleven.of("speak"))
    before = len(j.output())
    until = time.monotonic() + 60
    while len(eleven.of("speak")) == asked:
        assert time.monotonic() < until
        say(j, f"say {ONE} {TWO} {THREE} {FOUR}")
    heard = j.heard(before)
    assert heard[-4:] == [f"E{asked + n}" for n in range(4)] and all(name.startswith("P ") for name in heard[:-4]) and len(heard) % 4 == 0, heard
    assert j.notices == {} and j.name_shown == STATUS["named"]


# ---------------------------------------------------------------------------------------------------------------------
# H1, H16 and H20: when nothing may be sent
# ---------------------------------------------------------------------------------------------------------------------

def test_h01_a_trial_run_without_its_address(talker: Callable[..., Talker], eleven: FakeElevenLabs, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the address of Claude is set. So nothing goes to ElevenLabs, although there is a key, and the panel stays away."""
    monkeypatch.setenv("ELEVENLABS_API_KEY", eleven.key)
    j = talker(key=None, more={"JARVIS_ELEVENLABS_URL": ""}, settings={})
    j.events.until("key_panel", 0, 30, open=True)
    j.app.save_key(j.fake.key)
    j.events.until("key_panel", 0, 30, open=False)
    j.events.until("mic", 0, 60, state="on")
    say(j, f"say {ONE}")
    assert j.heard() == [f"P {ONE}"] and eleven.requests == []
    used = [e for e in j.events.all if e["type"] == "voice_used"]
    assert all(e["text"] == STATUS["built-in"] and e["can_open"] is False for e in used)
    assert all(not e["open"] for e in j.events.all if e["type"] == "voice_panel")


def test_h16_the_voice_is_switched_off(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    j.app.set_voice(False)
    j.ask(REPLY)
    time.sleep(1)
    assert eleven.requests == [] and len(j.output()) == 0
    j.app.set_voice(True)
    say(j, f"say {ONE}")
    assert j.heard() == ["E0"]


def test_h20_the_built_in_voice(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    j.app.open_voice_panel()
    j.events.wait(lambda: j.panel.get("voices"), 10, "the voices")
    j.app.use_built_in_voice()
    j.events.until("voice_used", 0, 5, text=STATUS["built-in"])
    asked = len(eleven.requests)
    j.app.close_voice_panel()
    say(j)
    assert j.heard() == [f"P {ONE}", f"P {TWO}", f"P {THREE}"] and j.saved(voice_service="built-in")["voice_id"] == VOICE
    j.close()
    again = talker(key=None, voice_key=None, settings=j.saved())
    again.events.until("mic", 0, 60, state="on")
    say(again, f"say {ONE}")
    assert len(eleven.requests) == asked and again.name_shown in ("", STATUS["built-in"])
    again.app.open_voice_panel()
    again.events.wait(lambda: again.panel.get("voices"), 10, "the voices")
    assert [r["use"] for r in eleven.requests[asked:]] == ["voices"]
    again.app.choose_voice("voice000000000000005")
    again.events.until("voice_used", 0, 5, text="Voice: Edgar")
    before = len(again.output())
    say(again, f"say {TWO}")
    assert eleven.of("speak")[-1]["path"].startswith("/v1/text-to-speech/voice000000000000005/") and again.heard(before)[-1].startswith("E")
    assert again.saved(**CHOSEN | {"voice_service": "auto", "voice_id": "voice000000000000005", "voice_name": "Edgar"})
