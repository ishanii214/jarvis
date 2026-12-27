"""The microphone and the loudspeaker, and the wav files that take their place in a trial run."""

from __future__ import annotations

import contextlib
import os
import threading
import time
import wave
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Protocol

import numpy as np

from jarvis import log

if TYPE_CHECKING:
    from pathlib import Path

    from jarvis.paths import Environment
    from jarvis.voice.echo import OwnVoice

HEARD_RATE = 16_000
FRAME = 1280
FRAME_SECONDS = FRAME / HEARD_RATE
MOST_FRAMES = 100

SPOKEN_RATE = 22_050
MOST_BUFFERED = 0.2
# How long the loudspeaker may take nothing from the buffer before it counts as gone.
STUCK_SECONDS = 3.0
# Listing the devices afresh interrupts what is open, so it isn't done for every sentence of an answer.
SECONDS_BETWEEN_LISTS = 5.0
# Opening the loudspeaker takes up to a fifth of a second, which Claude's answer mustn't have to wait for once more.
IDLE_SECONDS = 15.0
# So short that a file stops as quickly as a loudspeaker.
PIECE = SPOKEN_RATE // 50

NO_MICROPHONE = (
    "Jarvis can't use a microphone. Plug one in, or allow it under Settings, Privacy & security, Microphone, then try "
    "again. Typing works."
)
NO_LOUDSPEAKER = (
    "Jarvis can't play sound, so answers appear on screen only. Check the sound output in Windows. Jarvis tries again "
    "with the next answer."
)


class DeviceProblem(Exception):
    """A device can't be used. The message is ready for the owner."""


class Microphone(Protocol):
    @property
    def stored(self) -> int:
        """How many frames have come that nobody has taken yet."""

    def open(self) -> None:
        """Raises DeviceProblem."""

    def read(self, seconds: float) -> np.ndarray | None:
        """The next frame of 1280 samples, or None when none comes in time."""

    def close(self) -> None: ...


class Loudspeaker(Protocol):
    delay: float
    """Seconds between writing a sample and hearing it."""

    def prepare(self) -> None:
        """Opens itself for what will soon be written. Raises DeviceProblem."""

    def write(self, samples: np.ndarray) -> None:
        """Plays samples of 22,050 Hz, and takes about as long as they last. Opens itself. Raises DeviceProblem."""

    def finish(self) -> None:
        """Returns when everything that was written has been heard."""

    def abort(self) -> None:
        """Silence at once. Any thread may call this."""

    def close(self) -> None: ...


def make_microphone(env: Environment, own_voice: OwnVoice) -> Microphone:
    """own_voice: the same one as for the loudspeaker."""
    return FileMicrophone(env.audio_in) if env.audio_in else DeviceMicrophone(own_voice)


def default_device(kind: Literal["input", "output"]) -> str:
    """The name of the device that Windows uses, or "" without one. This only asks. It opens nothing."""
    import sounddevice

    try:
        return str(sounddevice.query_devices(kind=kind)["name"])
    except (ValueError, sounddevice.PortAudioError):
        return ""


def make_loudspeaker(env: Environment, own_voice: OwnVoice) -> Loudspeaker:
    return FileLoudspeaker(env.audio_out) if env.audio_out else DeviceLoudspeaker(own_voice)


class _Frames[Frame]:
    """What the microphone has heard. When nobody takes the frames, the oldest ones go."""

    def __init__(self) -> None:
        self._frames: deque[Frame] = deque(maxlen=MOST_FRAMES)
        self._arrived = threading.Condition()

    def put(self, frame: Frame) -> None:
        with self._arrived:
            self._frames.append(frame)
            self._arrived.notify()

    def get(self, seconds: float) -> Frame | None:
        with self._arrived:
            if self._arrived.wait_for(lambda: self._frames, seconds):
                return self._frames.popleft()
        return None

    def clear(self) -> None:
        with self._arrived:
            self._frames.clear()

    def __len__(self) -> int:
        return len(self._frames)


@dataclass(eq=False)
class _Stream:
    """One that is in use. PortAudio's own is another one after PortAudio has been started afresh, or none."""

    make: Callable[[Any], Any]
    own: Any = None

    def start(self, sounddevice: Any) -> None:
        stream = self.make(sounddevice)
        try:
            stream.start()
        except Exception:
            stream.close()
            raise
        self.own = stream

    def close(self) -> None:
        stream, self.own = self.own, None
        if stream:
            stream.close()

    @property
    def latency(self) -> float:
        # Read once, because another thread may be listing the devices.
        stream = self.own
        return stream.latency if stream else 0.0


