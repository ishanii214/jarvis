"""Devices that come and go: 7.9. A stand-in takes the place of the module `sounddevice`, so nothing here reaches the owner's own devices."""
from __future__ import annotations

import inspect
import sys
import threading
import time
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

import jarvis.voice.devices as devices
import jarvis.voice.engine as engine
from helpers import wait_until
from jarvis.voice.devices import DeviceProblem
from test_engine import MIC_DEAD, Bench, bench, quiet      # noqa: F401  (bench is a fixture)

FINE = SimpleNamespace(output_underflow=False, input_overflow=False)
SOUND = np.full(200, 1000, np.int16)


class Pc:
    """What Windows has, and what PortAudio knows of it: it lists the devices when it is started, and never again. A stream belongs to one of them."""

    class PortAudioError(Exception):
        pass

    def __init__(self, microphones: list[str], loudspeakers: list[str]) -> None:
        self.has = {"microphone": microphones, "loudspeaker": loudspeakers}
        self.open: list[Any] = []
        self.played: list[str] = []             # the device in which each piece of sound was heard
        self.starts, self.refuses, self.plays = 0, 0, True
        self._runs = True
        self._initialize()

    def _initialize(self) -> None:
        if self.refuses:
            self.refuses, self._runs = self.refuses - 1, False
            raise self.PortAudioError("Error initializing PortAudio")
        self._known, self._runs, self.starts = {kind: list(names) for kind, names in self.has.items()}, True, self.starts + 1

    def _terminate(self) -> None:
        if not self._runs:
            raise self.PortAudioError("PortAudio not initialized")
        assert self.open == [], "PortAudio ends what is still open, and whoever uses such a stream afterwards takes the program down"
        self._runs = False

    def _stream(self, kind: str, callback: Callable[..., None]) -> Any:
        if not self._runs or not self._known[kind]:
            raise self.PortAudioError("Error querying device -1")
        device = self._known[kind][0]
        stream = SimpleNamespace(kind=kind, device=device, latency=0.01, callback=callback, close=lambda: self.open.remove(stream) if stream in self.open else None)

        def start() -> None:
            if device not in self.has[kind]:
                raise self.PortAudioError("Error starting stream: Invalid device")
            self.open.append(stream)
            threading.Thread(target=self._serve, args=(stream,), daemon=True).start()

        stream.start = start
        return stream

    def _serve(self, stream: Any) -> None:
        while stream in self.open and stream.device in self.has[stream.kind]:
            if stream.kind == "microphone":
                stream.callback(np.full((1280, 1), 5, np.int16), 1280, SimpleNamespace(inputBufferAdcTime=0), FINE)
            elif self.plays:
                piece = np.zeros((512, 1), np.int16)
                stream.callback(piece, 512, SimpleNamespace(outputBufferDacTime=0), FINE)
                if piece.any():
                    self.played.append(stream.device)
            time.sleep(0.01)

    def InputStream(self, **given: Any) -> Any:
        return self._stream("microphone", given["callback"])

    def OutputStream(self, **given: Any) -> Any:
        return self._stream("loudspeaker", given["callback"])


def make(name: str) -> Any:
    """Feature 0b hands OwnVoice to both."""
    function, files = getattr(devices, name), SimpleNamespace(audio_in=None, audio_out=None)
    if "own_voice" in inspect.signature(function).parameters:
        from jarvis.voice.echo import OwnVoice
        return function(files, OwnVoice())
    return function(files)


@pytest.fixture
def pc(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., Pc]]:
    made: list[Pc] = []

    def plug(microphones: list[str], loudspeakers: list[str]) -> Pc:
        made.append(Pc(microphones, loudspeakers))
        monkeypatch.setitem(sys.modules, "sounddevice", made[-1])
        monkeypatch.setattr(devices, "_port_audio", devices._PortAudio())
        monkeypatch.setattr(devices, "SECONDS_BETWEEN_LISTS", 0.0, raising=False)
        return made[-1]

    yield plug
    assert [stream.kind for each in made for stream in each.open] == [], "a device is still open"


def hears(microphone: Any) -> bool:
    """Something comes from it now, not only what was waiting."""
    while microphone.read(0) is not None:
        pass
    return microphone.read(1) is not None


def test_headphones_are_plugged_in_while_jarvis_listens(pc: Callable[..., Pc]) -> None:
    """10.2 promises that Jarvis tries again with the next answer. PortAudio has to be started afresh for that, although the microphone is open."""
    p, microphone, loudspeaker = pc(["mic"], []), make("make_microphone"), make("make_loudspeaker")
    microphone.open()
    for _ in range(2):
        with pytest.raises(DeviceProblem):
            loudspeaker.write(SOUND)
        assert hears(microphone)
    p.has["loudspeaker"].append("headphones")
    loudspeaker.write(SOUND)
    loudspeaker.finish()
    assert "headphones" in p.played and hears(microphone)
    loudspeaker.close(), microphone.close()


def test_a_headset_goes_and_the_loudspeaker_is_left(pc: Callable[..., Pc]) -> None:
    """Not a sentence is lost, and nobody is told of a problem."""
    p, microphone, loudspeaker = pc(["mic"], ["headset"]), make("make_microphone"), make("make_loudspeaker")
    microphone.open()
    loudspeaker.write(SOUND), loudspeaker.finish(), loudspeaker.close()
    p.has["loudspeaker"][:] = ["loudspeaker"]
    loudspeaker.write(SOUND), loudspeaker.finish()
    assert set(p.played) == {"headset", "loudspeaker"} and hears(microphone)
    loudspeaker.close(), microphone.close()


