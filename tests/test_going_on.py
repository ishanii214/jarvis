"""Listening properly: the owner takes a breath in the middle of a request, isn't understood, or has to think about a question of Jarvis's.

The listening runs on the bench of test_ahead.py, and what becomes of a request in two parts is tried with the whole app and the stand-in for Claude."""
from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from fake_elevenlabs import FakeElevenLabs
from helpers import wait_until
from jarvis.voice import devices
from jarvis.voice.elevenlabs import Transcript
from jarvis.voice.level import BANDS, SILENCE, SLICES, Tones
from jarvis.voice.service import VoiceService
from jarvis.voice.speech import Speaker
from jarvis.voice.text import adds_nothing
from running import Jarvis
from test_ahead import Listener, eleven, listener                                                                          # noqa: F401
from test_engine import HEY, SORRY, quiet, talk

GOES_ON = 20            # so many frames of 80 ms the owner still has after a request


def ask(b: Listener, fake: FakeElevenLabs, words: str) -> None:
    """Hey Jarvis and a request, which has just been sent."""
    before = len(b.sent)
    fake.hears(f"Hey Jarvis, {words}")
    b.hear(quiet(14), HEY, talk(words, 8), quiet(3))
    b.answered(len(fake.of("hear")) or 1)
    b.hear(quiet(3))
    wait_until(lambda: len(b.sent) == before + 1, 5, "the request")


def go_on(b: Listener, fake: FakeElevenLabs, words: str, frames: int = 8, pause: int = 6) -> None:
    heard = len(fake.of("hear"))
    fake._words.clear()
    fake.hears(words)
    b.hear(quiet(pause), talk(words, frames), quiet(3))
    b.answered(heard + 1)
    b.hear(quiet(20))


def test_the_second_half_of_a_request_is_heard(listener: Listener, eleven: FakeElevenLabs) -> None:            # noqa: F811
    b = listener
    ask(b, eleven, "open YouTube.")
    assert b.facts == [{}] and b.listening == ""
    go_on(b, eleven, "And play a song.")
    assert b.sent == ["open YouTube.", "And play a song."] and b.facts[1] == {"goes_on": True} and b.windows == ["wake", "follow_up"]


def test_it_can_go_on_twice(listener: Listener, eleven: FakeElevenLabs) -> None:                              # noqa: F811
    b = listener
    ask(b, eleven, "open YouTube.")
    b.hear(quiet(4))
    for words in ("And play a song.", "In Hindi."):
        heard = len(eleven.of("hear"))
        eleven._words.clear()
        eleven.hears(words)
        b.hear(quiet(3), talk(words, 6), quiet(3))
        b.answered(heard + 1)
        b.hear(quiet(3))
        wait_until(lambda: b.sent[-1] == words, 5)
    assert len(b.sent) == 3 and b.facts[1:] == [{"goes_on": True}] * 2


def test_later_words_belong_to_somebody_else(listener: Listener, eleven: FakeElevenLabs) -> None:             # noqa: F811
    b = listener
    ask(b, eleven, "open YouTube.")
    b.hear(quiet(GOES_ON + 1), talk("and play a song", 8), quiet(11))
    assert len(b.sent) == 1 and b.listening == ""


@pytest.mark.parametrize("words, logprob", [("Please.", 0.0), ("Thank you.", 0.0), ("ठीक है।", 0.0), ("Haan ji", 0.0), ("Zubedu fala.", -1.6)])
def test_what_adds_nothing_leaves_the_request_alone(listener: Listener, eleven: FakeElevenLabs, words: str, logprob: float) -> None:        # noqa: F811
    b = listener
    ask(b, eleven, "open YouTube.")
    b.mouth.log.clear()
    eleven.logprob = logprob
    go_on(b, eleven, words)
    assert len(b.sent) == 1 and b.listening == "" and not b.mouth.paused
    assert ("hush",) not in b.mouth.log and b.mouth.said == [], "what Jarvis has to say to it is still said"


def test_the_name_begins_a_new_request(listener: Listener, eleven: FakeElevenLabs) -> None:                   # noqa: F811
    """Its first syllables have opened a window for the rest of the last request already."""
    b = listener
    ask(b, eleven, "open YouTube.")
    eleven._words.clear()
    eleven.hears(*["Hey Jarvis, what time is it?"] * 2)
    b.hear(quiet(4), talk("hey jar", 4), HEY, talk("what time is it", 8), quiet(3))
    b.answered(3)
    b.hear(quiet(3))
    assert b.sent == ["open YouTube.", "what time is it?"] and b.facts == [{}, {}] and b.windows == ["wake", "follow_up", "wake"]