class _PortAudio:
    """Opens and closes streams, one at a time.

    PortAudio lists the devices only when it starts, so it is started afresh when one of them has failed, and before the
    microphone is opened. All streams end with that. The others are opened again.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._streams: list[_Stream] = []
        self._listed_at = float("-inf")
        self._is_doubtful = False
        self._has_failed = False

    def open(self, make: Callable[[Any], Any], problem: str, afresh: bool = False) -> _Stream:
        """afresh: list the devices first, if that disturbs nobody."""
        stream = _Stream(make)
        with self._lock:
            try:
                import sounddevice

                if self._is_doubtful or (afresh and not self._streams):
                    self._list_devices(sounddevice)
                try:
                    stream.start(sounddevice)
                except Exception:
                    if time.monotonic() - self._listed_at < SECONDS_BETWEEN_LISTS:
                        raise
                    self._list_devices(sounddevice)
                    stream.start(sounddevice)
            except Exception as error:
                if not self._has_failed:
                    log.error("sound")
                self._has_failed = True
                raise DeviceProblem(problem) from error
            self._has_failed = False
            self._streams.append(stream)
            return stream

    def close(self, stream: _Stream) -> None:
        with self._lock:
            self._streams.remove(stream)
            stream.close()

    def doubt(self) -> None:
        """A device was opened and then did nothing."""
        self._is_doubtful = True

    def _list_devices(self, sounddevice: Any) -> None:
        for stream in self._streams:
            with contextlib.suppress(Exception):
                stream.close()
        # It isn't running if the last start has failed.
        with contextlib.suppress(Exception):
            sounddevice._terminate()
        sounddevice._initialize()
        self._listed_at, self._is_doubtful = time.monotonic(), False
        for stream in self._streams:
            # Whoever uses one that doesn't come back finds out, because nothing arrives or leaves any more.
            with contextlib.suppress(Exception):
                stream.start(sounddevice)


_port_audio = _PortAudio()


class DeviceMicrophone:
    """Hands out what it hears without Jarvis's own voice."""

    def __init__(self, own_voice: OwnVoice) -> None:
        self._own_voice = own_voice
        # Each frame with the time at which it was spoken
        self._frames: _Frames[tuple[np.ndarray, float]] = _Frames()
        self._stream: Any = None

    @property
    def stored(self) -> int:
        return len(self._frames)

    def open(self) -> None:
        self._frames.clear()
        self._stream = _port_audio.open(
            lambda sounddevice: sounddevice.InputStream(
                samplerate=HEARD_RATE, blocksize=FRAME, channels=1, dtype="int16", callback=self._take
            ),
            NO_MICROPHONE,
            afresh=True,
        )
        self._own_voice.start_again()

    def read(self, seconds: float) -> np.ndarray | None:
        taken = self._frames.get(seconds)
        return self._own_voice.take_out(*taken) if taken else None

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream:
            _port_audio.close(stream)
        self._frames.clear()

    def _take(self, samples: np.ndarray, count: int, when: Any, status: Any) -> None:
        """Runs on PortAudio's own thread, which mustn't be held up."""
        if status.input_overflow:
            self._own_voice.start_again()
        # PortAudio doesn't say when that was, if a stream only records.
        self._frames.put((samples[:, 0].copy(), time.perf_counter() - FRAME_SECONDS))


class DeviceLoudspeaker:
    """A stream that asks for samples when it needs them, and gets silence when there are none.

    It is let go a while after the last sound, also when that has been cut off.
    """

    def __init__(self, own_voice: OwnVoice) -> None:
        self._own_voice = own_voice
        self.delay = MOST_BUFFERED
        self._stream: Any = None
        self._stream_lock = threading.Lock()
        self._closing: threading.Timer | None = None
        self._last_sound = 0.0
        self._buffer = np.zeros(0, np.int16)
        self._changed = threading.Condition()
        self._aborts = 0

    def prepare(self) -> None:
        with self._stream_lock:
            self._last_sound = time.monotonic()
            if not self._stream:
                self._open()

    def write(self, samples: np.ndarray) -> None:
        self.prepare()
        with self._changed:
            aborts = self._aborts
            self._buffer = np.concatenate([self._buffer, samples])
            in_time = self._wait_until_left(round(MOST_BUFFERED * SPOKEN_RATE), aborts)
        self._check(in_time)

    def finish(self) -> None:
        stream = self._stream
        with self._changed:
            aborts = self._aborts
            in_time = self._wait_until_left(0, aborts)
            if in_time and stream:
                # The last samples are still on their way through Windows.
                self._changed.wait_for(lambda: self._aborts != aborts, stream.latency)
        self._check(in_time)

    def abort(self) -> None:
        with self._changed:
            self._aborts += 1
            self._buffer = self._buffer[:0]
            self._changed.notify_all()

    def close(self) -> None:
        self.abort()
        with self._stream_lock:
            self._close_now()

    def _open(self) -> None:
        self._stream = _port_audio.open(
            lambda sounddevice: sounddevice.OutputStream(
                samplerate=SPOKEN_RATE, channels=1, dtype="int16", callback=self._fill
            ),
            NO_LOUDSPEAKER,
        )
        self.delay = MOST_BUFFERED + self._stream.latency
        self._close_later(IDLE_SECONDS)
        self._own_voice.start_again()

    def _fill(self, out: np.ndarray, count: int, when: Any, status: Any) -> None:
        """Runs on PortAudio's own thread, which mustn't be held up."""
        with self._changed:
            piece, self._buffer = self._buffer[:count], self._buffer[count:]
            if len(piece):
                self._last_sound = time.monotonic()
            self._changed.notify_all()
        out[: len(piece), 0] = piece
        out[len(piece) :, 0] = 0
        if status.output_underflow:
            self._own_voice.start_again()
        self._own_voice.played(out[:, 0], when.outputBufferDacTime or time.perf_counter())

    def _wait_until_left(self, samples: int, aborts: int) -> bool:
        """Waits until so many samples or fewer are left, or until abort(). False: the loudspeaker takes none any more."""
        while len(self._buffer) > samples and self._aborts == aborts:
            before = len(self._buffer)
            if not self._changed.wait_for(lambda: len(self._buffer) != before, STUCK_SECONDS):
                return False
        return True

    def _check(self, in_time: bool) -> None:
        if not in_time:
            self.close()
            _port_audio.doubt()
            raise DeviceProblem(NO_LOUDSPEAKER)

    def _close_later(self, seconds: float) -> None:
        self._closing = threading.Timer(seconds, self._close_if_idle)
        self._closing.daemon = True
        self._closing.start()

    def _close_if_idle(self) -> None:
        with self._stream_lock:
            if self._closing is not threading.current_thread():
                return
            left = self._last_sound + self._stream.latency + IDLE_SECONDS - time.monotonic()
            if left > 0 or len(self._buffer):
                self._close_later(left if left > 0 else IDLE_SECONDS)
            else:
                self._close_now()

    def _close_now(self) -> None:
        if self._closing:
            self._closing.cancel()
        self._closing = None
        stream, self._stream = self._stream, None
        if stream:
            _port_audio.close(stream)


