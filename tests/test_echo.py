"""Hearing "Hey Jarvis" while Jarvis talks (docs/FEATURE-0B-INTERRUPT.md): checks P1 to P5 and P8 to P10, and what the two devices tell OwnVoice.

The clock of these trials only exists in the numbers that are handed over, so a minute of talking takes a few seconds here."""
from __future__ import annotations

import sys
import threading
import time
import tracemalloc
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import numpy as np
import psutil
import pytest

import jarvis.voice.devices as devices
import jarvis.voice.echo as echo
from helpers import wait_until
from jarvis.voice.echo import EchoFilter, OwnVoice
from room import (CLOCK, FRAME, HEARD, NOISE, RECORDINGS, SPOKEN, Block, arrives, blocks, calls, later, left, level, louder_frames, microphone, talk, through)

FRAME_SECONDS = FRAME / HEARD
BLOCK = 256                                     # 16 ms, as in section 2
THIRD = 1 / 3
LEARNS = 5.0                                    # so long it takes until it knows a room for the first time, as in P5. Measured with nine texts


# ---------------------------------------------------------------------------------------------------------------------
# P1 to P5: a filter that learns the room, and the places of the two streams
# ---------------------------------------------------------------------------------------------------------------------

def test_p01_twenty_seconds_of_its_own_voice() -> None:
    from scipy.signal import resample_poly
    sound = talk(0, 20)
    heard = microphone(arrives(sound))
    played = resample_poly(sound.astype(float), 320, 441)[:len(heard)] / 32768
    learner = EchoFilter()
    out = np.concatenate([learner.subtract(played[n:n + BLOCK], heard[n:n + BLOCK] / 32768) for n in range(0, len(heard), BLOCK)]) * 32768
    assert left(out, heard, 10, 19.9) <= 0.2


def test_p02_headphones() -> None:
    """The owner's voice comes out as it went in. There is nothing to find, so nothing may be taken away."""
    files = [*sorted(RECORDINGS.glob("indian-*-1.0.wav"))[:4], *sorted(RECORDINGS.glob("hindi-*-1-*.wav"))[:3]]
    owner = np.zeros(30 * HEARD)
    for n, file in enumerate(files):
        call = calls(file)
        owner[(1 + 4 * n) * HEARD:][:len(call)] += call
    heard, voice = microphone(owner), OwnVoice()
    out = through(voice, heard, blocks(talk(0, 30)))
    assert (out == heard).all() and voice.summary()[2] is False