def test_a_cough_leaves_the_request_alone(listener: Listener, eleven: FakeElevenLabs) -> None:                # noqa: F811
    b = listener
    ask(b, eleven, "open YouTube.")
    b.mouth.log.clear()
    b.hear(quiet(3), talk("hm", 2), quiet(14))
    wait_until(lambda: b.listening == "", 5)
    assert len(b.sent) == 1 and not b.mouth.paused and ("hush",) not in b.mouth.log


def test_a_stop_right_after_it_stops(listener: Listener, eleven: FakeElevenLabs) -> None:                     # noqa: F811
    b = listener
    ask(b, eleven, "open YouTube.")
    go_on(b, eleven, "Stop.", frames=4)
    assert b.stops == 1 and len(b.sent) == 1


def test_it_ends_when_jarvis_can_be_heard(listener: Listener, eleven: FakeElevenLabs) -> None:                # noqa: F811
    """Its own voice in the room must never be taken for the owner's."""
    b = listener
    ask(b, eleven, "open YouTube.")
    b.mouth.begin("Right away, sir.")
    b.hear(quiet(1), talk("right away sir", 10), quiet(11))
    b.mouth.end()
    b.hear(talk("and more", 8), quiet(11))
    assert len(b.sent) == 1 and b.windows == ["wake"]


def test_who_was_not_understood_need_not_say_the_name_again(listener: Listener, eleven: FakeElevenLabs) -> None:         # noqa: F811
    b = listener
    b.parts.says.extend([("mumble", -2.0)] * 9)
    eleven.logprob = -1.7
    for heard in (1, 2, 3):
        eleven._words.clear()
        eleven.hears("जुबेदु फला।")
        if heard == 1:
            b.hear(quiet(14), HEY)
        else:
            b.let_time_pass(lambda: b.listening == "follow_up")
        b.hear(talk("mumble mumble", 10), quiet(11))
        b.answered(heard)
        wait_until(lambda: b.mouth.said.count(SORRY) == heard, 5, f"sorry {heard}")
    b.nothing_for(0.8)
    assert b.sent == [], "words that nobody has said never reach Claude"
    eleven.logprob = 0.0
    ask(b, eleven, "open YouTube.")
    assert b.sent == ["open YouTube."]


def test_the_second_try_is_a_request(listener: Listener, eleven: FakeElevenLabs) -> None:                     # noqa: F811
    b = listener
    eleven.logprob = -1.7
    eleven.hears("जुबेदु फला।")
    b.hear(quiet(14), HEY, talk("mumble", 9), quiet(11))
    wait_until(lambda: len(b.mouth.said) == 1, 5)
    b.let_time_pass(lambda: b.listening == "follow_up")
    eleven.logprob = 0.0
    eleven._words.clear()
    eleven.hears("गाना चलाओ।")
    b.hear(quiet(8), talk("gaana chalao", 7), quiet(3))
    b.answered(2)
    b.hear(quiet(3))
    assert b.sent == ["गाना चलाओ।"] and b.facts == [{}]


def test_after_a_question_there_is_time_to_think(listener: Listener) -> None:                                 # noqa: F811
    b = listener
    for asked, frames in ((True, 188), (False, 75)):
        b.voice.request_finished(True, asked)
        b.let_time_pass(lambda: b.listening == "follow_up")
        b.hear(quiet(frames - 10))
        assert b.listening == "follow_up"
        b.hear(quiet(12))
        assert b.listening == ""


def test_questions_never_run_out(listener: Listener, eleven: FakeElevenLabs) -> None:                         # noqa: F811
    """Without a question there are at most five windows in a row, because of a television."""
    b = listener
    for _ in range(7):
        b.voice.request_finished(True, True)
        b.let_time_pass(lambda: b.listening == "follow_up")
        b.hear(quiet(190))
    assert b.windows == ["follow_up"] * 7


@pytest.mark.parametrize("words, nothing", [("", True), ("please", True), ("Thank you, Jarvis!", True), ("जल्दी से", True), ("ok ok", True), ("and please", False),
                                            ("now play it", False), ("on YouTube", False), ("in Hindi", False), ("stop", False)])
def test_adds_nothing(words: str, nothing: bool) -> None:
    assert adds_nothing(words) is nothing


# ---------------------------------------------------------------------------------------------------------------------
# What ElevenLabs is certain of
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("mean, is_clear", [(-0.2, True), (-0.99, True), (-1.01, False), (-2.7, False), (None, True)])
@pytest.mark.parametrize("text, language", [("Open the door", "eng"), ("दरवाज़ा खोलो", "hin"), ("darwaza kholo", "hin")])
def test_a_noise_is_no_request_in_any_language(mean: float | None, is_clear: bool, text: str, language: str) -> None:
    judge = VoiceService._judge
    heard = judge(SimpleNamespace(knows_hindi=True), Transcript(text, mean, mean, language))      # type: ignore[arg-type]
    assert heard.is_clear is is_clear