class FileMicrophone:
    """Plays a wav file as if it were spoken now, and again whenever the file is replaced. Otherwise it is quiet."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._frames: _Frames[np.ndarray] = _Frames()
        self._closed = threading.Event()
        self._sound = np.zeros(0, np.int16)
        self._version = 0

    @property
    def stored(self) -> int:
        return len(self._frames)

    def open(self) -> None:
        self._version = self._current_version()
        try:
            self._sound = self._read() if self._version else np.zeros(0, np.int16)
        except (OSError, EOFError, wave.Error, ValueError) as error:
            log.error("sound")
            raise DeviceProblem(NO_MICROPHONE) from error
        self._closed = threading.Event()
        threading.Thread(target=self._play, args=(self._closed,), name="microphone-file", daemon=True).start()

    def read(self, seconds: float) -> np.ndarray | None:
        return self._frames.get(seconds)

    def close(self) -> None:
        self._closed.set()
        self._frames.clear()

    def _play(self, closed: threading.Event) -> None:
        due = time.monotonic()
        while not closed.wait(max(0.0, due - time.monotonic())):
            self._look_for_new_file()
            frame, self._sound = self._sound[:FRAME], self._sound[FRAME:]
            self._frames.put(np.pad(frame, (0, FRAME - len(frame))))
            due += FRAME_SECONDS

    def _look_for_new_file(self) -> None:
        version = self._current_version()
        if version in (0, self._version):
            return
        try:
            self._sound = self._read()
        except (OSError, EOFError, wave.Error, ValueError):
            # It may still be in the middle of being written.
            return
        self._version = version

    def _current_version(self) -> int:
        try:
            return os.stat(self._path).st_mtime_ns
        except OSError:
            return 0

    def _read(self) -> np.ndarray:
        with wave.open(str(self._path), "rb") as file:
            if (file.getnchannels(), file.getsampwidth(), file.getframerate()) != (1, 2, HEARD_RATE):
                raise ValueError("the file has to be mono, 16 bit and 16,000 Hz")
            return np.frombuffer(file.readframes(file.getnframes()), np.int16)


class FileLoudspeaker:
    """Writes a wav file while the sound would be playing. Silence takes its time but isn't written."""

    delay = 0.0

    def __init__(self, path: Path) -> None:
        self._path = path
        self._file: Any = None
        self._wave: wave.Wave_write | None = None
        self._aborts = 0
        self._due = 0.0

    def prepare(self) -> None:
        """The file begins with the first sound."""

    def write(self, samples: np.ndarray) -> None:
        aborts = self._aborts
        if not self._wave:
            self._open()
        for start in range(0, len(samples), PIECE):
            if self._aborts != aborts:
                return
            piece = samples[start : start + PIECE]
            if piece.any():
                self._wave.writeframes(piece.tobytes())
                # Without this, whoever reads the file meanwhile sees none of it.
                self._file.flush()
            self._due = max(self._due, time.monotonic()) + len(piece) / SPOKEN_RATE
            time.sleep(max(0.0, self._due - time.monotonic()))

    def finish(self) -> None:
        """What is written has been heard, because writing takes as long as playing."""

    def abort(self) -> None:
        self._aborts += 1

    def close(self) -> None:
        self.abort()
        if self._wave:
            self._wave.close()
            self._file.close()
        self._wave = None

    def _open(self) -> None:
        try:
            self._file = open(self._path, "wb")
        except OSError as error:
            raise DeviceProblem(NO_LOUDSPEAKER) from error
        self._wave = wave.open(self._file, "wb")
        self._wave.setparams((1, 2, SPOKEN_RATE, 0, "NONE", ""))
