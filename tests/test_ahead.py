"""ElevenLabs hears the owner while they are still speaking: what it gets and when, when Jarvis takes the owner to have finished, and what happens when it goes wrong.

The time is counted in frames of 80 ms, and the owner's words come from tests/fake_elevenlabs.py."""
from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from fake_elevenlabs import DEFAULT_KEY, FakeElevenLabs
from helpers import wait_until
from jarvis.cancel import CancelToken
from jarvis.language import LastLanguage
from jarvis.voice.elevenlabs import ElevenLabs, ServiceProblem
from jarvis.voice.text import sounds_finished
from test_engine import HEY, Bench, Frame, quiet, talk

SETTINGS = SimpleNamespace(language="both", voice_model="m", voice_service="auto", voice_id="v", voice_name="n")


class Listener(Bench):
    """The bench of the engine, with the real service in front of the stand-in for ElevenLabs."""

    def __init__(self, eleven: FakeElevenLabs) -> None:
        from jarvis.voice.engine import Voice
        from jarvis.voice.service import VoiceService
        super().__init__()
        self.facts: list[dict[str, Any]] = []
        self.voice.stop()
        self.voice.threads[0].join(5)       # or it would take a frame that is meant for the next one
        self.eleven = eleven
        self.service = VoiceService(SimpleNamespace(voice_url=eleven.url), SETTINGS, lambda values: None, self.events.append, lambda: None)      # type: ignore[arg-type]
        self.service.start(DEFAULT_KEY)
        self.ear.waiting = False
        self.voice = Voice(microphone=self.ear, models=self.parts, speaker=self.mouth, wake_threshold=0.3,      # type: ignore[arg-type]
                           send_text=self._take, answer_card=lambda number, choice: self.answers.append((number, choice)), stop_everything=self._stop, busy=lambda: self.busy or self.counting,
                           emit=self.events.append, on_state=lambda part, value: self.states.append((part, value)), service=self.service, language=LastLanguage("both"))
        self.voice.may_announce = lambda: not self.busy
        self.voice.counts_down = lambda: self.counting
        self.voice.start()
        self.voice.set_mic(True)
        wait_until(lambda: self.ear.waiting, 5, "the first read")

    def _take(self, text: str, **facts: Any) -> None:
        self.sent.append(text)
        self.facts.append(facts)

    def recordings(self) -> list[int]:
        """How many frames each recording has that ElevenLabs has got to its end."""
        return [len(request["file"]) // 2560 for request in self.eleven.of("hear")]

    def answered(self, times: int) -> None:
        wait_until(lambda: len(self.eleven.of("hear")) == times and all(r["status"] for r in self.eleven.of("hear")), 5, f"{times} answers")
        time.sleep(0.05)                    # until the thread of the request has passed it on


@pytest.fixture
def eleven() -> Iterator[FakeElevenLabs]:
    with FakeElevenLabs() as fake:
        yield fake
        assert fake.violations == []


@pytest.fixture
def listener(eleven: FakeElevenLabs) -> Iterator[Listener]:
    b = Listener(eleven)
    yield b
    b.voice.stop()
    b.service.stop()


# ---------------------------------------------------------------------------------------------------------------------
# In front of the network
# ---------------------------------------------------------------------------------------------------------------------

def sound(frames: int, start: int = 0) -> np.ndarray:
    return np.arange(start, start + frames * 1280, dtype=np.int64).astype(np.int16)


def test_a_recording_arrives_as_a_whole(eleven: FakeElevenLabs) -> None:
    eleven.hears("Open the door.", "Open the door.")
    link = ElevenLabs(DEFAULT_KEY, eleven.url)
    recording = link.record(CancelToken())
    for n in range(5):
        assert recording.text is None
        recording.add(sound(1, n * 1280))
        time.sleep(0.01)
    assert eleven.of("hear") == [], "the stand-in counts a request once its body is complete"
    assert recording.transcript(5).text == "Open the door." == recording.text
    at_once = link.hear(sound(5), False, CancelToken())
    ahead, usual = eleven.of("hear")
    assert at_once.text == "Open the door." and ahead["file"] == usual["file"] and ahead["body"] == usual["body"], "both ways send the same"
    link.close()


def test_a_forgotten_recording_leaves_the_connection_open(eleven: FakeElevenLabs) -> None:
    link = ElevenLabs(DEFAULT_KEY, eleven.url)
    link.voices(CancelToken())
    client = link._link.client
    first = link.record(CancelToken())
    first.add(sound(3))
    first.forget()
    eleven.wait(lambda: len(eleven.of("hear")) == 1 and eleven.of("hear")[0]["status"] == 200)
    second = link.record(CancelToken())
    second.add(sound(2))
    assert second.transcript(5).text and link._link.client is client and link._link.users == 0
    link.close()


def test_after_a_stop_nothing_more_goes_out(eleven: FakeElevenLabs) -> None:
    link, token = ElevenLabs(DEFAULT_KEY, eleven.url), CancelToken()
    recording = link.record(token)
    recording.add(sound(3))
    time.sleep(0.05)
    token.cancel()
    time.sleep(0.2)
    assert eleven.of("hear") == [] and recording.text is None
    with pytest.raises(ServiceProblem):
        # A new request isn't touched by the stop of the old one.
        eleven.plan("hear", "no_credit")
        link.hear(sound(2), False, CancelToken())
    link.close()


# ---------------------------------------------------------------------------------------------------------------------
# When the owner has finished
# ---------------------------------------------------------------------------------------------------------------------

def test_in_one_breath_the_words_are_there_after_a_short_pause(listener: Listener, eleven: FakeElevenLabs) -> None:
    b = listener
    eleven.hears("Hey Jarvis, open the calculator.")
    b.hear(quiet(14), HEY, talk("open the calculator", 9), quiet(3))
    b.answered(1)
    assert b.sent == [] and b.listening == "wake", "three quiet frames may be a breath"
    b.hear(quiet(3))
    assert b.sent == ["open the calculator."]
    # 14 frames before the hit, the hit, 9 with words and 3 quiet ones: nothing is sent twice, and no silence is waited for
    assert b.recordings() == [27]


def test_who_goes_on_speaking_is_heard_to_the_end(listener: Listener, eleven: FakeElevenLabs) -> None:
    b = listener
    eleven.hears("Hey Jarvis, tell Rahul", "Hey Jarvis, tell Rahul that I am late.")
    b.hear(quiet(14), HEY, talk("tell rahul", 6), quiet(3), talk("that i am late", 8), quiet(3))
    b.answered(2)
    b.hear(quiet(3))
    assert b.sent == ["tell Rahul that I am late."] and b.recordings() == [24, 35]


def test_who_is_still_thinking_gets_time(listener: Listener, eleven: FakeElevenLabs) -> None:
    b = listener
    eleven.hears("Hey Jarvis, remind me to", "Hey Jarvis, remind me to call Mum.")
    b.hear(quiet(14), HEY, talk("remind me to", 6), quiet(3))
    b.answered(1)
    b.hear(quiet(14))
    assert b.sent == [] and b.listening == "wake", "today's 11 quiet frames would have cut this off"
    b.hear(talk("call mum", 5), quiet(3))
    b.answered(2)
    b.hear(quiet(3))
    assert b.sent == ["remind me to call Mum."]
    eleven.hears("Hey Jarvis, remind me to")
    b.hear(quiet(20), HEY, talk("remind me to", 6), quiet(3))
    b.answered(3)
    b.hear(quiet(17))
    assert b.sent[1:] == ["remind me to"], "after 19 quiet frames nothing more comes"


def test_an_answer_that_is_late_is_waited_for(listener: Listener, eleven: FakeElevenLabs) -> None:
    """Then nothing is quicker than before, but nothing is slower either, and nothing is sent twice."""
    b = listener
    eleven.hears("Hey Jarvis, what time is it?")
    eleven.plan("hear", "fine")
    b.hear(quiet(14), HEY, talk("what time is it", 9), quiet(11))
    wait_until(lambda: b.sent == ["what time is it?"], 5)
    assert b.recordings() == [27]


def test_only_the_name(listener: Listener, eleven: FakeElevenLabs) -> None:
    b = listener
    b.hear(quiet(14), HEY, quiet(3))
    assert b.mouth.chimes == 1 and b.listening == "wake" and b.sent == []
    eleven._words.clear()
    eleven.hears("What time is it?")
    b.hear(quiet(8), talk("what time is it", 9), quiet(3))
    b.answered(2)
    b.hear(quiet(3))
    # The new window begins six frames before the first word.
    assert b.sent == ["What time is it?"] and b.recordings()[1] == 6 + 9 + 3


def test_nothing_goes_out_while_nobody_speaks(listener: Listener, eleven: FakeElevenLabs) -> None:
    b = listener
    b.voice.request_finished(True)
    b.let_time_pass(lambda: b.listening == "follow_up")
    b.hear(quiet(75))
    assert b.listening == "" and eleven.of("hear") == []


@pytest.mark.parametrize("said, choice", [("Yes.", "yes"), ("हाँ, कर दो।", "yes"), ("No, don't.", "no")])
def test_a_card_is_answered_quickly(listener: Listener, eleven: FakeElevenLabs, said: str, choice: str) -> None:
    b = listener
    b.open_card()
    eleven.hears(said)
    b.hear(quiet(4), talk("yes", 5), quiet(3))
    b.answered(1)
    b.hear(quiet(3))
    assert b.answers == [("card-1", choice)] and b.sent == []


def test_an_uncertain_yes_doesnt_count(listener: Listener, eleven: FakeElevenLabs) -> None:
    b = listener
    b.open_card()
    eleven.logprob = -0.5
    eleven.hears("Yes.")
    b.hear(quiet(4), talk("yes", 5), quiet(3))
    b.answered(1)
    b.hear(quiet(9))
    assert b.answers == []


@pytest.mark.parametrize("play, times", [("busy", 2), ("broken", 2), ("gone", 2), ("no_credit", 1)])
def test_when_it_fails_it_counts_as_the_first_try(listener: Listener, eleven: FakeElevenLabs, play: str, times: int) -> None:
    b = listener
    eleven.plan("hear", *[play] * times)
    b.hear(quiet(14), HEY, talk("what time is it", 9), quiet(11))
    wait_until(lambda: b.sent == ["what time is it"], 8, "Whisper's words")
    assert len(eleven.of("hear")) == times


def test_a_stop_while_it_listens(listener: Listener, eleven: FakeElevenLabs) -> None:
    b = listener
    b.hear(quiet(14), HEY, talk("what time", 5))
    b.voice.stop_listening()
    b.hear(quiet(12))
    time.sleep(0.2)
    assert b.sent == [] and b.listening == "" and eleven.of("hear") == []
    eleven.hears("Hey Jarvis, open the door.")
    b.hear(quiet(14), HEY, talk("open the door", 9), quiet(3))
    b.answered(1)
    b.hear(quiet(3))
    assert b.sent == ["open the door."]


def test_the_countdown_is_heard_as_before(listener: Listener, eleven: FakeElevenLabs) -> None:
    """While the PC is about to shut down, the window stays open, and only a stop or a no counts in it."""
    b = listener
    b.counting = True
    b.let_time_pass(lambda: b.listening == "answer")
    eleven.hears("Stop!")
    b.hear(quiet(4), talk("stop", 4), quiet(11))
    wait_until(lambda: b.stops == 1, 5)
    assert len(eleven.of("hear")) == 1


FINISHED = ["", "open YouTube.", "Stop.", "why?", "what's the weather like in Delhi today?", "play", "tell me", "गाना चलाओ।", "volume kam karo", "What's that for?", "Rahul ko message bhejo",
            "Remind me at five."]
UNFINISHED = ["remind me to", "Open", "Send a message to", "Open the…", "Tell Rahul,", "और", "YouTube par", "राहुल को", "play some music and", "Can you", "make a website for", "I want you"]


@pytest.mark.parametrize("words", FINISHED)
def test_that_was_all(words: str) -> None:
    assert sounds_finished(words) is (words != "tell me")


@pytest.mark.parametrize("words", UNFINISHED)
def test_more_is_to_come(words: str) -> None:
    assert not sounds_finished(words)