@pytest.mark.parametrize("text, is_clear", [("नहीं।", True), ("रहने दो।", True), ("nahi yaar", True), ("हाँ।", False),
                                            ("वह कल बाज़ार नहीं गया था और फिर", False)])
def test_a_no_counts_although_it_is_unsure(text: str, is_clear: bool) -> None:
    heard = VoiceService._judge(SimpleNamespace(knows_hindi=True), Transcript(text, -2.0, -2.0, "hin"))      # type: ignore[arg-type]
    assert heard.is_clear is is_clear and not heard.is_sure


# ---------------------------------------------------------------------------------------------------------------------
# The loudspeaker is open before the first word
# ---------------------------------------------------------------------------------------------------------------------

class Loud:
    delay = 0.0

    def __init__(self) -> None:
        self.log: list[str] = []
        self.problem = False

    def prepare(self) -> None:
        self.log.append("prepare")
        if self.problem:
            raise devices.DeviceProblem("gone")

    def write(self, samples: np.ndarray) -> None:
        self.log.append("write")
        self.delay += 0.08

    def finish(self) -> None: ...
    def abort(self) -> None: ...
    def close(self) -> None: ...


@pytest.fixture
def speaker() -> Iterator[tuple[Speaker, Loud, list[str], list[Any]]]:
    loud, troubles, shown = Loud(), [], []
    made = Speaker(loud, SimpleNamespace(voice=None, loading=True, failed=[]), 0, lambda speaking: None, shown.append)      # type: ignore[arg-type]
    made.on_trouble = troubles.append
    made.start()
    yield made, loud, troubles, shown
    made.stop()


def test_the_loudspeaker_gets_ready(speaker: Any) -> None:
    made, loud, troubles, _ = speaker
    made.get_ready()
    wait_until(lambda: loud.log == ["prepare"], 3)
    loud.problem = True
    made.get_ready()
    wait_until(lambda: len(loud.log) == 2, 3)
    made.set_on(False)
    made.get_ready()
    time.sleep(0.2)
    assert loud.log == ["prepare"] * 2 and troubles == [], "only the first sentence says what is wrong, and with the voice off nothing is opened"


def test_the_last_words_are_shown_too(speaker: Any) -> None:
    """The window hears each piece of the sound when the owner does, up to the end."""
    made, loud, _, shown = speaker
    loud.delay = 0.1
    count = 6 * 1764
    wave = (np.sin(np.arange(count) / 22050 * 2 * np.pi * 500) * np.linspace(1000, 20000, count)).astype(np.int16)
    began = time.monotonic()
    made.play("Hello.", wave)
    wait_until(lambda: shown and shown[-1] == SILENCE, 3)
    assert time.monotonic() - began >= 0.3 and max(sound.level for sound in shown) >= 18


# ---------------------------------------------------------------------------------------------------------------------
# What the window gets of a voice
# ---------------------------------------------------------------------------------------------------------------------

def tone(hertz: float, loud: float, rate: int = 16_000, noise: float = 0) -> np.ndarray:
    chance = np.random.default_rng(3)
    return (np.sin(np.arange(1280) / rate * 2 * np.pi * hertz) * loud + chance.normal(0, noise or 1e-9, 1280)).astype(np.int16)


@pytest.mark.parametrize("loud", [300, 3000, 25000])
def test_a_tone_is_seen_where_it_is(loud: float) -> None:
    """Also with a microphone that is set to be quiet."""
    places = []
    for hertz in (150, 500, 1500, 5000):
        ears = Tones(16_000, has_noise=True)
        for _ in range(12):
            ears.hear(tone(0, 0, noise=8))
        sound = ears.hear(tone(hertz, loud, noise=8))
        assert len(sound.bands) == SLICES and all(len(tones) == BANDS for tones in sound.bands)
        first = sound.bands[0]
        assert max(first) >= 85, (hertz, first)
        places.append(first.index(max(first)))
    assert places == sorted(set(places))


def test_a_fan_is_not_shown() -> None:
    ears, chance = Tones(16_000, has_noise=True), np.random.default_rng(5)
    heard = [ears.hear(chance.normal(0, 40, 1280).astype(np.int16)) for _ in range(150)]
    strongest = [max(max(tones) for tones in sound.bands) for sound in heard[20:]]
    assert np.mean(np.array(strongest) >= 30) < 0.02, strongest


def test_silence_stays_silent() -> None:
    for has_noise in (True, False):
        ears = Tones(22_050, has_noise)
        assert [ears.hear(np.full(1764, value, np.int16)) for value in (0, 0, 900)][0] == SILENCE
        assert ears.hear(np.zeros(1764, np.int16)).bands == SILENCE.bands


