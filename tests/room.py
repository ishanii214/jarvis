"""A room for the checks of group P (docs/FEATURE-0B-INTERRUPT.md): the small loudspeaker of a laptop, its echo, and the owner in front of it.

`arrives()` says what the microphone hears of Jarvis's own voice. `Block` is what PortAudio takes in one go, and `through()` brings the blocks and the frames of
the microphone together as the two devices do, each with the times that they report, which are never quite right. A `SoundCard` does the same in real time, and takes
the place of the module `sounddevice`, so that nothing reaches the owner's own devices. In a real room the echo costs Jarvis no time, so there a process of its own
works it out."""
from __future__ import annotations

import ctypes
import threading
import time
import wave
from collections import deque
from collections.abc import Callable, Sequence
from ctypes import wintypes
from dataclasses import dataclass, replace
from functools import cache
from multiprocessing import get_context
from multiprocessing.connection import Connection
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
from scipy.signal import butter, fftconvolve, resample_poly, sosfilt

RECORDINGS = Path(__file__).parent / "recordings"
SPOKEN, HEARD, FRAME = 22_050, 16_000, 1280
OWNER = 1500.0                          # how loud the owner arrives
NOISE = 20.0                            # what the microphone itself adds
AHEAD = 0.15                            # so long before it is heard, the loudspeaker takes a block
CLOCK = 1000.0                          # what the clock of the PC says when a trial begins


def sound_of(file: Path) -> np.ndarray:
    with wave.open(str(file)) as opened:
        return np.frombuffer(opened.readframes(opened.getnframes()), np.int16)


@cache
def all_it_says() -> np.ndarray:
    """Two minutes of Jarvis's own voice: ordinary replies, one after the other, at 22,050 Hz."""
    return sound_of(RECORDINGS / "own-voice.wav")


def talk(start: float, seconds: float) -> np.ndarray:
    first = round(start * SPOKEN)
    sound = all_it_says()[first:first + round(seconds * SPOKEN)]
    assert len(sound) == round(seconds * SPOKEN), "the recording isn't that long"
    return sound


def level(sound: Any) -> float:
    return float(np.sqrt(np.mean(np.square(np.asarray(sound, float)))))


def loudness(sound: np.ndarray) -> float:
    """As level(), but without the pauses."""
    return level(sound[np.abs(sound) > 0.02 * np.abs(sound).max()])


@cache
def way(seconds: float, direct: float, seed: int) -> np.ndarray:
    """What a clap at one place sounds like at the other: 3 ms later, and then the echo, which is over after so many seconds."""
    count = round(seconds * HEARD)
    echo = np.random.default_rng(seed).normal(size=count) * np.exp(-6.9 * np.arange(count) / count)
    answer = np.concatenate([np.zeros(round(0.003 * HEARD)), echo / level(echo) / np.sqrt(count)])
    answer[round(0.003 * HEARD)] += direct
    return answer / np.sqrt(np.sum(answer**2))


@cache
def _small_loudspeaker() -> np.ndarray:
    return butter(2, [250, 6500], "bandpass", fs=HEARD, output="sos")


def _through_the_room(sound: np.ndarray, echo: float) -> np.ndarray:
    """A small loudspeaker has no deep and no very high tones, and distorts a little when it is loud."""
    small = sosfilt(_small_loudspeaker(), resample_poly(sound.astype(float), 320, 441) / 32768)
    return fftconvolve(np.tanh(2 * small) / 2, way(echo, 0.6, 1))[:len(small)]


@cache
def _usual(echo: float) -> float:
    return loudness(_through_the_room(all_it_says(), echo))


def arrives(sound: np.ndarray, *, louder: float = 8.0, echo: float = 0.35) -> np.ndarray:
    """What the microphone hears of what is played, at 16,000 Hz. louder: than the owner, in dB."""
    return _through_the_room(sound, echo) * OWNER * 10 ** (louder / 20) / _usual(echo)


def calls(file: Path) -> np.ndarray:
    """What the microphone hears of one of the recordings of an owner."""
    sound = fftconvolve(sound_of(file).astype(float), way(0.35, 0.9, 2))
    return sound * OWNER / loudness(sound)


