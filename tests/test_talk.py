"""Click to talk: the engine with a microphone and models that follow a script, and the app's part of it."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from helpers import wait_until
from jarvis.safety.levels import Level
from jarvis.voice.devices import DeviceProblem
from test_engine import ANSWER, COMMAND, YES_OR_NO, Bench, Frame, bench, quiet, talk  # noqa: F401


def until(true, what="it", seconds=5.0):
    wait_until(true, seconds, what)


def click(b, kind="wake"):
    b.voice.talk()
    b.let_time_pass(lambda: b.listening == kind)


def switch_off(b):
    b.voice.set_mic(False)
    until(lambda: b.mic == "off" and b.ear.closed == b.ear.opened, "the microphone to close")


def is_closed(b):
    return b.ear.closed == b.ear.opened


def say_until_closed(b, *parts):
    """b.hear() waits until every frame has been read, and a closed microphone reads none."""
    b.ear.push([frame for part in parts for frame in part])
    until(lambda: is_closed(b), "the microphone to close")


def test_a_click_is_enough(bench):
    b = bench()
    click(b)
    b.hear(quiet(3), talk("what time is it", 12), quiet(12))
    assert b.sent == ["what time is it"] and ("chime",) in b.mouth.log and b.mic == "on"


def test_after_a_click_the_name_is_left_out(bench):
    b = bench()
    click(b)
    b.hear(quiet(3), talk("hey jarvis open chrome", 14), quiet(12))
    assert b.sent == ["open chrome"]


def test_a_second_click_says_that_this_was_all(bench):
    b = bench()
    click(b)
    b.hear(quiet(3), talk("open chrome", 8))
    assert b.listening == "wake" and b.sent == []
    b.voice.talk()
    b.hear(quiet(2))
    assert b.sent == ["open chrome"] and b.windows == ["wake"]


def test_the_noise_of_a_click_is_no_sentence(bench):
    b = bench()
    click(b)
    b.hear(quiet(2), talk("", 3))
    b.voice.talk()
    b.hear(quiet(3), talk("open chrome", 8), quiet(12))
    assert b.sent == ["open chrome"] and b.mouth.said == [] and b.mouth.chimes == 2


def test_a_second_click_before_a_word_keeps_listening(bench):
    b = bench()
    click(b)
    b.hear(quiet(COMMAND - 5))
    b.voice.talk()
    b.hear(quiet(COMMAND - 5))
    assert b.listening == "wake"
    b.hear(quiet(8))
    assert b.listening == "" and b.sent == []


def test_a_click_while_jarvis_speaks_takes_the_word_from_it(bench):
    b = bench()
    b.mouth.begin("A long answer.")
    click(b)
    assert ("hush",) in b.mouth.log
    b.mouth.end()
    b.hear(quiet(3), talk("no I meant Friday", 12), quiet(12))
    assert b.sent == ["no I meant Friday"]


@pytest.mark.parametrize("says_something", [True, False])
def test_with_the_mic_off_it_opens_for_one_sentence(bench, says_something):
    b = bench()
    switch_off(b)
    opened = b.ear.opened
    click(b)
    assert b.ear.opened == opened + 1 and b.mic == "off"
    say_until_closed(b, *([quiet(3), talk("open chrome", 8), quiet(12)] if says_something else [quiet(COMMAND)]))
    assert b.sent == (["open chrome"] if says_something else []) and b.mic == "off" and b.listening == ""
    # Neither the name nor a window after the answer opens it again
    b.voice.request_finished(True)
    time.sleep(0.6)
    assert is_closed(b) and b.ear.opened == opened + 1 and [value for part, value in b.states if part == "mic"].count("on") == 1
    # And what was left of that mustn't open a window when it is switched on later
    b.voice.set_mic(True)
    until(lambda: b.mic == "on")
    b.nothing_for(0.6)


def test_with_the_mic_off_an_answer_gets_its_second_try(bench):
    b = bench()
    switch_off(b)
    b.voice.card_opened(SimpleNamespace(id="card-1", level=Level.ASK))
    click(b, "answer")
    b.hear(quiet(3), talk("maybe later or so", 10), quiet(12))
    until(lambda: any(YES_OR_NO in str(entry) for entry in b.mouth.log), "the question")
    assert not is_closed(b) and b.answers == []
    b.mouth.end()
    b.let_time_pass(lambda: b.listening == "answer")
    say_until_closed(b, quiet(3), talk("yes please", 10), quiet(12))
    assert b.answers == [("card-1", "yes")] and b.mic == "off"


def test_the_switch_ends_it(bench):
    b = bench()
    switch_off(b)
    click(b)
    b.voice.set_mic(False)
    until(lambda: is_closed(b), "the microphone to close")
    assert b.listening == "" and b.sent == []


def test_a_click_while_it_works_out_what_was_said_starts_again(bench):
    b = bench()
    click(b)
    b.parts.gate.clear()
    b.ear.push([*quiet(3), *talk("open chrome", 8), *quiet(12)])
    until(lambda: b.listening == "hearing", "the recogniser")
    b.voice.stop_listening()        # what the app does first
    b.voice.talk()
    b.parts.gate.set()
    b.let_time_pass(lambda: b.listening == "wake")
    b.hear(quiet(3), talk("open spotify", 8), quiet(12))
    assert b.sent == ["open spotify"]


def works_out(b, *parts):
    """Whisper is at work on this, and it isn't finished before b.parts.gate is set."""
    click(b)
    b.parts.gate.clear()
    b.ear.push([frame for part in parts for frame in part])
    until(lambda: b.listening == "hearing", "the recogniser")