def test_the_room_is_shown_before_anybody_calls(listener: Listener) -> None:                                  # noqa: F811
    b = listener
    assert [e for e in b.events if e["type"] == "room"] == []
    ears = b.voice._tones
    chance = np.random.default_rng(1)
    for _ in range(20):
        ears.hear(chance.normal(0, 8, 1280).astype(np.int16))
    b.voice._tones = SimpleNamespace(hear=lambda frame: ears.hear(tone(600, 5000)))         # type: ignore[assignment]
    b.hear(quiet(2))
    room = [e for e in b.events if e["type"] == "room"]
    assert room and max(room[-1]["bands"][0]) >= 80
    b.voice._tones = ears
    b.hear(quiet(3))
    assert [e for e in b.events if e["type"] == "room"][-1]["bands"] == SILENCE.bands and not [e for e in b.events if e["type"] == "level"]


# ---------------------------------------------------------------------------------------------------------------------
# What becomes of a request in two parts, with the whole app
# ---------------------------------------------------------------------------------------------------------------------

REST = "The owner said this right after their last message"


def says_the_rest(j: Jarvis, words: str) -> int:
    mark = len(j.events)
    j.app.send_text(words, True, goes_on=True)
    return mark


def words_to_claude(j: Jarvis) -> list[tuple[str, str]]:
    return [(message["role"], "\n".join(block.get("text", "") for block in message["content"])) for message in j.bodies[-1]["messages"]]


@pytest.mark.parametrize("first", ["play headers", "play slow"])
def test_claude_gets_both_parts(jarvis: Callable[..., Jarvis], first: str) -> None:
    """The first request stops without a word, whether Claude has begun to answer or not, and nothing that was sent changes."""
    j = jarvis()
    j.send(first, spoken=True)
    j.fake.wait(lambda: len(j.calls) == 1)
    if first == "play slow":
        j.events.wait(lambda: "001, " in "".join(e.get("text", "") for e in j.events.all if e["type"] == "reply_text"), 10, "some text")
    mark = says_the_rest(j, "say and play a song")
    turn = j.finish(mark)
    assert turn.hints == [] and turn.problems == [] and "Stopped" not in turn.closed
    sent = words_to_claude(j)
    assert [role for role, _ in sent] == ["user", "assistant", "user"] and first in sent[0][1]
    assert "The owner went on speaking" in sent[1][1] and "stopped me" not in sent[1][1]
    assert REST in sent[2][1] and sent[2][1].endswith("say and play a song")
    assert j.bodies[-1]["messages"][:1] == [{**j.bodies[0]["messages"][0], "content": j.bodies[-1]["messages"][0]["content"]}]


def test_a_finished_request_has_no_second_part(jarvis: Callable[..., Jarvis]) -> None:
    j = jarvis()
    j.ask("say Good evening.", spoken=True)
    j.finish(says_the_rest(j, "say and play a song"))
    assert REST not in words_to_claude(j)[-1][1] and "went on speaking" not in words_to_claude(j)[1][1]


def test_what_claude_never_got_comes_in_one(jarvis: Callable[..., Jarvis]) -> None:
    """Both parts come before the brain has got round to the first."""
    j = jarvis()
    j.send("play headers")
    j.fake.wait(lambda: len(j.calls) == 1)
    # The brain gets no further than to its next request.
    with j.app._brain._changed:
        j.app.send_text("say open YouTube", True)
        mark = says_the_rest(j, "and play a song")
    j.fake.wait(lambda: len(j.calls) == 2)
    j.finish(mark)
    last = words_to_claude(j)[-1][1]
    assert last.endswith("say open YouTube and play a song") and REST not in last


def test_a_stop_is_still_a_stop(jarvis: Callable[..., Jarvis]) -> None:
    j = jarvis()
    mark = j.send("play headers", spoken=True)
    j.fake.wait(lambda: len(j.calls) == 1)
    turn, _ = j.stop(mark)
    assert "Stopped." in turn.hints
    j.finish(says_the_rest(j, "say and play a song"))
    assert REST not in words_to_claude(j)[-1][1], "whoever has said stop doesn't go on with it"


def test_the_engine_learns_whether_jarvis_has_asked(jarvis: Callable[..., Jarvis], monkeypatch: pytest.MonkeyPatch) -> None:
    j = jarvis()
    told: list[tuple[bool, bool]] = []
    monkeypatch.setattr(j.app._voice, "request_finished", lambda follow_up, has_asked=False: told.append((follow_up, has_asked)))
    j.ask("say Is this for school or for work?", spoken=True)
    j.ask("say It's done.", spoken=True)
    assert told == [(True, True), (True, False)]