@pytest.mark.parametrize("late", [0, 60, 200, 450, 900, -100, -400])
def test_p03_times_that_are_wrong(late: int) -> None:
    """The sound is heard so many ms later than the loudspeaker says. The place is found at the first search, and it is the right one."""
    places = []
    for wrong in (0, late):
        sound, voice = talk(30, 5), OwnVoice()
        heard = microphone(np.concatenate([np.zeros(HEARD), arrives(sound)]))
        out = through(voice, heard, later(blocks(sound, wrong=-wrong / 1000), 1))
        changed = [n for n in range(len(heard) // FRAME) if (out[n * FRAME:][:FRAME] != heard[n * FRAME:][:FRAME]).any()]
        _, place, found = voice.summary()
        assert found and changed and changed[0] * FRAME_SECONDS <= 1 + max(wrong, 0) / 1000 + 1.3, f"first change in frame {changed[:1]}"
        assert left(out, heard, 4, 6) < THIRD
        places.append(place)
    assert abs(places[0] - places[1] - late) <= 1.5, f"{places}, which are given in whole ms"


def replies(count: int, seconds: float = 6.4, quiet: float = 2.4, *, wrong: float = 0.015, seed: int = 1) -> tuple[list[Block], np.ndarray, list[float]]:
    """Jarvis says something again and again. For each reply the loudspeaker is opened anew, and is wrong about its times by another few ms."""
    errors, played, heard, starts = np.random.default_rng(seed), [], [], []
    for n in range(count):
        sound = talk(35 + n * seconds, seconds)
        starts.append(n * (seconds + quiet))
        played += blocks(sound, starts[-1], errors.uniform(-wrong, wrong), then_quiet=1.5)
        heard += [arrives(sound), np.zeros(round(quiet * HEARD))]
    return played, microphone(np.concatenate(heard)), starts


def test_p04_six_replies() -> None:
    played, heard, starts = replies(6)
    voice, out, found = OwnVoice(), np.empty_like(heard), []
    out = through(voice, heard, played)
    for start in starts:
        rest = left(out, heard, start + 1.2, start + 6.3)
        found.append(round(rest, 2))
    # In the first reply it still learns the room: 0.27 to 0.45 with nine texts, and 0.14 to 0.22 in the later ones
    assert found[0] <= 0.5 and max(found[1:]) <= THIRD, f"the shares that are left: {found}"
    assert louder_frames(out, heard) == []


def test_p05_another_volume() -> None:
    """Windows turns the loudspeaker up and down, and Jarvis doesn't hear of it."""
    sound = talk(0, 30)
    t = np.arange(30 * HEARD) / HEARD
    heard = microphone(arrives(sound)[:len(t)] * np.where((t > 10) & (t < 20), 1.0, 0.3))
    out = through(OwnVoice(), heard, blocks(sound))
    for start in (5, 15, 25):
        assert left(out, heard, start, start + 4.9) <= THIRD, f"from second {start} on"
    assert louder_frames(out, heard) == []


# ---------------------------------------------------------------------------------------------------------------------
# P8: what happens to streams and clocks in a real PC
# ---------------------------------------------------------------------------------------------------------------------

def check(out: np.ndarray, heard: np.ndarray, ready: float, end: float) -> None:
    assert left(out, heard, ready, end) <= THIRD
    assert louder_frames(out, heard) == []


@pytest.mark.parametrize("tells", [True, False], ids=["an underflow", "without a word"])
def test_p08_31_ms_of_sound_are_lost(tells: bool) -> None:
    """In the middle of a reply the loudspeaker had nothing to play for 31 ms, so all that follows is heard later. Mostly PortAudio says so."""
    sound, cut = talk(0, 14), 7 * SPOKEN // 512 * 512
    gap = round(0.031 * SPOKEN)
    heard = microphone(arrives(np.concatenate([sound[:cut], np.zeros(gap, np.int16), sound[cut:]])))
    after = later(blocks(sound[cut:]), cut / SPOKEN + gap / SPOKEN)
    if not tells:
        after[0] = Block(after[0].at, after[0].samples)
    out = through(OwnVoice(), heard, blocks(sound[:cut]) + after)
    check(out, heard, LEARNS, 7)
    check(out, heard, 7 + 3, 14)


def test_p08_callbacks_that_come_late() -> None:
    """In every third second something else keeps the PC busy."""
    busy, sound = np.random.default_rng(5), talk(0, 20)
    heard = microphone(arrives(sound))
    out = through(OwnVoice(), heard, blocks(sound), late=lambda t: busy.uniform(0, 0.15) if int(t) % 3 == 0 else 0.0)
    check(out, heard, LEARNS, 19.9)


def test_p08_the_microphone_is_switched_off_and_on() -> None:
    sound, voice = talk(0, 24), OwnVoice()
    heard, played = microphone(arrives(sound)), blocks(sound)
    first, off, second = 8 * HEARD, 5 * HEARD, 13 * HEARD
    out = through(voice, heard[:first], [b for b in played if b.at < 8])
    check(out, heard[:first], LEARNS, 7.9)
    for block in played:                                                # the loudspeaker goes on meanwhile
        if 8 <= block.at < 13:
            voice.played(block.samples, CLOCK + block.at)
    voice.start_again()
    out = through(voice, heard[second:second + 10 * HEARD], later([b for b in played if b.at >= 13], -13), clock=CLOCK + 13.02)
    assert off + first == second
    check(out, heard[second:second + 10 * HEARD], 3, 9.9)


@pytest.mark.parametrize("jump", [3600.0, -600.0, 0.7, -0.7], ids=["asleep for an hour", "a clock that goes back", "a short sleep", "a little back"])
def test_p08_the_clock_jumps(jump: float) -> None:
    """The streams go on where they were, but with other times."""
    sound, voice = talk(0, 8), OwnVoice()
    heard = microphone(arrives(sound))
    for clock in (CLOCK, CLOCK + 8 + jump):
        out = through(voice, heard, blocks(sound)[1:])
        check(out, heard, LEARNS, 7.9)
        out = through(voice, heard, blocks(sound)[1:], clock=clock)
        check(out, heard, 3, 7.9)


def test_p08_all_at_once_on_two_threads() -> None:
    """Nothing breaks when the loudspeaker plays and begins anew at any moment, as PortAudio's own thread does."""
    voice, over, broken = OwnVoice(), threading.Event(), []

    def loudspeaker() -> None:
        sound, places = talk(0, 20), np.random.default_rng(7)
        n = 0
        try:
            while not over.is_set():
                if places.random() < 0.02:
                    voice.start_again()
                first = n * 512 % (len(sound) - 512)
                voice.played(sound[first:first + 512], CLOCK + n * 512 / SPOKEN)
                n += 1
                time.sleep(0.0005)
        except Exception as error:
            broken.append(error)

    thread = threading.Thread(target=loudspeaker)
    thread.start()
    heard = microphone(arrives(talk(0, 20)))
    try:
        for first in range(0, len(heard), FRAME):
            out = voice.take_out(heard[first:first + FRAME], CLOCK + first / HEARD)
            assert out.dtype == np.int16 and out.shape == (FRAME,)
        voice.summary()
    finally:
        over.set()
        thread.join()
    assert broken == []


# ---------------------------------------------------------------------------------------------------------------------
# P9 and P10: what it costs
# ---------------------------------------------------------------------------------------------------------------------

class Counted(EchoFilter):
    calls = 0

    def subtract(self, *args: Any) -> np.ndarray:
        Counted.calls += 1
        return super().subtract(*args)


def test_p09_nothing_is_played(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(echo, "EchoFilter", Counted)
    monkeypatch.setattr(Counted, "calls", 0)
    frames = microphone(np.zeros(20 * HEARD)).reshape(-1, FRAME)
    voice = OwnVoice()
    assert all(voice.take_out(frame, CLOCK + n * FRAME_SECONDS) is frame for n, frame in enumerate(frames[:100]))
    for n, frame in enumerate(frames[100:200], 100):
        t = CLOCK + n * FRAME_SECONDS
        for k in range(4):
            voice.played(np.zeros(441, np.int16), t + 0.1 + 0.02 * k)
        assert voice.take_out(frame, t) is frame, "silence isn't worth a look"
    assert Counted.calls == 0


def test_p09_after_the_last_sound(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(echo, "EchoFilter", Counted)
    voice, sound = OwnVoice(), talk(0, 6)
    heard = microphone(np.concatenate([arrives(sound), np.zeros(4 * HEARD)]))
    through(voice, heard, blocks(sound, then_quiet=2))
    assert voice.summary()[2] is True
    calls_before = Counted.calls
    frame = heard[-FRAME:]
    assert all(voice.take_out(frame, CLOCK + 10 + n * FRAME_SECONDS) is frame for n in range(50)) and Counted.calls == calls_before


def test_p10_time_and_memory() -> None:
    sound = talk(0, 20)
    heard, played = microphone(arrives(sound)), blocks(sound)
    tracemalloc.start()
    through(OwnVoice(), heard[:62 * FRAME], [b for b in played if b.at < 5])
    _, most = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert most < 10e6, f"{most / 1e6:.1f} MB"
    voice, before = OwnVoice(), time.thread_time()
    through(voice, heard, played)
    used = (time.thread_time() - before) / 20
    at_1_ghz = used * psutil.cpu_freq().current / 1000
    assert at_1_ghz < 0.2, f"{used:.0%} of a core at {psutil.cpu_freq().current:.0f} MHz"


def test_the_summary_for_the_log() -> None:
    """Section 5: by how much the voice was reduced at best, in dB; how far the streams are apart, in ms; whether the place was found. Then it begins again."""
    voice, sound = OwnVoice(), talk(0, 8)
    through(voice, microphone(arrives(sound)), blocks(sound))
    least, place, found = voice.summary()
    assert -40 < least <= -10 and found is True and isinstance(least, int) and isinstance(place, int)
    assert voice.summary() == (0, place, True)
    assert OwnVoice().summary()[0] == 0 and OwnVoice().summary()[2] is False


def test_what_is_played_is_copied() -> None:
    """PortAudio uses its piece of memory again as soon as the callback is over."""
    sound = talk(0, 6)
    heard, outs = microphone(arrives(sound)), []
    for spoils in (False, True):
        voice, out = OwnVoice(), []
        for n in range(0, len(heard), FRAME):
            t = n / HEARD
            for k in range(4):
                first = round((t + 0.02 * k) * SPOKEN)
                piece = np.resize(sound[first:first + 441], 441).copy()
                voice.played(piece, CLOCK + first / SPOKEN)
                if spoils:
                    piece[:] = 32767
            out.append(voice.take_out(heard[n:n + FRAME], CLOCK + t))
        outs.append(np.concatenate(out))
    assert (outs[0] == outs[1]).all()


# ---------------------------------------------------------------------------------------------------------------------
# Section 3: the two devices
# ---------------------------------------------------------------------------------------------------------------------

class Told:
    """In place of OwnVoice: writes down what the devices tell it, and on which thread."""

    def __init__(self) -> None:
        self.sound: list[tuple[np.ndarray, float]] = []
        self.frames: list[tuple[np.ndarray, float, str]] = []
        self.beginnings = 0

    def start_again(self) -> None:
        self.beginnings += 1

    def played(self, samples: np.ndarray, when: float) -> None:
        self.sound.append((samples.copy(), when))

    def take_out(self, frame: np.ndarray, when: float) -> np.ndarray:
        self.frames.append((frame, when, threading.current_thread().name))
        return frame // 2


class Card:
    """In place of the module `sounddevice`, so that nothing of this reaches the owner's devices. The test calls the callbacks itself."""

    class PortAudioError(Exception):
        pass

    def __init__(self) -> None:
        self.open: list[Any] = []

    def _stream(self, kind: str, given: dict[str, Any]) -> Any:
        stream = SimpleNamespace(kind=kind, latency=0.1, callback=given["callback"], start=lambda: self.open.append(stream), close=lambda: self.open.remove(stream),
                                 stop=lambda: None, abort=lambda: None)
        return stream

    def InputStream(self, **given: Any) -> Any:
        return self._stream("microphone", given)

    def OutputStream(self, **given: Any) -> Any:
        return self._stream("loudspeaker", given)

    def query_devices(self, kind: str = "") -> dict[str, str]:
        return {"name": "a stand-in"}

    def _terminate(self) -> None: ...

    def _initialize(self) -> None: ...

    def stream(self, kind: str) -> Any:
        (found,) = [stream for stream in self.open if stream.kind == kind]
        return found


@pytest.fixture
def card(monkeypatch: pytest.MonkeyPatch) -> Iterator[Card]:
    card = Card()
    monkeypatch.setitem(sys.modules, "sounddevice", card)
    yield card
    assert card.open == [], "a device is still open"


QUIET_PC = SimpleNamespace(audio_in=None, audio_out=None)
FINE = SimpleNamespace(output_underflow=False, input_overflow=False)


def test_the_loudspeaker_tells_what_it_plays(card: Card) -> None:
    told = Told()
    loudspeaker = devices.make_loudspeaker(QUIET_PC, told)
    assert told.beginnings == 0 and card.open == []
    sound = np.arange(1, 1001, dtype=np.int16)
    writing = threading.Thread(target=loudspeaker.write, args=(sound,))
    writing.start()
    wait_until(lambda: card.open, 5, "the stream")
    writing.join(5)
    stream = card.stream("loudspeaker")
    assert told.beginnings == 1
    memory = np.empty((512, 1), np.int16)
    for dac in (77.25, 0):
        before = time.perf_counter()
        stream.callback(memory, 512, SimpleNamespace(outputBufferDacTime=dac), FINE)
        samples, when = told.sound[-1]
        assert (samples == memory[:, 0]).all() and samples.dtype == np.int16
        assert when == dac if dac else before <= when <= time.perf_counter()
    assert (np.concatenate([samples for samples, _ in told.sound]) == np.concatenate([sound, np.zeros(24, np.int16)])).all()
    stream.callback(memory, 512, SimpleNamespace(outputBufferDacTime=78.0), FINE)
    assert len(told.sound) == 3 and not told.sound[-1][0].any(), "silence is told as well"
    assert told.beginnings == 1
    stream.callback(memory, 512, SimpleNamespace(outputBufferDacTime=78.0), SimpleNamespace(output_underflow=True, input_overflow=False))
    assert told.beginnings == 2 and len(told.sound) == 4
    loudspeaker.close()


def test_the_microphone_gives_what_is_left(card: Card) -> None:
    told = Told()
    microphone = devices.make_microphone(QUIET_PC, told)
    for opened in (1, 2):
        microphone.open()
        assert told.beginnings == opened
        frame = np.full((FRAME, 1), 1000 * opened, np.int16)
        before = time.perf_counter()
        card.stream("microphone").callback(frame, FRAME, SimpleNamespace(inputBufferAdcTime=0), FINE)
        after = time.perf_counter()
        frame[:] = 5
        assert len(told.frames) == opened - 1, "the filter must never hold up PortAudio's thread"
        time.sleep(0.05)
        answers: list[Any] = []
        reader = threading.Thread(target=lambda: answers.append(microphone.read(1)), name="the reader")
        reader.start()
        reader.join(5)
        given, when, thread = told.frames[-1]
        assert (given == 1000 * opened).all() and (answers[0] == 500 * opened).all() and thread == "the reader"
        assert before - FRAME_SECONDS <= when <= after - FRAME_SECONDS, "the time at which the first sample was spoken"
        assert microphone.read(0) is None and len(told.frames) == opened
        microphone.close()
    microphone.open()
    now = told.beginnings
    card.stream("microphone").callback(np.zeros((FRAME, 1), np.int16), FRAME, SimpleNamespace(inputBufferAdcTime=0), SimpleNamespace(output_underflow=False, input_overflow=True))
    assert told.beginnings == now + 1
    microphone.close()


def test_the_loudspeaker_is_opened_again(card: Card, monkeypatch: pytest.MonkeyPatch) -> None:
    """After a pause it is let go. The next stream is apart from the microphone by another few milliseconds."""
    monkeypatch.setattr(devices, "IDLE_SECONDS", 0.05)
    told = Told()
    loudspeaker = devices.make_loudspeaker(QUIET_PC, told)
    for opened in (1, 2):
        loudspeaker.write(np.ones(100, np.int16))
        card.stream("loudspeaker").callback(np.empty((512, 1), np.int16), 512, SimpleNamespace(outputBufferDacTime=5.0), FINE)
        loudspeaker.finish()
        assert told.beginnings == opened
        wait_until(lambda: card.open == [], 5, "a closed loudspeaker")
    loudspeaker.close()


def test_the_files_of_a_trial_run_have_nothing_to_do_with_it(tmp_path: Any) -> None:
    told, files = Told(), SimpleNamespace(audio_in=tmp_path / "in.wav", audio_out=tmp_path / "out.wav")
    microphone, loudspeaker = devices.make_microphone(files, told), devices.make_loudspeaker(files, told)
    microphone.open()
    loudspeaker.write(np.full(2000, 500, np.int16))
    assert microphone.read(2) is not None
    microphone.close(), loudspeaker.close()
    assert (told.beginnings, told.sound, told.frames) == (0, [], [])


def test_the_noise_of_these_trials() -> None:
    """The room is what the feature says: Jarvis arrives 8 dB louder than the owner, and both stand far above the noise."""
    from room import OWNER, loudness
    assert loudness(arrives(talk(0, 60))) / OWNER == pytest.approx(10 ** (8 / 20), rel=0.1)
    assert level(microphone(np.zeros(HEARD))) == pytest.approx(NOISE, rel=0.1)