def microphone(*parts: np.ndarray, seed: int = 3) -> np.ndarray:
    """All that it hears at the same time, and its own noise, cut to whole frames."""
    size = min(map(len, parts)) // FRAME * FRAME
    noise = np.random.default_rng(seed).normal(0, NOISE, size)
    return (sum(part[:size] for part in parts) + noise).clip(-32768, 32767).astype(np.int16)


@dataclass(frozen=True)
class Block:
    """at: when it is heard, in seconds from the beginning. wrong: by how much the loudspeaker is wrong about that. begins: the stream has been opened for it."""

    at: float
    samples: np.ndarray
    wrong: float = 0.0
    begins: bool = False


def blocks(sound: np.ndarray, at: float = 0.0, wrong: float = 0.0, *, then_quiet: float = 0.0, size: int = 512) -> list[Block]:
    """A stream that is opened, plays this, and goes on with silence for a while."""
    sound = np.concatenate([sound, np.zeros(round(then_quiet * SPOKEN), np.int16)])
    return [Block(at + first / SPOKEN, sound[first:first + size], wrong, first == 0) for first in range(0, len(sound), size)]


def later(given: Sequence[Block], seconds: float) -> list[Block]:
    return [replace(block, at=block.at + seconds) for block in given]


def through(voice: Any, heard: np.ndarray, played: Sequence[Block], *, clock: float = CLOCK, seed: int = 9, tells: bool = True,
            late: Callable[[float], float] = lambda t: 0.0) -> np.ndarray:
    """What comes out of the microphone's frames. The times of both devices jump about by 3 ms. late: how much later a callback comes at a time than it should."""
    jump = np.random.default_rng(seed)
    out, waiting = np.empty_like(heard), sorted(played, key=lambda block: block.at)
    for first in range(0, len(heard), FRAME):
        t = first / HEARD
        while waiting and waiting[0].at < t + AHEAD:
            block = waiting.pop(0)
            if block.begins and tells:
                voice.start_again()
            voice.played(block.samples, clock + block.at + block.wrong + jump.normal(0, 0.003) + late(t))
        out[first:first + FRAME] = voice.take_out(heard[first:first + FRAME], clock + t + jump.normal(0, 0.003) + late(t))
    return out


def left(out: np.ndarray, heard: np.ndarray, start: float, end: float) -> float:
    """The share of the amplitude that is left between two times."""
    part = slice(round(start * HEARD), round(end * HEARD))
    return level(out[part]) / level(heard[part])


