"""The listening state machine of section 7, with a microphone and models that follow a script. It counts in frames, so it runs much faster than speech.

The words of the owner reach real models in test_voice.py. Here every number of the tables in 7.2, 7.3 and 7.7 is tried from both sides."""
from __future__ import annotations

import itertools
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from helpers import wait_until
from jarvis.safety.approvals import Card
from jarvis.safety.levels import Level

SORRY, YES_OR_NO = "Sorry, I didn't catch that.", "Sorry, was that a yes or a no?"
ONLY_ENGLISH = "I only understand spoken English right now."
COMMAND, ANSWER = 75, 188           # how many frames a window waits for somebody to speak


@dataclass(frozen=True)
class Frame:
    speech: float = 0.0         # what the speech detector says
    wake: float = 0.0           # what the wake word model says
    word: str = ""              # the word that Whisper finds here
    logprob: float = -0.3
    ratio: float = 1.1          # Whisper's compression_ratio, which is high when it says the same thing over and over
    loud: int = 0


def talk(words: str, frames: int, logprob: float = -0.3, ratio: float = 1.1) -> list[Frame]:
    """Some words, spread over a number of frames."""
    each = words.split()
    return [Frame(0.9, 0.0, each[n * len(each) // frames] if each else "", logprob, ratio) for n in range(frames)]


def quiet(frames: int) -> list[Frame]:
    return [Frame()] * frames


HEY = [*talk("hey", 3), *talk("jarvis", 2), Frame(0.9, 0.1, "jarvis"), Frame(0.9, 0.99, "jarvis")]        # the score goes up with the last frames


class Ear:
    """A microphone that gives a frame whenever the engine asks, and nothing when the script is over."""

    def __init__(self) -> None:
        self.is_behind = False                  # a script takes no time, so the engine is only behind when a test says so
        self.frames: list[Frame] = [Frame()]         # by number; a frame carries its number in its first sample
        self.opened = self.closed = 0
        self.problem: Exception | None = None
        self.waiting = False                    # the engine has asked and there is nothing left
        self._queue: deque[int] = deque()
        self._changed = threading.Condition()

    @property
    def stored(self) -> int:
        return len(self._queue) if self.is_behind else 0

    def open(self) -> None:
        self.opened += 1
        if self.problem:
            raise self.problem

    def close(self) -> None:
        self.closed += 1

    def read(self, seconds: float) -> np.ndarray | None:
        with self._changed:
            if not self._queue:
                self.waiting = True
                self._changed.notify_all()
                self._changed.wait_for(lambda: self._queue, seconds)
            if not self._queue:
                return None
            self.waiting = False
            number = self._queue.popleft()
        samples = np.full(1280, self.frames[number].loud, np.int16)
        samples[0] = number
        return samples

    def feed(self, frames: list[Frame]) -> list[int]:
        """Gives the engine these frames and waits until it wants more. Returns their numbers."""
        with self._changed:
            first = len(self.frames)
            self.frames += frames
            self._queue.extend(range(first, len(self.frames)))
            self.waiting = False
            self._changed.notify_all()
            assert self._changed.wait_for(lambda: self.waiting and not self._queue, 20), "the engine doesn't take its frames"
        return list(range(first, len(self.frames)))

    def push(self, frames: list[Frame]) -> None:
        """The same without waiting."""
        with self._changed:
            first = len(self.frames)
            self.frames += frames
            self._queue.extend(range(first, len(self.frames)))
            self._changed.notify_all()


class Parts:
    """Stands in for Models. The three parts for listening read what the script says about each frame."""

    loading = False

    def __init__(self, ear: Ear) -> None:
        self.failed: list[str] = []
        self.wake_seen: list[int] = []
        self.recorded: list[list[int]] = []
        # What Whisper finds in the next recordings, instead of the words in their frames. With a number behind it: how certain it is.
        self.says: deque[str | tuple[str, float]] = deque()
        self.resets = 0
        self.gate = threading.Event()
        self.gate.set()
        self.voice = object()
        self.wake = SimpleNamespace(predict=self._score)
        self.vad = SimpleNamespace(predict=self._speech, reset_states=self._reset)
        self.whisper = SimpleNamespace(transcribe=self._transcribe)
        # Whether Whisper finds a call over Jarvis's own voice, one answer after the other. None: Whisper can't be asked.
        self.is_call: Callable[[np.ndarray], bool] | None = None
        self.begins_with_name: Callable[[np.ndarray], float] | None = None
        self.calls: deque[bool] = deque()
        self.looks: list[list[int]] = []
        self._ear = ear

    def can_look(self, *calls: bool) -> None:
        self.calls.extend(calls)
        self.is_call = self._look

    def _look(self, samples: np.ndarray) -> bool:
        assert samples.dtype == np.int16
        self.looks.append([int(x) for x in samples[::1280]])
        return self.calls.popleft()

    def _score(self, frame: np.ndarray) -> dict[str, float]:
        self.wake_seen.append(int(frame[0]))
        return {"hey_jarvis": self._ear.frames[int(frame[0])].wake}

    def _speech(self, frame: np.ndarray, frame_size: int) -> float:
        assert frame_size == 512
        return self._ear.frames[int(frame[0])].speech

    def _reset(self) -> None:
        self.resets += 1

    def _transcribe(self, samples: np.ndarray, **options: Any) -> tuple[Iterator[Any], None]:
        assert samples.dtype == np.float32
        assert options == {"language": "en", "beam_size": 1, "temperature": 0.0, "max_new_tokens": 128, "without_timestamps": True, "condition_on_previous_text": False}
        assert self.gate.wait(20)
        numbers = [round(float(x) * 32768) for x in samples[::1280]]
        self.recorded.append(numbers)
        if self.says:
            said = self.says.popleft()
            text, certainty = said if isinstance(said, tuple) else (said, -0.3)
            return iter([SimpleNamespace(text=f" {text}", avg_logprob=certainty, compression_ratio=1.1)]), None
        found = [self._ear.frames[n] for n in numbers if self._ear.frames[n].word]
        segments = []
        for (logprob, ratio), frames in itertools.groupby(found, lambda f: (f.logprob, f.ratio)):
            words = " ".join(word for word, _ in itertools.groupby(f.word for f in frames))
            segments.append(SimpleNamespace(text=f" {words}", avg_logprob=logprob, compression_ratio=ratio))
        return iter(segments), None


class Mouth:
    """Stands in for Speaker. A test says when it speaks."""

    def __init__(self) -> None:
        self.speaking, self.current, self.on, self.paused = False, "", True, False
        self.log: list[tuple[Any, ...]] = []

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def say(self, text: str, english: str | None = None) -> None:
        self.log.append(("say", text if english is None else english))

    def pause(self, on: bool) -> None:
        self.paused = on
        self.log.append(("pause", on))

    def set_on(self, on: bool) -> None:
        self.on = on

    def get_ready(self) -> None:
        pass

    def hush(self) -> None:
        self.speaking, self.current = False, ""
        self.log.append(("hush",))

    def chime(self) -> None:
        self.log.append(("chime",))

    @property
    def said(self) -> list[str]:
        return [entry[1] for entry in self.log if entry[0] == "say"]

    @property
    def chimes(self) -> int:
        return self.log.count(("chime",))

    def begin(self, text: str = "Hello.") -> None:
        self.speaking, self.current = True, text

    def end(self) -> None:
        self.speaking, self.current = False, ""


class Bench:
    def __init__(self, threshold: float = 0.3, problem: Exception | None = None) -> None:
        from jarvis.voice.engine import Voice
        self.ear, self.mouth = Ear(), Mouth()
        self.ear.problem = problem
        self.parts = Parts(self.ear)
        self.sent: list[str] = []
        self.answers: list[tuple[str, str]] = []
        self.stops = 0
        self.busy = self.counting = False
        self.holds: list[bool] = []             # what it said about the moment of the countdown: True means that somebody is speaking
        self.events: list[dict[str, Any]] = []
        self.states: list[tuple[str, str]] = []
        self.voice = Voice(microphone=self.ear, models=self.parts, speaker=self.mouth, wake_threshold=threshold, send_text=self.sent.append,     # type: ignore[arg-type]
                           answer_card=lambda number, choice: self.answers.append((number, choice)), stop_everything=self._stop, busy=lambda: self.busy or self.counting,
                           emit=self.events.append, on_state=lambda part, value: self.states.append((part, value)))
        self.voice.may_announce = lambda: not self.busy         # a countdown counts as busy, but Jarvis can speak meanwhile
        self.voice.counts_down = lambda: self.counting
        self.voice.on_owner_speaks = self.holds.append
        self.voice.start()
        self.voice.set_mic(True)
        if not problem:
            wait_until(lambda: self.ear.waiting, 5, "the first read")

    def _stop(self) -> None:
        self.stops += 1
        self.counting = False

    @property
    def listening(self) -> str:
        """"" while waiting, else the kind of window."""
        return next((value for part, value in reversed(self.states) if part == "listening"), "")

    @property
    def windows(self) -> list[str]:
        """Every window that was opened, in order."""
        kinds = [value for part, value in self.states if part == "listening"]
        return [k for before, k in zip(["", *kinds], kinds) if k not in ("", "hearing") and k != before]

    @property
    def mic(self) -> str:
        return next((value for part, value in reversed(self.states) if part == "mic"), "")

    def hear(self, *parts: list[Frame]) -> list[int]:
        return self.ear.feed([frame for part in parts for frame in part])

    def let_time_pass(self, true: Callable[[], Any], seconds: float = 3.0) -> float:
        """Silence, one frame every 20 ms, until something is true. Gives back how long it took."""
        began = time.monotonic()
        while not true():
            assert time.monotonic() - began < seconds, f"nothing happened within {seconds} s; states {self.states[-6:]}, said {self.mouth.log[-6:]}"
            self.ear.push(quiet(1))
            time.sleep(0.02)
        return time.monotonic() - began

    def nothing_for(self, seconds: float) -> None:
        """Silence for a while, during which no window may open."""
        count = len(self.windows)
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            self.ear.push(quiet(1))
            time.sleep(0.02)
        assert len(self.windows) == count, self.windows

    def open_card(self, number: str = "card-1") -> Card:
        """A card opens and its line is heard to the end."""
        card = Card(number, "read_clipboard", Level.ASK, "Read?", (), (), "Yes", "", "Shall I?")
        self.mouth.begin("Shall I?")
        self.voice.card_opened(card)
        self.hear(quiet(3))
        assert self.listening == ""
        self.mouth.end()
        self.let_time_pass(lambda: self.listening == "answer")
        return card


@pytest.fixture
def bench() -> Iterator[Callable[..., Bench]]:
    made: list[Bench] = []

    def make(**options: Any) -> Bench:
        made.append(Bench(**options))
        return made[-1]

    yield make
    for each in made:
        each.parts.gate.set()
        each.voice.stop()


# ---------------------------------------------------------------------------------------------------------------------
# The wake word: 7.1
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("threshold, score, hit", [(0.3, 0.3, True), (0.3, 0.29, False), (0.9, 0.9, True), (0.9, 0.89, False), (0.1, 0.1, True), (0.1, 0.09, False)])
def test_e09_thresholds(bench: Callable[..., Bench], threshold: float, score: float, hit: bool) -> None:
    b = bench(threshold=threshold)
    b.hear(quiet(14), [Frame(0.9, score)], quiet(1))
    assert (b.listening == "wake") is hit and ("hush",) not in b.mouth.log


@pytest.mark.parametrize("threshold, scores, hit", [
    # The last four together have to be 3.5 times the threshold: 1.05
    (0.3, [0.99], False), (0.3, [0.99, 0.05], False), (0.3, [0.99, 0.07], True), (0.3, [0.07, 0.99], True), (0.3, [0.26] * 6, False), (0.3, [0.27] * 6, True),
    (0.3, [0.99, 0, 0, 0.07], True), (0.3, [0.99, 0, 0, 0, 0.07], False), (0.3, [0.5, 0, 0.5, 0.06], True), (0.3, [0.5, 0, 0.5, 0.04], False),
    # 0.35, 0.7, 1.75 and 3.15
    (0.1, [0.34], False), (0.1, [0.36], True), (0.2, [0.69], False), (0.2, [0.71], True), (0.5, [0.9, 0.84], False), (0.5, [0.9, 0.86], True),
    (0.9, [0.78] * 6, False), (0.9, [0.79] * 6, True)])
def test_e09_thresholds_while_jarvis_speaks(bench: Callable[..., Bench], threshold: float, scores: list[float], hit: bool) -> None:
    """A piece of its own voice can look like the name for a moment. The owner's call does so for longer."""
    b = bench(threshold=threshold)
    b.mouth.begin()
    b.hear(quiet(14), [Frame(0.9, score) for score in scores], quiet(1))
    assert (b.listening == "wake") is hit and (("hush",) in b.mouth.log) is hit


@pytest.mark.parametrize("scores, calls, hit, looks", [
    ([0.29], [], None, []),                                     # not even a little likely
    ([0.31], [True], 3, [3]), ([0.11] * 4, [True], 5, [5]),     # half sure of the name: Whisper hears it after three frames
    ([0.31], [False, True], 6, [3, 6]),                         # or only after six
    ([0.99, 0.99], [False, False], None, [3, 6]),               # a piece of its own voice, although the scores are high
    ([0.9] * 4, [False], 3, []),                                # sure without Whisper
    ([0.31, *[0] * 7, 0.31], [False] * 4, None, [3, 6]),        # one doubt at a time
    ([0.31, *[0] * 11, 0.31], [False, False, True], 15, [3, 6, 15]),
])
def test_e09_whisper_decides_while_jarvis_speaks(bench: Callable[..., Bench], scores: list[float], calls: list[bool], hit: int | None, looks: list[int]) -> None:
    b = bench()
    b.parts.can_look(*calls)
    b.mouth.begin()
    b.hear(quiet(30))
    begin = len(b.ear.frames)
    for n, score in enumerate([*scores, *[0.0] * 8]):
        b.hear([Frame(0.9, score)])
        assert (b.listening == "wake") is (hit is not None and n >= hit), n
        if hit == n:
            break
    assert b.parts.looks == [list(range(begin + at - 24, begin + at + 1)) for at in looks], "always the last two seconds"
    assert (("hush",) in b.mouth.log) is (hit is not None)


@pytest.mark.parametrize("calls, more", [([True], 3), ([False, True], 6)])
def test_e09_nothing_is_lost_by_the_look(bench: Callable[..., Bench], calls: list[bool], more: int) -> None:
    """What the owner has said until Whisper has answered belongs to the recording."""
    b = bench()
    b.parts.can_look(*calls)
    b.mouth.begin("Once upon a time.")
    numbers = b.hear(quiet(30), [Frame(0.9, 0.35)], talk("open spotify now", more + 9), quiet(11))
    wait_until(lambda: b.sent, 5)
    first = numbers[30]
    assert b.sent == ["open spotify now"] and b.parts.recorded[0][0] == first - 3


@pytest.mark.parametrize("behind, command", [(0, True), (6, False)])
def test_e09_what_jarvis_says_during_the_look_is_no_command(bench: Callable[..., Bench], behind: int, command: bool) -> None:
    b = bench()
    b.ear.is_behind = True

    def look(samples: np.ndarray) -> bool:
        b.ear.push(talk("and then", behind))
        return True

    b.parts.is_call = look
    b.mouth.begin("Once upon a time.")
    b.hear(quiet(30), [Frame(0.9, 0.35)], talk("jarvis", 3))
    b.hear(talk("once more", 10 - behind), quiet(3))
    wait_until(lambda: b.listening != "hearing", 5)
    assert b.sent == [] and b.mouth.chimes == (0 if command else 1)


def test_e09_its_own_name_is_no_call_for_whisper_either(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.parts.can_look()
    b.mouth.begin("I am Jarvis.")
    b.hear(quiet(30), [Frame(0.9, 0.99)] * 4, quiet(8))
    assert b.listening == "" and b.parts.looks == []


def test_e09_one_score_is_enough_as_soon_as_it_is_silent(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.mouth.begin()
    b.hear(quiet(14), [Frame(0.9, 0.99)], quiet(14))
    assert b.listening == "" and b.mouth.speaking
    b.mouth.end()
    b.hear(quiet(3), [Frame(0.9, 0.3)], quiet(1))
    assert b.listening == "wake"


@pytest.mark.parametrize("sentence, hit", [
    ("I am Jarvis.", False), ("JARVIS is ready.", False), ("Say hey jarvis!", False), ("Hello.", True), ("Travis is here.", True), ("Jarvish is ready.", False),
    ("I am Jarwis.", False), *[(f"\u092e\u0948\u0902 {name} \u0939\u0942\u0901\u0964", False) for name in
                              ("\u091c\u093e\u0930\u094d\u0935\u093f\u0938", "\u091c\u093e\u0930\u0935\u093f\u0938", "\u091c\u0930\u094d\u0935\u093f\u0938",
                               "\u091c\u093e\u0930\u094d\u0935\u0940\u0938", "\u091c\u093e\u0935\u093f\u0938", "\u091c\u093e\u0930\u094d\u0935\u093f\u0936")]])
def test_e09_its_own_name(bench: Callable[..., Bench], sentence: str, hit: bool) -> None:
    b = bench()
    b.mouth.begin(sentence)
    b.hear(quiet(14), [Frame(0.9, 0.99)] * 2, quiet(1))
    assert (b.listening == "wake") is hit


def test_e09_its_own_name_echoes_for_a_second(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.mouth.begin("I am Jarvis.")
    b.hear(quiet(14))
    b.mouth.end()
    ended = time.monotonic()
    while time.monotonic() - ended < 0.8:
        b.hear([Frame(0.9, 0.99)])
        assert b.listening == "", f"a hit {time.monotonic() - ended:.2f} s after its own name"
        time.sleep(0.05)
    time.sleep(0.5)
    b.hear(quiet(14), [Frame(0.9, 0.99)])
    assert b.listening == "wake"


def names(b: Bench, *answers: float) -> list[list[int]]:
    """Whisper gives these answers to the question whether what was said begins with the name. Gives back the frames of every question."""
    asked: list[list[int]] = []

    def begins_with_name(samples: np.ndarray) -> float:
        asked.append([int(x) for x in samples[::1280]])
        return answers[len(asked) - 1]

    b.parts.begins_with_name = begins_with_name
    return asked


def slowly(b: Bench, frames: list[Frame]) -> None:
    """As fast as Whisper can answer on its own thread."""
    for frame in frames:
        b.hear([frame])
        time.sleep(0.01)


@pytest.mark.parametrize("answers, looks, called", [([0.9], 1, True), ([0.02], 1, True), ([0.0009], 1, False), ([0.01, 0.2], 2, True), ([0.01, 0.019], 2, False)])
def test_e01_the_name_alone(bench: Callable[..., Bench], answers: list[float], looks: int, called: bool) -> None:
    b = bench()
    asked = names(b, *answers)
    slowly(b, quiet(20))
    first = len(b.ear.frames)
    slowly(b, [*talk("jarvis", 6), *talk("what time is it", 12), *quiet(12)])
    assert [(each[0], len(each)) for each in asked] == [(first - 4, 12), (first - 4, 19)][:looks]
    if called:
        wait_until(lambda: b.sent == ["what time is it"], 5)
        assert b.parts.recorded[0][0] == first - 4 and b.mouth.chimes == 0
    else:
        assert b.sent == [] and b.windows == []


@pytest.mark.parametrize("behind, chimes, stops", [([], 1, 0), (talk("stop", 4), 0, 1)])
def test_e01_the_name_alone_and_little_behind_it(bench: Callable[..., Bench], behind: list[Frame], chimes: int, stops: int) -> None:
    b = bench()
    b.busy = True
    names(b, 0.9)
    slowly(b, [*quiet(20), *talk("jarvis", 7), *behind, *quiet(6)])
    wait_until(lambda: b.listening != "hearing", 5)
    assert (b.mouth.chimes, b.stops, b.sent) == (chimes, stops, []) and b.listening == ("" if stops else "wake")


def test_e01_the_name_has_to_come_first(bench: Callable[..., Bench]) -> None:
    """Whisper is asked about the beginning only, and not about a click."""
    b = bench()
    asked = names(b, 0.0, 0.0)
    slowly(b, [*quiet(20), *talk("i told", 14), *quiet(4), *talk("jarvis about it", 20)])
    assert len(asked) == 1
    slowly(b, [*quiet(20), *talk("x", 2), *quiet(20)])
    assert len(asked) == 1 and b.windows == []


def test_e01_hey_jarvis_does_not_wait_for_whisper(bench: Callable[..., Bench]) -> None:
    b = bench()
    gate = threading.Event()
    b.parts.begins_with_name = lambda samples: float(gate.wait(10))
    b.hear(quiet(20), talk("hey", 5), HEY, talk("open spotify", 9))
    assert b.listening == "wake"
    gate.set()
    b.hear(quiet(12))
    wait_until(lambda: b.sent == ["open spotify"], 5)
    assert b.windows == ["wake"]


def test_e01_not_the_name_that_jarvis_says(bench: Callable[..., Bench]) -> None:
    b = bench()
    asked = names(b)
    b.mouth.begin("Once upon a time.")
    slowly(b, [*quiet(20), *talk("jarvis", 20)])
    b.mouth.end()
    slowly(b, talk("jarvis", 20))
    assert asked == [] and b.windows == []


@pytest.mark.parametrize("apart, hits", [(11, 1), (12, 2)])
def test_hits_are_12_frames_apart(bench: Callable[..., Bench], apart: int, hits: int) -> None:
    b = bench()
    b.busy = True
    # "stop" ends the first window after three quiet frames, so the engine is waiting again long before the second score
    b.hear(quiet(14), HEY, talk("stop", 2), quiet(3))
    assert b.stops == 1 and b.listening == ""
    b.hear(quiet(apart - 6), [Frame(0.9, 0.99)], quiet(1))
    assert len(b.windows) == hits


def test_every_frame_goes_through_the_wake_model(bench: Callable[..., Bench]) -> None:
    b = bench()
    fed = b.hear(quiet(20), HEY, talk("what time is it", 9))
    b.parts.gate.clear()
    b.ear.push(quiet(11))
    wait_until(lambda: b.listening == "hearing", 5)
    b.ear.push([*talk("something else", 6), *quiet(5)])         # said while Whisper is working
    b.parts.gate.set()
    wait_until(lambda: b.sent == ["what time is it"] and b.ear.waiting, 5)
    assert b.parts.wake_seen == list(range(1, len(b.ear.frames))) and fed[0] == 1


def test_a_hit_only_counts_while_waiting(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.hear(quiet(14), HEY, quiet(3))
    assert b.windows == ["wake"] and b.mouth.chimes == 1
    b.hear(quiet(10), [Frame(0.9, 0.99)], quiet(2))
    assert b.mouth.chimes == 1 and b.listening == "wake"


# ---------------------------------------------------------------------------------------------------------------------
# The rules of a window: 7.2 and 7.3
# ---------------------------------------------------------------------------------------------------------------------

def open_window(b: Bench) -> None:
    """Hey Jarvis and a pause, which opens an empty window with a chime."""
    b.hear(quiet(14), HEY, quiet(3))
    assert b.listening == "wake" and b.mouth.chimes == 1 and b.parts.recorded == []


def test_e03_nobody_speaks(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    b.hear(quiet(COMMAND - 1))
    assert b.listening == "wake"
    b.hear(quiet(2))
    assert b.listening == "" and b.sent == [] and b.mouth.said == [] and b.parts.recorded == []


def test_e01_after_the_chime(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    spoken = b.hear(quiet(20), talk("what time is it", 10), quiet(10))
    assert b.sent == [] and b.listening == "wake"
    b.hear(quiet(1))
    wait_until(lambda: b.sent == ["what time is it"], 5)
    assert b.listening == "" and set(spoken[20:30]) <= set(b.parts.recorded[0])
    kinds = [value for part, value in b.states if part == "listening"]
    assert kinds[-3:] == ["wake", "hearing", ""]


def test_a_window_lasts_250_frames_at_most(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    numbers = b.hear(talk("a b c d", 249))
    assert b.sent == []
    b.hear(talk("e", 2))
    wait_until(lambda: b.sent, 5)
    assert b.sent[0].startswith("a b c d") and set(numbers) <= set(b.parts.recorded[0]) and len(b.parts.recorded[0]) <= 251


@pytest.mark.parametrize("words, frames, sent, stops, transcribed", [
    ("hello", 1, [], 0, 0), ("stop", 1, [], 0, 0), ("hello", 2, [], 0, 1), ("hello", 3, [], 0, 1), ("stop", 2, None, 1, 1), ("never mind", 3, None, 1, 1),
    ("hello", 4, ["hello"], 0, 1), ("stop", 4, None, 1, 1),
])
def test_how_much_speech_counts(bench: Callable[..., Bench], words: str, frames: int, sent: list[str] | None, stops: int, transcribed: int) -> None:
    """In this window a stop phrase may go to send_text(), which stops everything itself, or straight to stop_everything()."""
    b = bench()
    open_window(b)
    b.hear(quiet(5), talk(words, frames), quiet(11))
    wait_until(lambda: b.listening != "hearing", 5)
    assert len(b.parts.recorded) == transcribed
    if sent is None:
        assert b.stops + len(b.sent) == stops and b.sent in ([], [words])
    else:
        assert (b.sent, b.stops) == (sent, stops)
    if sent == []:
        assert b.listening == "wake", "the window goes on after a cough"
        b.hear(talk("what time is it", 8), quiet(11))
        wait_until(lambda: b.sent, 5)
        assert b.sent == ["what time is it"]


def test_a_cough_does_not_make_the_window_longer(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    b.hear(quiet(30), talk("", 1), quiet(43))
    assert b.listening == "wake"
    b.hear(quiet(75))
    assert b.listening == ""


def test_e02_in_one_breath(bench: Callable[..., Bench]) -> None:
    """The recording begins 14 frames before the hit, so that the whole name is in it, and there is no chime."""
    b = bench()
    numbers = b.hear(quiet(20), HEY, talk("what time is it", 8), quiet(11))
    wait_until(lambda: b.sent, 5)
    hit = numbers[20 + len(HEY) - 1]
    assert b.sent == ["what time is it"] and b.mouth.chimes == 0 and b.windows == ["wake"]
    assert b.parts.recorded[0][:15] == list(range(hit - 14, hit + 1))
    assert ("hush",) not in b.mouth.log[:1]


@pytest.mark.parametrize("speaking, sent", [(False, "open spotify"), (True, "jardis open spotify")])
def test_e02_a_name_that_whisper_spells_its_own_way(bench: Callable[..., Bench], speaking: bool, sent: str) -> None:
    """In silence the name is certain to be at the beginning. Over its own voice it may as well be something that Jarvis has just said."""
    b = bench()
    if speaking:
        b.mouth.begin("Once upon a time.")
    b.hear(quiet(20), talk("jardis", 5), [Frame(0.9, 0.1, "jardis"), Frame(0.9, 0.99, "jardis")], talk("open spotify", 9), quiet(11))
    wait_until(lambda: b.sent, 5)
    assert b.sent == [sent]


@pytest.mark.parametrize("frames, command", [(0, False), (1, False), (2, True), (3, True), (4, True)])
def test_e02_enough_speech_after_the_hit(bench: Callable[..., Bench], frames: int, command: bool) -> None:
    """A hit often comes in the middle of the next word, so little may be left of a short one."""
    b = bench()
    b.hear(quiet(14), HEY, talk("open spotify", frames), quiet(3))
    assert b.mouth.chimes == (0 if command else 1)
    b.hear(quiet(8))
    if command:
        wait_until(lambda: b.sent == ["open spotify"], 5)
    else:
        assert b.sent == [] and b.listening == "wake"


@pytest.mark.parametrize("frames, command", [(3, False), (8, True)])            # with 4 to 7 it is a question of whether the frames up to the hit count
def test_e05_while_jarvis_speaks(bench: Callable[..., Bench], frames: int, command: bool) -> None:
    """Its own voice is still in the room, so only four frames from before the hit are kept and more speech is needed."""
    b = bench()
    b.mouth.begin("Once upon a time.")
    numbers = b.hear(quiet(14), HEY)
    assert b.mouth.log[0] == ("hush",) and not b.mouth.speaking
    b.hear(talk("open spotify", frames), quiet(3))
    assert b.mouth.chimes == (0 if command else 1)
    b.hear(quiet(8))
    if command:
        wait_until(lambda: b.sent == ["open spotify"], 5)
        assert b.parts.recorded[0][:5] == [numbers[-1] - n for n in (4, 3, 2, 1, 0)]


@pytest.mark.parametrize("words, frames, busy, stops", [
    ("stop", 2, True, 1), ("stop", 3, True, 1), ("service stop", 3, True, 1), ("stop", 1, True, 0), ("stop", 1, False, 0), ("stock", 2, True, 0),
])
def test_e06_hey_jarvis_stop(bench: Callable[..., Bench], words: str, frames: int, busy: bool, stops: int) -> None:
    """While something runs, the short rest after the wake word may be a stop, also with a wrongly heard first word."""
    b = bench()
    b.busy = busy
    b.hear(quiet(14), HEY, talk(words, frames), quiet(3))
    wait_until(lambda: b.listening != "hearing", 5)
    assert b.stops == stops and b.sent == []
    assert (b.listening, b.mouth.chimes) == (("", 0) if stops else ("wake", 1))


@pytest.mark.parametrize("words, frames, stops", [("stop", 2, 1), ("stop", 3, 1), ("canceled that", 3, 1), ("stop", 1, 0), ("mute", 2, 0), ("mute", 3, 0)])
def test_e06_a_short_word_while_jarvis_speaks(bench: Callable[..., Bench], words: str, frames: int, stops: int) -> None:
    b = bench()
    b.mouth.begin("Once upon a time.")
    b.hear(quiet(14), HEY, talk(words, frames), quiet(3))
    wait_until(lambda: b.listening != "hearing", 5)
    assert (b.stops, b.sent) == (stops, [])
    assert (b.listening, b.mouth.chimes) == (("", 0) if stops else ("wake", 1))


@pytest.mark.parametrize("words, frames, sent, stops", [("mute", 2, ["mute"], 0), ("mute", 3, ["mute"], 0), ("stop", 2, [], 1), ("hello there", 3, ["hello there"], 0)])
def test_e02_a_short_command(bench: Callable[..., Bench], words: str, frames: int, sent: list[str], stops: int) -> None:
    """With nothing to stop it is used like any other, but only when the owner has stopped talking."""
    b = bench()
    b.hear(quiet(14), HEY, talk(words, frames), quiet(10))
    assert (b.sent, b.stops, b.mouth.chimes, b.listening) == ([], 0, 0, "wake")
    b.hear(quiet(1))
    wait_until(lambda: b.listening == "", 5)
    assert (b.sent, b.stops, b.mouth.said, b.mouth.chimes) == (sent, stops, [], 0)


@pytest.mark.parametrize("words, busy, speaking, then", [
    ("stop", True, False, "stops"), ("just stop it", True, False, "stops"), ("service cancel that", True, False, "stops"), ("hrs stop", False, True, "stops"),
    ("bus stop", False, False, "asks"), ("just stop it", False, False, "asks"), ("find the bus stop", True, False, "asks"), ("stop the music", True, False, "asks"),
    ("don't stop", True, False, "goes on"), ("please never stop", True, False, "goes on"), ("don't stop", False, True, "goes on"), ("don't stop", False, False, "asks"),
])
def test_e06_words_in_front_of_a_stop(bench: Callable[..., Bench], words: str, busy: bool, speaking: bool, then: str) -> None:
    """They count as part of the name while there is something to stop. "Don't stop" is no wish for anything new."""
    b = bench()
    b.busy = busy
    if speaking:
        b.mouth.begin("Once upon a time.")
    b.hear(quiet(20), HEY, talk(words, 9), quiet(11))
    wait_until(lambda: b.parts.recorded and b.listening == "", 5)
    b.hear(quiet(5))
    assert (b.stops, b.sent) == ({"stops": 1}.get(then, 0), [words] if then == "asks" else [])
    assert (b.mouth.said, b.mouth.chimes, b.listening) == ([], 0, "")


def called_over_its_voice(b: Bench, frames: int, speaking: bool = True) -> int:
    """The name, so many frames with speech and a pause. Gives back the number of the frame with the hit."""
    if speaking:
        b.mouth.begin("Once upon a time.")
    numbers = b.hear(quiet(20), HEY, talk("x", frames), quiet(11))
    wait_until(lambda: b.stops or b.sent or b.mouth.chimes, 5, "a stop, a request or the chime")
    return numbers[20 + len(HEY) - 1]


@pytest.mark.parametrize("frames", [2, 9, 11])
@pytest.mark.parametrize("second, stops, sent", [
    ("Hey Jarvis, stop.", 1, []), ("Hey Jarvis, cancel that!", 1, []), ("Jarvis stop it", 1, []),
    ("Hey Jarvis, top up my phone.", 0, ["shop."]), ("Hey Jarvis, don't stop.", 0, ["shop."]), ("", 0, ["shop."]),
])
def test_p07_a_second_look(bench: Callable[..., Bench], frames: int, second: str, stops: int, sent: list[str]) -> None:
    """Over its own voice the recording begins 4 frames before the hit, which can be in the middle of "stop". When little was said and that isn't a stop, Whisper gets
    it once more, from 14 frames before the hit on. Only a stop counts then."""
    b = bench()
    b.parts.says += ["shop.", second]
    hit = called_over_its_voice(b, frames)
    first, again = b.parts.recorded
    assert (first[0], again[0], first[-1]) == (hit - 4, hit - 14, again[-1]) and again == list(range(again[0], again[-1] + 1))
    # So short a word is only sent to Claude after the chime (7.3, step 4).
    assert (b.stops, b.sent, b.mouth.chimes) == (stops, sent if frames > 2 else [], 0 if stops or frames > 2 else 1)


@pytest.mark.parametrize("words, certainty, frames", [("shop.", -0.51, 9), ("Let's go and see.", -0.9, 15), ("mumble", -1.5, 9)])
def test_p07_words_that_may_have_been_a_stop(bench: Callable[..., Bench], words: str, certainty: float, frames: int) -> None:
    """Sent to Claude, "shop." would begin a request that nobody has made. So the owner says it again, now that Jarvis is silent."""
    b = bench()
    b.parts.says += [(words, certainty), "Hey Jarvis, shop."]
    called_over_its_voice(b, frames)
    assert (b.stops, b.sent, b.mouth.chimes, b.listening) == (0, [], 1, "wake")
    b.mouth.end()
    b.hear(quiet(3), talk(words, 9, max(certainty, -0.9)), quiet(12))
    wait_until(lambda: b.sent, 5, "the request")
    assert (b.stops, b.sent, b.mouth.chimes, b.mouth.said) == (0, [words], 1, [])


@pytest.mark.parametrize("certainty, frames, speaking", [(-0.45, 9, True), (-0.9, 16, True), (-0.9, 9, False)])
def test_p07_words_that_count_at_once(bench: Callable[..., Bench], certainty: float, frames: int, speaking: bool) -> None:
    """Whisper is sure enough, too much was said for a "stop", or Jarvis was silent."""
    b = bench()
    b.parts.says += [("What time is it?", certainty), "Hey Jarvis, what time is it?"]
    called_over_its_voice(b, frames, speaking)
    assert (b.stops, b.sent, b.mouth.chimes) == (0, ["What time is it?"], 0)


@pytest.mark.parametrize("first, frames, speaking", [("Stop.", 9, True), ("shop", 16, True), ("shop", 9, False)])
def test_p07_one_look_is_enough(bench: Callable[..., Bench], first: str, frames: int, speaking: bool) -> None:
    """It is a stop already, too much was said, or Jarvis was silent."""
    b = bench()
    b.busy = first == "Stop."
    b.parts.says += [first, "Hey Jarvis, stop."]
    called_over_its_voice(b, frames, speaking)
    assert len(b.parts.recorded) == 1
    assert (b.stops, b.sent) == ((1, []) if first == "Stop." else (0, ["shop"]))


def test_the_report_about_its_own_voice(bench: Callable[..., Bench], caplog: pytest.LogCaptureFixture) -> None:
    """One line in the log each time that Jarvis has finished speaking (section 5)."""
    b = bench()
    asked: list[str] = []

    def summary() -> tuple[int, int, bool]:
        asked.append(threading.current_thread().name)
        return -15 * len(asked), 38, len(asked) == 1

    b.voice.own_voice = SimpleNamespace(summary=summary)
    caplog.set_level("INFO", logger="jarvis")
    for _ in range(2):
        b.mouth.begin()
        b.hear(quiet(5))
        assert len(asked) == sum("own-voice" in line for line in caplog.messages)
        b.mouth.end()
        b.hear(quiet(5))
    assert [line for line in caplog.messages if "own-voice" in line] == ["own-voice left=-15 offset=38 found=yes", "own-voice left=-30 offset=38 found=no"]
    assert set(asked) == {"voice"}


# ---------------------------------------------------------------------------------------------------------------------
# G3, 7.8: stopping a countdown by voice. A shutdown against the owner's will can cost them work, one that didn't happen costs nothing.
# ---------------------------------------------------------------------------------------------------------------------

STAYS_ON = "I didn't catch that, so the PC stays on."


def counting(bench: Callable[..., Bench]) -> Bench:
    """The last 30 seconds run, and the window for a stop is open."""
    b = bench()
    b.counting = True
    b.let_time_pass(lambda: b.listening == "answer")
    b.nothing_for(0.3)
    return b


def held(b: Bench) -> bool:
    """Whether the moment itself has to wait at this moment."""
    return bool(b.holds) and b.holds[-1]


@pytest.mark.parametrize("words, frames, ends", [
    ("stop", 2, True), ("cancel that", 4, True), ("no", 2, True), ("please don't do that", 8, True), ("leave it on", 6, True),
    ("nice weather today", 9, False), ("yes", 5, False), ("the next bus leaves at nine", 12, False)])
def test_g03_words_without_the_name(bench: Callable[..., Bench], words: str, frames: int, ends: bool) -> None:
    b = counting(bench)
    b.hear(talk(words, frames), quiet(11))
    wait_until(lambda: b.stops == 1 if ends else len(b.parts.recorded) == 1 and b.listening != "hearing", 5)
    if ends:
        b.let_time_pass(lambda: b.listening == "")
        b.nothing_for(0.6)
    else:
        b.let_time_pass(lambda: b.listening == "answer")
    assert (b.stops, b.sent, b.mouth.said, b.mouth.chimes) == (int(ends), [], [], 0)


def test_g03_the_window_stays_open_until_the_end(bench: Callable[..., Bench]) -> None:
    """An ordinary one for an answer closes after 15 s."""
    b = counting(bench)
    b.hear(quiet(3 * ANSWER))
    b.let_time_pass(lambda: b.listening == "answer")
    b.hear(talk("nice weather", 5), quiet(11 + 2 * ANSWER))
    b.let_time_pass(lambda: b.listening == "answer")
    b.counting = False
    b.let_time_pass(lambda: b.listening == "")
    b.nothing_for(0.6)
    assert (b.stops, b.sent, b.mouth.said) == (0, [], [])


@pytest.mark.parametrize("words, sent, ends", [("jarvis stop", [], True), ("jarvis what time is it", ["what time is it"], False), ("jarvis no", None, True)])
def test_g03_its_name_without_a_hit(bench: Callable[..., Bench], words: str, sent: list[str] | None, ends: bool) -> None:
    """The name can be missed by the wake word and be heard by Whisper."""
    b = counting(bench)
    b.hear(talk(words, 9), quiet(11))
    wait_until(lambda: b.stops == 1 if ends else b.sent, 5)
    assert (b.stops, b.mouth.said) == (int(ends), []) and (sent is None or b.sent == sent)


@pytest.mark.parametrize("words, logprob, sent, ends, said", [
    ("stop", -0.3, [], True, []), ("service cancel that", -0.3, [], True, []), ("don't", -0.3, None, True, []), ("what time is it", -0.3, ["what time is it"], False, []),
    ("open word", -1.5, [], True, [STAYS_ON])])
def test_g03_words_after_a_hit(bench: Callable[..., Bench], words: str, logprob: float, sent: list[str] | None, ends: bool, said: list[str]) -> None:
    b = counting(bench)
    b.hear(HEY, talk(words, 7, logprob), quiet(11))
    wait_until(lambda: b.stops == 1 if ends else b.sent, 5)
    b.hear(quiet(3))
    assert (b.stops, b.mouth.said) == (int(ends), said) and (sent is None or b.sent == sent)


@pytest.mark.parametrize("left", [0, 1, 2, 3])
def test_g03_a_stop_that_the_hit_has_swallowed(bench: Callable[..., Bench], left: int) -> None:
    """The recording begins 14 frames before the hit, so the word is in it."""
    b = counting(bench)
    b.hear(quiet(14), talk("hey", 3), talk("jarvis", 4), talk("stop", 3), [Frame(0.9, 0.99, "stop")], talk("stop", left), quiet(11))
    wait_until(lambda: b.stops == 1, 5)
    b.hear(quiet(3))
    assert (b.sent, b.mouth.said, b.mouth.chimes, b.listening) == ([], [], 0, "")


@pytest.mark.parametrize("before", [quiet(3), [*talk("", 5), *quiet(11)]], ids=["at once", "after a cough"])
@pytest.mark.parametrize("after", ["silence", "nonsense", "stop", "a request"])
def test_g03_its_name_alone(bench: Callable[..., Bench], before: list[Frame], after: str) -> None:
    b = counting(bench)
    b.hear(quiet(14), HEY, before)
    wait_until(lambda: b.mouth.chimes == 1 and b.listening == "wake", 5)
    assert b.stops == 0 and held(b), "the PC mustn't go off while Jarvis waits for the owner's words"
    b.hear(*{"silence": [quiet(COMMAND - 1)], "nonsense": [talk("open word", 7, -1.5), quiet(11)], "stop": [talk("stop", 3), quiet(11)],
             "a request": [talk("what time is it", 9), quiet(11)]}[after])
    if after == "silence":
        assert b.stops == 0 and held(b)
        b.hear(quiet(2))
    if after == "a request":
        wait_until(lambda: b.sent == ["what time is it"], 5)
        b.let_time_pass(lambda: not held(b))
        assert (b.stops, b.mouth.said) == (0, [])
    else:
        wait_until(lambda: b.stops == 1, 5)
        b.hear(quiet(3))
        assert (b.sent, b.mouth.said) == ([], [] if after == "stop" else [STAYS_ON])
        assert not held(b)


def test_g03_the_moment_waits_for_whoever_speaks(bench: Callable[..., Bench]) -> None:
    b = counting(bench)
    b.hear(talk("nice", 1))
    assert not held(b), "one frame can be a click"
    b.hear(talk("weather today", 1))
    assert held(b)
    b.parts.gate.clear()                        # Whisper takes its time
    b.ear.push([*talk("weather today", 4), *quiet(11)])
    wait_until(lambda: b.listening == "hearing", 5)
    assert held(b)
    b.parts.gate.set()
    b.let_time_pass(lambda: b.listening == "answer")
    assert not held(b) and b.stops == 0


def test_g03_no_window_while_a_card_is_open(bench: Callable[..., Bench]) -> None:
    """There "no" means the card."""
    b = bench()
    card = b.open_card()
    b.counting = True
    b.hear(talk("no", 4), quiet(11))
    wait_until(lambda: b.answers == [(card.id, "no")], 5)
    b.hear(quiet(20))
    assert b.stops == 0 and b.listening == ""
    b.voice.card_closed()
    b.let_time_pass(lambda: b.listening == "answer")


@pytest.mark.parametrize("words, logprob, sent, said, chimes", [
    ("hey jarvis open word", -0.3, ["open word"], [], 1), ("jarvis", -0.3, [], [], 2), ("hey jarvis hey jarvis", -0.3, [], [], 2), ("open word", -1.0, ["open word"], [], 1),
    ("open word", -1.01, [], [SORRY], 1), ("", -0.3, [], [SORRY], 1),
])
def test_what_becomes_of_the_words(bench: Callable[..., Bench], words: str, logprob: float, sent: list[str], said: list[str], chimes: int) -> None:
    b = bench()
    open_window(b)
    b.hear(talk(words, 7, logprob), quiet(11))
    wait_until(lambda: b.listening != "hearing" and len(b.parts.recorded) == 1, 5)
    assert (b.sent, b.mouth.said, b.mouth.chimes) == (sent, said, chimes)
    assert b.listening == ("wake" if chimes == 2 else "")


@pytest.mark.parametrize("speech, understood", [
    (talk("open word", 4) + talk("please now", 4, -0.9), True), (talk("open word", 4) + talk("please now", 4, -1.01), False),         # the lowest of all segments
    (talk("open word", 7, ratio=2.4), True), (talk("open word", 7, ratio=2.41), False),
    (talk("open word", 4) + talk("please now", 4, ratio=2.5), False),                                                                 # the highest of all
])
def test_e20_what_counts_as_understood(bench: Callable[..., Bench], speech: list[Frame], understood: bool) -> None:
    b = bench()
    open_window(b)
    b.hear(speech, quiet(11))
    wait_until(lambda: b.sent or b.mouth.said, 5)
    assert bool(b.sent) is understood and b.mouth.said[:1] == ([] if understood else [SORRY])
    assert not understood or b.sent[0].split()[:2] == ["open", "word"]


def test_e20_why_it_was_not_understood_is_said_once(bench: Callable[..., Bench]) -> None:
    """Only after real speech, because a short noise says nothing about a language."""
    b = bench()
    for words, frames, logprob, said in (("mumble", 7, -1.5, SORRY), ("mumble", 8, -1.5, f"{SORRY} {ONLY_ENGLISH}"), ("mumble", 20, -1.5, SORRY),
                                         ("kitna ho gaya", 12, -0.3, SORRY)):
        b.mouth.log.clear()
        b.parts.recorded.clear()
        open_window(b)
        b.hear(talk(words, frames, logprob), quiet(11))
        wait_until(lambda: b.mouth.said and b.listening == "", 5)
        b.hear(quiet(1))
        assert " ".join(b.mouth.said) == said and b.sent == [], (words, frames)


def test_e20_also_at_a_card(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.open_card()
    b.hear(quiet(5), talk("mumble", 8, -1.5), quiet(11))
    b.let_time_pass(lambda: b.windows == ["answer", "answer"] or b.listening == "answer")
    assert " ".join(b.mouth.said) == f"{YES_OR_NO} {ONLY_ENGLISH}" and b.answers == []


def test_e20_words_that_were_understood_need_no_excuse(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.open_card()
    b.hear(quiet(5), talk("maybe later", 10), quiet(11))
    b.let_time_pass(lambda: b.windows == ["answer", "answer"] or b.listening == "answer")
    assert b.mouth.said == [YES_OR_NO]


def test_e20_with_the_voice_off(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.mouth.on = False
    b.hear(quiet(14), HEY, quiet(3), talk("mumble", 9, -1.5), quiet(11))
    wait_until(lambda: any(e["type"] == "hint" for e in b.events), 5)
    b.hear(quiet(1))
    assert [e["text"] for e in b.events if e["type"] == "hint"] == [f"{SORRY} {ONLY_ENGLISH}"] and b.mouth.said == []           # a second hint would hide the first


@pytest.mark.parametrize("words", ["kitna ho gaya", "spotify kholo", "haan", "han", "theek hai", "\u0915\u094d\u0930\u094b\u092e \u0916\u094b\u0932\u094b"])
def test_e20_hindi_from_whisper_is_not_what_was_said(bench: Callable[..., Bench], words: str) -> None:
    """It knows only English. Hindi among its words is what it made of something else, and must never be acted on (FEATURE-2, section 4, case 1)."""
    b = bench()
    open_window(b)
    b.hear(talk(words, 6), quiet(11))
    wait_until(lambda: b.mouth.said == [SORRY], 5)
    assert b.sent == [] and b.listening == "" and b.stops == 0


@pytest.mark.parametrize("words, answers, stops, said", [
    ("haan", [], 0, [YES_OR_NO]), ("han", [], 0, [YES_OR_NO]), ("haan ji", [], 0, [YES_OR_NO]), ("theek hai", [], 0, [YES_OR_NO]), ("kar do", [], 0, [YES_OR_NO]),
    ("nahi", [("card-1", "no")], 0, []), ("mat karo", [("card-1", "no")], 0, []), ("theek hai mat karo", [("card-1", "no")], 0, []),
    ("ruko", [], 1, []), ("rehne do", [], 1, []), ("stop", [], 1, []),
])
def test_e20_hindi_from_whisper_at_a_card(bench: Callable[..., Bench], words: str, answers: list[tuple[str, str]], stops: int, said: list[str]) -> None:
    """A stop or a no counts whatever language it seems to be. A yes doesn't."""
    b = bench()
    b.open_card()
    b.hear(quiet(5), talk(words, 6), quiet(11))
    wait_until(lambda: b.listening != "hearing" and b.parts.recorded, 5)
    if said:
        b.let_time_pass(lambda: b.windows == ["answer", "answer"] or b.listening == "answer")
    assert (b.answers, b.stops, b.mouth.said, b.sent) == (answers, stops, said, [])


@pytest.mark.parametrize("words", ["ruko", "bas karo"])
def test_e20_a_hindi_stop_counts(bench: Callable[..., Bench], words: str) -> None:
    b = bench()
    open_window(b)
    b.hear(talk(words, 5), quiet(11))
    wait_until(lambda: b.stops + len(b.sent) == 1, 5)
    assert b.sent in ([], [words]) and b.mouth.said == []


def test_a_window_holds_the_speaker_back(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    assert b.mouth.paused
    b.hear(quiet(76))
    assert not b.mouth.paused and ("hush",) not in b.mouth.log, "what was waiting is let go when nobody spoke"
    b.mouth.log.clear()
    open_window(b)
    b.hear(talk("what time is it", 8), quiet(11))
    wait_until(lambda: b.sent, 5)
    wait_until(lambda: not b.mouth.paused, 5)
    assert ("hush",) in b.mouth.log and b.mouth.log.index(("hush",)) < len(b.mouth.log) - 1 - b.mouth.log[::-1].index(("pause", False)), "what was waiting is dropped"


def test_the_detector_is_reset_for_each_window(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    first = b.parts.resets
    b.hear(quiet(76))
    b.mouth.log.clear()
    open_window(b)
    assert first >= 1 and b.parts.resets > first


# ---------------------------------------------------------------------------------------------------------------------
# After a reply: 7.4
# ---------------------------------------------------------------------------------------------------------------------

def test_e04_after_a_spoken_request(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.mouth.begin()
    b.voice.request_finished(True)
    b.nothing_for(0.5)
    b.mouth.end()
    took = b.let_time_pass(lambda: b.listening == "follow_up")
    assert 0.25 < took < 0.6 and b.mouth.chimes == 0
    b.hear(quiet(10), talk("and tomorrow", 6), quiet(11))
    wait_until(lambda: b.sent == ["and tomorrow"], 5)


def test_e04_nobody_answers(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.voice.request_finished(True)
    b.let_time_pass(lambda: b.listening == "follow_up")
    b.hear(quiet(76))
    assert b.listening == "" and b.mouth.said == [] and b.sent == []


def test_e04_a_television_is_not_answered_for_ever(bench: Callable[..., Bench]) -> None:
    """Every spoken reply opens a window, and what a television says in it is a request like any other. Each costs money."""
    b = bench()
    for call in (1, 2):
        b.hear(quiet(14), HEY, talk("open word", 6), quiet(11))
        wait_until(lambda: len(b.sent) == 6 * (call - 1) + 1, 5, "the request")
        for n in range(1, 6):
            b.voice.request_finished(True)
            b.let_time_pass(lambda: b.listening == "follow_up")
            b.hear(quiet(4), talk("and now the weather", 6), quiet(11))
            wait_until(lambda: len(b.sent) == 6 * (call - 1) + 1 + n, 5, "what the television says")
        b.voice.request_finished(True)
        b.nothing_for(0.8)
    assert b.windows == ["wake", *["follow_up"] * 5] * 2, "saying the name starts it anew"


def test_e04_words_that_are_not_understood_close_it(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.voice.request_finished(True)
    b.let_time_pass(lambda: b.listening == "follow_up")
    b.hear(talk("mumble", 8, -1.5), quiet(11))
    wait_until(lambda: b.listening == "", 5)
    assert b.mouth.said == [] and b.sent == []


def test_e04_no_window_after_a_typed_request(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.voice.request_finished(False)
    b.nothing_for(0.8)


def test_e04_no_window_while_something_else_goes_on(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.busy = True
    b.voice.request_finished(True)
    b.nothing_for(0.8)
    b.busy = False
    b.nothing_for(0.5)


def test_e04_no_window_while_a_card_is_open(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.open_card()
    b.voice.request_finished(True)
    b.nothing_for(0.8)


def test_e10_reminders_come_before_the_window(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.mouth.begin()
    b.voice.announce("A reminder: one.")
    b.voice.announce("A reminder: two.")
    b.voice.request_finished(True)
    b.nothing_for(0.4)
    assert b.mouth.said == []
    b.mouth.end()
    b.let_time_pass(lambda: b.listening == "follow_up")
    assert b.mouth.said == ["A reminder: one.", "A reminder: two."]


def test_e10_interrupting_one_reminder_keeps_the_others(bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch) -> None:
    b = bench()
    say = b.mouth.say

    def speak(text: str, english: str | None = None) -> None:
        say(text, english)
        b.mouth.begin(text)

    monkeypatch.setattr(b.mouth, "say", speak)
    b.voice.announce("A reminder: one.")
    b.voice.announce("A reminder: two.")
    wait_until(lambda: b.mouth.said, 5)
    b.nothing_for(0.4)
    assert b.mouth.said == ["A reminder: one."]
    b.mouth.hush()
    wait_until(lambda: b.mouth.said == ["A reminder: one.", "A reminder: two."], 5)


@pytest.mark.parametrize("what", ["busy", "speaking", "card", "window"])
def test_e10_a_reminder_waits_for_a_free_moment(bench: Callable[..., Bench], what: str) -> None:
    b = bench()
    if what == "busy":
        b.busy = True
    elif what == "speaking":
        b.mouth.begin()
    elif what == "card":
        b.open_card()
    else:
        open_window(b)
    b.voice.announce("A reminder: call the bank.")
    b.nothing_for(0.5)
    assert b.mouth.said == []
    if what == "busy":
        b.busy = False
    elif what == "speaking":
        b.mouth.end()
    elif what == "card":
        b.voice.card_closed()
    else:
        b.hear(quiet(76))
    b.let_time_pass(lambda: b.mouth.said)
    count = len(b.windows)
    b.nothing_for(0.6)
    assert b.mouth.said == ["A reminder: call the bank."] and len(b.windows) == count


def test_e10_a_reminder_with_the_mic_off(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.voice.set_mic(False)
    wait_until(lambda: b.mic == "off", 5)
    b.voice.announce("A reminder: call the bank.")
    wait_until(lambda: b.mouth.said == ["A reminder: call the bank."], 5)


# ---------------------------------------------------------------------------------------------------------------------
# Cards: 7.7
# ---------------------------------------------------------------------------------------------------------------------

def test_e07_the_window_opens_after_the_line(bench: Callable[..., Bench]) -> None:
    b = bench()
    card = Card("card-1", "read_clipboard", Level.ASK, "Read?", (), (), "Yes", "", "Shall I?")
    b.mouth.begin("Shall I?")
    b.voice.card_opened(card)
    b.nothing_for(0.6)
    b.mouth.end()
    assert 0.25 < b.let_time_pass(lambda: b.listening == "answer") < 0.6
    assert b.mouth.chimes == 0


YES = ("card-1", "yes")
NO = ("card-1", "no")


@pytest.mark.parametrize("words, frames, logprob, answers, stops, said", [
    ("yes", 4, -0.3, [YES], 0, []), ("yes", 4, -0.7, [YES], 0, []), ("yes", 4, -0.71, [], 0, [YES_OR_NO]), ("yes", 3, -0.3, [], 0, [YES_OR_NO]),
    ("yes", 2, -0.3, [], 0, [YES_OR_NO]), ("yes yes go ahead please", 9, -0.3, [YES], 0, []), ("okay boss", 5, -0.3, [YES], 0, []),
    ("no", 2, -0.3, [NO], 0, []), ("no", 4, -1.0, [NO], 0, []), ("yeah no", 5, -0.3, [NO], 0, []), ("yes but wait", 6, -0.3, [NO], 0, []),
    ("don't do it", 6, -0.3, [NO], 0, []), ("stop the music", 6, -0.3, [NO], 0, []), ("stop", 2, -0.3, [], 1, []), ("never mind", 4, -0.3, [], 1, []),
    ("yesterday", 5, -0.3, [], 0, [YES_OR_NO]), ("yes and also open chrome", 7, -0.3, [], 0, [YES_OR_NO]), ("i suppose so", 6, -0.3, [], 0, [YES_OR_NO]),
    ("thank you", 5, -0.3, [], 0, [YES_OR_NO]), ("yes", 6, -1.01, [], 0, [YES_OR_NO]), ("", 5, -0.3, [], 0, [YES_OR_NO]), ("hey jarvis", 6, -0.3, [], 0, []),
    ("jarvis yes", 6, -0.3, [YES], 0, []),
])
def test_e07_every_answer(bench: Callable[..., Bench], words: str, frames: int, logprob: float, answers: list[tuple[str, str]], stops: int, said: list[str]) -> None:
    b = bench()
    b.open_card()
    b.hear(quiet(5), talk(words, frames, logprob), quiet(11))
    wait_until(lambda: b.listening != "hearing" and b.parts.recorded, 5)
    if said:
        b.let_time_pass(lambda: b.windows == ["answer", "answer"] or b.listening == "answer")
    assert (b.answers, b.stops, b.mouth.said, b.sent) == (answers, stops, said, [])


def test_e07_one_speech_frame_is_a_click(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.open_card()
    b.hear(quiet(5), talk("yes", 1), quiet(11))
    assert b.parts.recorded == [] and b.listening == "answer"


def test_e07_unclear_twice(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.open_card()
    b.hear(talk("maybe", 5), quiet(11))
    wait_until(lambda: b.mouth.said == [YES_OR_NO], 5)
    b.let_time_pass(lambda: b.listening == "answer")
    b.hear(talk("maybe", 5), quiet(11))
    wait_until(lambda: b.listening == "" and len(b.parts.recorded) == 2, 5)
    b.nothing_for(0.6)
    assert b.mouth.said == [YES_OR_NO] and b.answers == []
    b.hear(HEY, quiet(7))
    assert b.listening == "answer"
    b.hear(talk("yes", 5), quiet(11))
    wait_until(lambda: b.answers == [YES], 5)


def test_e07_nobody_answers(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.open_card()
    b.hear(quiet(ANSWER - 2))
    assert b.listening == "answer"
    b.hear(quiet(3))
    assert b.listening == "" and b.answers == [] and b.mouth.said == []


def test_e07_the_tail_of_the_wake_word_never_agrees(bench: Callable[..., Bench]) -> None:
    """After a hit six frames are thrown away, because Whisper has taken what is left of "Hey Jarvis" for a yes."""
    b = bench()
    b.open_card()
    b.hear(quiet(ANSWER + 1))
    tail = [Frame(0.9, 0.0, "yes")] * 6
    numbers = b.hear(quiet(14), HEY, tail, quiet(1))
    assert b.mouth.chimes == 1 and b.listening == "answer" and ("hush",) in b.mouth.log
    b.hear(quiet(ANSWER + 1))
    assert b.answers == [] and b.listening == "" and all(numbers[-2] not in r for r in b.parts.recorded)


def test_e08_hey_jarvis_yes(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.open_card()
    b.hear(quiet(ANSWER + 1))
    numbers = b.hear(quiet(14), HEY, quiet(7))
    assert b.listening == "answer" and b.mouth.chimes == 1
    b.hear(talk("yes", 5), quiet(11))
    wait_until(lambda: b.parts.recorded and b.listening == "", 5)
    assert min(b.parts.recorded[0]) > numbers[14 + len(HEY) - 1] + 6
    assert (b.answers, b.mouth.said) == ([YES], [])


def test_e08_its_name_while_it_listens_already(bench: Callable[..., Bench]) -> None:
    """The window for the answer is open, and the owner says "Hey Jarvis" before the yes all the same."""
    b = bench()
    b.open_card()
    b.hear(quiet(5), talk("hey jarvis", 6), quiet(11))
    wait_until(lambda: b.parts.recorded and b.listening == "answer", 5)
    assert b.mouth.chimes == 1 and b.answers == []
    b.hear(quiet(3), talk("yes", 5), quiet(11))
    wait_until(lambda: b.answers == [YES], 5)
    assert b.mouth.said == [] and len(b.parts.recorded) == 2


@pytest.mark.parametrize("words", ["yes", "yes go ahead", "no"])
def test_e07_words_from_before_the_card_never_answer_it(bench: Callable[..., Bench], words: str) -> None:
    """The owner was still talking about something else when the card came."""
    b = bench()
    open_window(b)
    speech = talk(words, 8)
    b.hear(speech[:4])
    b.voice.card_opened(Card("card-1", "read_clipboard", Level.ASK, "Read?", (), (), "Yes", "", "Shall I?"))
    b.hear(speech[4:], quiet(11))
    wait_until(lambda: b.sent == [words], 5)
    assert b.answers == []


def test_e07_words_in_whisper_when_the_card_comes(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    b.parts.gate.clear()
    b.ear.push([*talk("yes", 6), *quiet(11)])
    wait_until(lambda: b.listening == "hearing", 5)
    b.voice.card_opened(Card("card-1", "read_clipboard", Level.ASK, "Read?", (), (), "Yes", "", "Shall I?"))
    b.parts.gate.set()
    wait_until(lambda: b.sent == ["yes"], 5)
    b.nothing_for(0.1)
    assert b.answers == []


def test_e07_a_yes_for_the_card_before(bench: Callable[..., Bench]) -> None:
    """The first card is closed by a click while the owner says yes to it. That yes mustn't reach the next one."""
    b = bench()
    b.open_card()
    b.parts.gate.clear()
    b.ear.push([*talk("yes", 6), *quiet(11)])
    wait_until(lambda: b.listening == "hearing", 5)
    b.voice.card_closed()
    b.voice.card_opened(Card("card-2", "run_powershell", Level.ASK, "Run?", (), (), "Yes", "", "Shall I?"))
    b.parts.gate.set()
    b.let_time_pass(lambda: b.listening == "answer")
    assert ("card-2", "yes") not in b.answers and b.sent == []


def test_e07_half_a_yes_for_the_card_before(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.open_card()
    b.hear(talk("yes", 5))
    b.voice.card_closed()
    b.mouth.begin("Shall I?")
    b.voice.card_opened(Card("card-2", "run_powershell", Level.ASK, "Run?", (), (), "Yes", "", "Shall I?"))
    b.hear(quiet(12))
    assert b.answers == [] and b.sent == []


def test_e07_the_window_ends_with_its_card(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.open_card()
    b.voice.card_closed()
    wait_until(lambda: b.listening == "", 5)
    b.hear(talk("yes", 6), quiet(11))
    assert b.answers == [] and b.sent == []


# ---------------------------------------------------------------------------------------------------------------------
# Stop, the buttons and missing parts: 7.9
# ---------------------------------------------------------------------------------------------------------------------

def test_stop_listening(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    b.hear(talk("open word", 5))
    b.voice.stop_listening()
    wait_until(lambda: b.listening == "", 5)
    b.hear(quiet(12))
    assert b.sent == [] and b.parts.recorded == []
    b.voice.request_finished(True)
    b.voice.stop_listening()
    b.nothing_for(0.8)


def test_e11_mic_off_during_a_window(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    b.hear(talk("open word", 5))
    b.voice.set_mic(False)
    wait_until(lambda: b.mic == "off" and b.ear.closed == 1, 1)
    assert b.listening == ""
    b.voice.set_mic(True)
    wait_until(lambda: b.mic == "on" and b.ear.opened == 2, 5)
    wait_until(lambda: b.ear.waiting, 5)
    b.hear(quiet(12))
    assert b.sent == [] and b.parts.recorded == [], "what was being recorded is thrown away"
    b.hear(HEY, talk("open word", 6), quiet(11))
    wait_until(lambda: b.sent == ["open word"], 5)


def test_a_locked_pc_hears_nothing(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    b.hear(talk("open word", 5))
    b.voice.is_locked = lambda: True
    wait_until(lambda: b.mic == "off" and b.ear.closed == 1, 3)
    assert b.listening == "" and b.sent == [], "what was being recorded is thrown away"
    time.sleep(1.5)
    assert b.ear.opened == 1, "it stays closed for as long as the PC is locked"
    b.voice.is_locked = lambda: False
    wait_until(lambda: b.mic == "on" and b.ear.opened == 2, 5)
    wait_until(lambda: b.ear.waiting, 5)
    b.hear(quiet(14), HEY, talk("open word", 6), quiet(11))
    wait_until(lambda: b.sent == ["open word"], 5)


def test_e11_mic_off_while_whisper_works(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    b.parts.gate.clear()
    b.ear.push([*talk("open word", 6), *quiet(11)])
    wait_until(lambda: b.listening == "hearing", 5)
    b.voice.set_mic(False)
    time.sleep(0.2)
    b.parts.gate.set()
    wait_until(lambda: b.mic == "off" and b.listening == "", 5)
    time.sleep(0.2)
    assert b.sent == []


def test_e19_with_the_voice_off_its_sentences_are_hints(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.mouth.on = False
    b.hear(quiet(14), HEY, quiet(3), talk("mumble", 7, -1.5), quiet(11))
    wait_until(lambda: b.events, 5)
    hints = [e["text"] for e in b.events if e["type"] == "hint"]
    assert hints == [SORRY]
    b.open_card()
    b.hear(talk("maybe", 6), quiet(11))
    b.let_time_pass(lambda: [e["text"] for e in b.events if e["type"] == "hint"] == [SORRY, YES_OR_NO])
    assert b.mouth.said == [] and b.answers == []


def test_e19_reminders_are_only_shown_with_the_voice_off(bench: Callable[..., Bench]) -> None:
    b = bench()
    b.mouth.on = False
    b.voice.announce("A reminder: call the bank.")
    b.nothing_for(0.5)
    assert b.mouth.said == [] and [e for e in b.events if e["type"] == "hint"] == []


MIC_MISSING = ("Jarvis can't use a microphone. Plug one in, or allow it under Settings, Privacy & security, Microphone, then try again. Typing works.")
MIC_DEAD = "The microphone has stopped working. Check that it's plugged in, then try again. Typing works."


def test_no_microphone(bench: Callable[..., Bench]) -> None:
    from jarvis.voice.devices import DeviceProblem
    b = bench(problem=DeviceProblem("no microphone"))
    wait_until(lambda: b.mic == "unavailable", 5)
    (notice,) = [e for e in b.events if e["type"] == "notice"]
    assert (notice["id"], notice["text"], notice["action"], notice["action_label"]) == ("mic", MIC_MISSING, "mic", "Try again")
    b.ear.problem = None
    b.voice.set_mic(True)
    wait_until(lambda: b.mic == "on" and [e["id"] for e in b.events if e["type"] == "notice_clear"] == ["mic"], 5)


def test_a_microphone_that_goes_silent(bench: Callable[..., Bench]) -> None:
    """No frame for three seconds: closed and opened once more, and given up after another three."""
    b = bench()
    began = time.monotonic()
    wait_until(lambda: b.ear.opened == 2, 5)
    assert 2.8 < time.monotonic() - began < 4 and b.ear.closed == 1
    wait_until(lambda: b.mic == "unavailable", 6)
    assert [e["text"] for e in b.events if e["type"] == "notice"] == [MIC_DEAD]


def test_a_microphone_that_is_pulled_out_while_it_listens(bench: Callable[..., Bench]) -> None:
    """The window ends with it. Otherwise nothing would be spoken any more."""
    from jarvis.voice.devices import DeviceProblem
    b = bench()
    open_window(b)
    b.ear.problem = DeviceProblem("gone")
    wait_until(lambda: b.mic == "unavailable", 8)
    assert b.listening == "" and not b.mouth.paused and not b.voice.was_called
    b.voice.announce("A reminder: call the bank.")
    wait_until(lambda: b.mouth.said == ["A reminder: call the bank."], 5)


def test_a_microphone_that_comes_back(bench: Callable[..., Bench]) -> None:
    b = bench()
    wait_until(lambda: b.ear.opened == 2, 5)
    b.hear(quiet(14), HEY, talk("open word", 6), quiet(11))
    wait_until(lambda: b.sent == ["open word"], 5)
    assert b.mic == "on" and [e for e in b.events if e["type"] == "notice"] == []


def test_a_whisper_that_breaks(bench: Callable[..., Bench]) -> None:
    """An exception in the voice thread is logged, and the loop goes on (2.2)."""
    b = bench()
    real = b.parts.whisper.transcribe

    def broken(*args: Any, **named: Any) -> Any:
        b.parts.whisper.transcribe = real
        raise RuntimeError("out of memory")

    b.parts.whisper.transcribe = broken
    b.hear(quiet(14), HEY, talk("open word", 6), quiet(11))
    wait_until(lambda: b.listening == "", 5)
    assert not b.mouth.paused
    b.hear(quiet(14), HEY, talk("open word", 6), quiet(11))
    wait_until(lambda: b.sent == ["open word"], 5)


def test_levels_from_the_microphone(bench: Callable[..., Bench]) -> None:
    """20 dB below full is level 15; the ends are held at 0 and 20; without a window there is none."""
    b = bench()
    b.hear([Frame(loud=3277)] * 5)
    assert [e for e in b.events if e["type"] == "level" and e["value"]] == []
    open_window(b)
    b.events.clear()
    for loud in (3277, 3277, 32767, 1036, 100, 0):
        b.hear([Frame(loud=loud)])
        time.sleep(0.09)
    assert [e["value"] for e in b.events if e["type"] == "level"] == [15, 20, 10, 0]
    b.hear([Frame(loud=3277)])
    time.sleep(0.09)
    b.hear(quiet(80))
    assert [e["value"] for e in b.events if e["type"] == "level"][-1] == 0


def test_at_most_15_levels_a_second(bench: Callable[..., Bench]) -> None:
    b = bench()
    open_window(b)
    b.events.clear()
    until = time.monotonic() + 2
    n = 0
    while time.monotonic() < until:
        n += 1
        b.hear([Frame(loud=3277 if n % 2 else 1036)])
        time.sleep(0.01)
        if n % 60 == 0 and b.listening == "":
            break
    assert len([e for e in b.events if e["type"] == "level"]) <= 32