def test_a_loudspeaker_that_takes_nothing_any_more(pc: Callable[..., Pc], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(devices, "STUCK_SECONDS", 0.2)
    p, microphone, loudspeaker = pc(["mic"], ["headset"]), make("make_microphone"), make("make_loudspeaker")
    microphone.open()
    p.plays = False
    with pytest.raises(DeviceProblem):
        loudspeaker.write(np.resize(SOUND, 9000))
    p.plays, p.has["loudspeaker"][:] = True, ["headset 2", "headset"]
    loudspeaker.write(SOUND), loudspeaker.finish()
    assert p.played[-1] == "headset 2", "the list was made again, because the one before may be wrong"
    loudspeaker.close(), microphone.close()


def test_portaudio_does_not_start_once(pc: Callable[..., Pc]) -> None:
    """The audio service of Windows may be starting again itself. One failure mustn't be the end of hearing and speaking."""
    p, microphone = pc([], ["loudspeaker"]), make("make_microphone")
    with pytest.raises(DeviceProblem):
        microphone.open()
    p.refuses = 1
    with pytest.raises(DeviceProblem):
        microphone.open()
    p.has["microphone"].append("mic")
    microphone.open()
    assert hears(microphone)
    microphone.close()


def test_the_microphone_is_listed_anew_every_time(pc: Callable[..., Pc]) -> None:
    """7.9: before trying again, PortAudio is started afresh. A microphone that fell silent hasn't failed for PortAudio."""
    p, microphone = pc(["headset"], ["loudspeaker"]), make("make_microphone")
    microphone.open()
    p.has["microphone"][:] = ["mic"]
    microphone.close()
    microphone.open()
    assert hears(microphone)
    microphone.close()


# ---------------------------------------------------------------------------------------------------------------------
# The engine
# ---------------------------------------------------------------------------------------------------------------------

def notices(b: Bench) -> list[tuple[str, str]]:
    return [(e["type"], e.get("text", "")) for e in b.events if e["type"] in ("notice", "notice_clear")]


def test_the_microphone_comes_back_by_itself(bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch) -> None:       # noqa: F811
    """A headset that connects again, or the first seconds after a night. The owner says "Hey Jarvis" without looking at the window."""
    monkeypatch.setattr(engine, "SILENT_MICROPHONE", 0.3)
    monkeypatch.setattr(engine, "FIRST_PAUSE", 0.1, raising=False)
    b = bench()
    b.ear.problem = DeviceProblem("gone")
    wait_until(lambda: b.mic == "unavailable", 5)
    tried = b.ear.opened
    wait_until(lambda: b.ear.opened >= tried + 3, 5, "three more tries")
    assert b.mic == "unavailable" and notices(b) == [("notice", MIC_DEAD)], "a try that fails says nothing"
    b.ear.problem = None
    b.ear.push(quiet(3))
    wait_until(lambda: b.mic == "on", 5)
    assert notices(b) == [("notice", MIC_DEAD), ("notice_clear", "")]


def test_a_microphone_that_opens_and_stays_silent(bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch) -> None:       # noqa: F811
    """The state in the window doesn't go back and forth, and nothing stays open."""
    monkeypatch.setattr(engine, "SILENT_MICROPHONE", 0.3)
    monkeypatch.setattr(engine, "FIRST_PAUSE", 0.1, raising=False)
    b = bench()
    wait_until(lambda: b.mic == "unavailable", 5)
    told, opened = len(b.states), b.ear.opened
    wait_until(lambda: b.ear.opened >= opened + 1, 5, "one more try")
    wait_until(lambda: b.ear.closed == b.ear.opened, 5, "what was tried is closed")
    assert b.mic == "unavailable" and len(b.states) == told and notices(b) == [("notice", MIC_DEAD)]


def test_nobody_looks_for_the_microphone_while_jarvis_speaks(bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch) -> None:       # noqa: F811
    """Listing the devices anew would put a gap into every sentence."""
    monkeypatch.setattr(engine, "SILENT_MICROPHONE", 0.3)
    monkeypatch.setattr(engine, "FIRST_PAUSE", 0.1, raising=False)
    b = bench()
    b.ear.problem = DeviceProblem("gone")
    wait_until(lambda: b.mic == "unavailable", 5)
    b.mouth.begin()
    time.sleep(0.3)
    opened = b.ear.opened
    time.sleep(1)
    assert b.ear.opened == opened
    b.mouth.end()
    wait_until(lambda: b.ear.opened > opened, 5, "a try after the sentence")


def test_a_microphone_that_is_switched_off_is_left_alone(bench: Callable[..., Bench], monkeypatch: pytest.MonkeyPatch) -> None:       # noqa: F811
    monkeypatch.setattr(engine, "SILENT_MICROPHONE", 0.3)
    monkeypatch.setattr(engine, "FIRST_PAUSE", 0.1, raising=False)
    b = bench()
    b.ear.problem = DeviceProblem("gone")
    wait_until(lambda: b.mic == "unavailable", 5)
    b.voice.set_mic(False)
    wait_until(lambda: b.mic == "off", 5)
    opened = b.ear.opened
    time.sleep(1)
    assert b.ear.opened == opened