def louder_frames(out: np.ndarray, heard: np.ndarray) -> list[int]:
    """The frames that are louder than they were, by more than rounding does."""
    return [n for n in range(len(heard) // FRAME) if level(out[n * FRAME:(n + 1) * FRAME]) > level(heard[n * FRAME:(n + 1) * FRAME]) + 1]


FINE = SimpleNamespace(input_underflow=False, input_overflow=False, output_underflow=False, output_overflow=False, priming_output=False)
LOST = SimpleNamespace(**{**vars(FINE), "output_underflow": True})


def _go_first() -> None:
    """The threads of a real sound card go before all others, too. While the owner is at the PC, tests may not, and Windows forgets the wish (limits.py)."""
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentThread.restype, kernel.SetThreadPriority.argtypes = wintypes.HANDLE, [wintypes.HANDLE, ctypes.c_int]
    kernel.SetThreadPriority(kernel.GetCurrentThread(), 15)


BEFORE, AFTER = 0.44, 0.02              # so much of the sound around a frame decides about it: the echo, and what resampling looks ahead


def _heard(played: deque[tuple[float, np.ndarray]], spoken: list[tuple[float, np.ndarray]], start: float, gain: float, echo: float) -> np.ndarray:
    """A frame of what has been played and what the owner has said. Both come with the times at which they begin."""
    first, size = start - BEFORE, round((BEFORE + FRAME / HEARD + AFTER) * SPOKEN)
    around = np.zeros(size)
    for at, samples in played:
        place = round((at - first) * SPOKEN)
        part = slice(max(place, 0), max(min(place + len(samples), size), 0))
        around[part] = samples[part.start - place:part.stop - place] if part.stop > part.start else around[part]
    until = round((BEFORE + FRAME / HEARD) * HEARD)
    heard = _through_the_room(around, echo)[until - FRAME:until] * gain
    for at, sound in spoken:
        place = round((start - at) * HEARD)
        if -FRAME < place < len(sound):
            piece = sound[max(place, 0):place + FRAME]
            heard[max(-place, 0):max(-place, 0) + len(piece)] += piece
    return heard


def _work_out(line: Connection, seed: int, gain: float, echo: float) -> None:
    """The process of `_Air`."""
    played: deque[tuple[float, np.ndarray]] = deque()
    spoken: list[tuple[float, np.ndarray]] = []
    noise, frames = np.random.default_rng(seed), 0
    _heard(played, spoken, 0.0, gain, echo)
    line.send("ready")
    while (order := line.recv())[0] != "leave":
        what, at, sound = order
        if what == "say":
            spoken.append((at, sound))
        elif what == "play":
            played.append((at, sound))
            while played[0][0] < at - 2:
                played.popleft()
        else:
            if frames % 12 == 0:
                _go_first()
            frames += 1
            line.send((_heard(played, spoken, at, gain, echo) + noise.normal(0, NOISE, FRAME)).clip(-32768, 32767).astype(np.int16))


class _Air:
    """What is between the loudspeaker, the owner and the microphone."""

    def __init__(self, seed: int, louder: float, echo: float) -> None:
        begin = get_context("spawn")
        self._line, others = begin.Pipe()
        self._telling = threading.Lock()
        self._process = begin.Process(target=_work_out, args=(others, seed, OWNER * 10 ** (louder / 20) / _usual(echo), echo), name="a room", daemon=True)
        self._process.start()
        others.close()
        assert self._line.poll(60) and self._line.recv() == "ready"

    def tell(self, what: str, at: float, sound: np.ndarray | None = None) -> None:
        with self._telling:
            self._line.send((what, at, sound))

    def hear(self, start: float) -> np.ndarray:
        """Only for the thread of the microphone."""
        self.tell("hear", start)
        return self._line.recv()

    def leave(self) -> None:
        self.tell("leave", 0.0)
        self._process.join(20)
        assert self._process.exitcode == 0


class _Stream:
    def __init__(self, card: SoundCard, callback: Callable[..., None]) -> None:
        self.latency = card.LATENCY
        self.in_use = threading.Lock()                                      # After stop(), nobody calls back any more.
        self._card, self._callback = card, callback

    def start(self) -> None:
        self._card._begin(self)

    def stop(self) -> None:
        self._card._end(self)

    abort = close = stop


class _Loudspeaker(_Stream):
    SIZE = 512

    def begin(self, now: float) -> None:
        """Every time it is opened, it is wrong about its times by another few milliseconds."""
        self.next, self._card.wrong = now + self.latency, self._card.random.uniform(-0.015, 0.015)

    def serve(self, now: float) -> None:
        status = FINE
        if self.next < now:                                                 # the PC was too busy, and the loudspeaker had nothing to play
            self.next, status = now, LOST
            self._card.lost += 1
        while self.next < now + self.latency:
            out = np.full((self.SIZE, 1), 12_345, np.int16)                 # PortAudio doesn't clear it beforehand
            says = self.next + self._card.wrong + self._card.random.normal(0, 0.003)
            self._callback(out, self.SIZE, SimpleNamespace(outputBufferDacTime=says), status)
            self._card._plays(self.next, out[:, 0].copy())
            self.next += self.SIZE / SPOKEN
            status = FINE


class _Microphone(_Stream):
    def begin(self, now: float) -> None:
        self.next: float = now
        self._frame: np.ndarray | None = None

    def serve(self, now: float) -> None:
        ends = self.next + FRAME / HEARD
        if self._frame is None and ends + AFTER <= self._card.settled_until():
            self._frame = self._card.air.hear(self.next)
        due = ends + self._card.LATER
        if self._frame is not None and due <= time.perf_counter():
            self._card.late += now > due + 0.04
            self._callback(self._frame[:, None], FRAME, SimpleNamespace(inputBufferAdcTime=0.0), FINE)
            self.next, self._frame = ends, None


class SoundCard:
    """One loudspeaker and one microphone in the same room, in real time. call() lets the owner say something."""

    LATENCY = 0.18                          # what PortAudio says about the loudspeaker of the owner's laptop
    LATER = 0.04                            # a frame comes so much later than it was spoken, and nobody says so

    class PortAudioError(Exception):
        pass

    def __init__(self, seed: int = 1, louder: float = 8.0, echo: float = 0.35) -> None:
        self.random = np.random.default_rng(seed)
        self.sound_since: float | None = None                               # when the loudspeaker has begun to play something
        self.wrong = 0.0                                                    # by how much it is wrong about its times since it was opened
        self.lost = 0                                                       # how many times it had nothing to play
        self.late = 0                                                       # how many frames of the microphone came later than they should
        self.air = _Air(seed, louder, echo)
        self._open: list[_Stream] = []
        self._using = threading.Lock()
        self._over = threading.Event()
        self._threads = [threading.Thread(target=self._run, args=(kind,), name=kind.__name__, daemon=True) for kind in (_Loudspeaker, _Microphone)]
        for thread in self._threads:
            thread.start()

    # What the program uses of `sounddevice`

    def InputStream(self, *, samplerate: int, blocksize: int, channels: int, dtype: str, callback: Callable[..., None]) -> _Stream:
        assert (samplerate, blocksize, channels, dtype) == (HEARD, FRAME, 1, "int16")
        return _Microphone(self, callback)

    def OutputStream(self, *, samplerate: int, channels: int, dtype: str, callback: Callable[..., None], **more: Any) -> _Stream:
        assert (samplerate, channels, dtype) == (SPOKEN, 1, "int16")
        return _Loudspeaker(self, callback)

    def query_devices(self, kind: str = "") -> dict[str, str]:
        return {"name": "a room"}

    def _terminate(self) -> None: ...

    def _initialize(self) -> None: ...

    # What a trial uses

    def is_open(self, kind: type[_Stream]) -> bool:
        with self._using:
            return any(isinstance(stream, kind) for stream in self._open)

    @property
    def loudspeaker_is_open(self) -> bool:
        return self.is_open(_Loudspeaker)

    @property
    def microphone_is_open(self) -> bool:
        return self.is_open(_Microphone)

    def call(self, sound: np.ndarray, at: float) -> None:
        """at: a time of time.perf_counter(), at least a quarter of a second ahead."""
        self.air.tell("say", at, sound)

    def leave(self) -> None:
        self._over.set()
        for thread in self._threads:
            thread.join()
        self.air.leave()
        assert self._open == [], "a device is still open"

    # What the streams use

    def settled_until(self) -> float:
        """Until then it is clear what is heard, because the loudspeaker gets its sound so long before."""
        with self._using:
            return min((stream.next for stream in self._open if isinstance(stream, _Loudspeaker)), default=time.perf_counter() + self.LATENCY)

    def _run(self, kind: type[_Stream]) -> None:
        turn = 0
        while not self._over.wait(0.005):
            if turn % 100 == 0:
                _go_first()
            turn += 1
            with self._using:
                streams = [stream for stream in self._open if isinstance(stream, kind)]
            for stream in streams:
                with stream.in_use:
                    if stream in self._open:
                        stream.serve(time.perf_counter())

    def _begin(self, stream: _Stream) -> None:
        with self._using:
            stream.begin(time.perf_counter())
            self._open.append(stream)

    def _end(self, stream: _Stream) -> None:
        with self._using:
            if stream in self._open:
                self._open.remove(stream)
                if isinstance(stream, _Loudspeaker):
                    self.sound_since = None
        with stream.in_use:
            pass

    def _plays(self, at: float, samples: np.ndarray) -> None:
        if samples.any() and self.sound_since is None:
            self.sound_since = at
        self.air.tell("play", at, samples)