def test_what_was_said_before_a_click_is_left_out(bench):
    """The microphone goes on while Whisper works."""
    b = bench()
    works_out(b, quiet(3), talk("open chrome", 8), quiet(12))
    b.ear.is_behind = True
    b.ear.push([*talk("mum are you coming", 12), *quiet(12)])
    b.voice.stop_listening()
    b.voice.talk()
    b.parts.gate.set()
    until(lambda: b.listening == "wake" and b.ear.waiting, "the window")
    b.ear.is_behind = False
    b.hear(quiet(3), talk("open spotify", 8), quiet(12))
    assert b.sent == ["open spotify"]


def test_the_time_to_speak_begins_when_it_listens(bench):
    b = bench()
    works_out(b, quiet(3), talk("open chrome", 8), quiet(12))
    b.voice.stop_listening()
    b.voice.talk()
    b.ear.is_behind = True
    time.sleep(1.0)
    b.ear.push(quiet(12))
    b.parts.gate.set()
    until(lambda: b.listening == "wake" and b.ear.waiting, "the window")
    b.ear.is_behind = False
    b.hear(quiet(COMMAND - 5))
    assert b.listening == "wake"
    b.hear(quiet(8))
    assert b.listening == "" and b.sent == []


def test_a_click_just_before_jarvis_notices_the_pause(bench):
    """The engine reads it only when Whisper is done. It meant that the owner has finished, and that is so."""
    b = bench()
    works_out(b, quiet(3), talk("open chrome", 8), quiet(12))
    before = time.monotonic() - 60
    b.voice._messages.put(lambda: b.voice._listen_now(before))
    b.parts.gate.set()
    until(lambda: b.sent, "the request")
    assert b.sent == ["open chrome"] and b.windows == ["wake"]


def test_a_second_click_uses_what_is_still_waiting(bench):
    """Otherwise the last words would be missing on a busy PC."""
    b = bench()
    click(b)
    b.hear(quiet(3), talk("open", 5))
    b.ear.is_behind = True
    b.voice.talk()
    b.ear.push([*talk("chrome please", 6), *quiet(1)])
    until(lambda: b.sent, "the request")
    assert b.sent == ["open chrome please"]


def test_without_a_microphone(bench):
    b = bench()
    switch_off(b)
    b.ear.problem = DeviceProblem("gone")
    b.voice.talk()
    until(lambda: any(event["type"] == "notice" for event in b.events), "the notice")
    notice = [event for event in b.events if event["type"] == "notice"][-1]
    assert notice["id"] == "mic" and notice["action"] == notice["action_label"] == "" and b.mic == "off" and b.listening == ""
    b.ear.problem = None
    click(b)
    b.ear.push([*quiet(3), *talk("open chrome", 8), *quiet(12)])
    until(lambda: b.sent == ["open chrome"])
    assert any(event["type"] == "notice_clear" for event in b.events)


def test_an_unused_answer_window_lasts_long_enough_to_read(bench):
    b = bench()
    switch_off(b)
    b.voice.card_opened(SimpleNamespace(id="card-1", level=Level.ASK))
    click(b, "answer")
    b.hear(quiet(ANSWER - 30))
    assert b.listening == "answer"
    say_until_closed(b, quiet(30))
    assert b.answers == []


# The app's part

def app_with(card=None, listening="", key="k", heard=60.0, thinks=False, speaks=False, counts=False):
    """heard: how long ago the owner has finished speaking."""
    from jarvis.app import App
    did = []
    app = SimpleNamespace(
        _approvals=SimpleNamespace(open_card=card), _key=key, _listening=listening, _key_panel=SimpleNamespace(open=lambda: did.append("panel")),
        stop_everything=lambda: did.append("stop"), _voice=SimpleNamespace(talk=lambda: did.append("talk")),
        _heard_at=time.monotonic() - heard, _brain=SimpleNamespace(busy=thinks), _speaker=SimpleNamespace(speaking=speaks), _power=SimpleNamespace(running=counts),
        _has_just_heard=lambda: App._has_just_heard(app))
    return app, did, App.talk.__wrapped__


@pytest.mark.parametrize("given, want", [
    ({}, ["stop", "talk"]),
    ({"listening": "hearing"}, ["stop", "talk"]),
    ({"listening": "wake"}, ["talk"]),
    ({"listening": "follow_up"}, ["talk"]),
    ({"listening": "answer"}, ["talk"]),
    ({"card": SimpleNamespace(level=Level.ASK)}, ["talk"]),
    ({"key": None}, ["panel"]),
    ({"listening": "hearing", "heard": 1.0}, []), ({"thinks": True, "heard": 1.0}, []), ({"thinks": True, "heard": 2.5}, ["stop", "talk"]),
    ({"card": SimpleNamespace(level=Level.ASK), "listening": "hearing", "heard": 1.0}, []),
    ({"heard": 1.0}, ["stop", "talk"]), ({"heard": 1.0, "speaks": True}, ["stop", "talk"]), ({"thinks": True, "heard": 1.0, "speaks": True}, ["stop", "talk"]),
    ({"listening": "hearing", "heard": 1.0, "counts": True}, ["stop", "talk"]),
])
def test_what_the_app_does_first(given, want):
    app, did, do = app_with(**given)
    do(app)
    assert did == want
