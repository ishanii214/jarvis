"""P6 and P7 of docs/FEATURE-0B-INTERRUPT.md: Jarvis talks in a room and hears itself there, and the owner calls it meanwhile.

The app is the real one, with the two device classes, the engine, the wake word model and Whisper. In place of the module `sounddevice` stands a room (room.py) that
plays and records in real time, so nothing of this reaches the owner's devices. What Jarvis says comes from a recording, because Piper never says a sentence the
same way twice."""
from __future__ import annotations

import re
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

import room
from fake_claude import FakeClaude
from helpers import wait_until
from jarvis.app import App
from room import HEARD, RECORDINGS, SoundCard
from running import Jarvis
from test_engine import SORRY

pytestmark = [pytest.mark.voice, pytest.mark.minutes(12)]

MODELS = Path(__file__).parent.parent / "models"
ENGLISH = [f"other-{voice}-1-1.0" for voice in (4, 10, 19, 23, 57, 60)] + ["indian-p248-1-1.0", "indian-p376-1-1.0"]
HINDI = [f"hindi-{voice}-{sentence}-1.0" for voice in ("pratham", "priyamvada", "rohan") for sentence in (1, 2)]
STOPS = [f"stop-{voice}" for voice in (4, 10, 19, 23, 57, 60, 64, 69, 76, 81, 88)]
SAYS = "say " + " ".join(f"This is the {number} thing to know." for number in ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
                                                                                 "eleventh", "twelfth", "thirteenth", "fourteenth", "last"))         # 47 s, as Recorded says it


class Recorded:
    """Speaks in place of Piper: for every sentence the next three seconds of the recording."""

    SECONDS, ALL = 3.0, 105.0

    def __init__(self) -> None:
        self._at = 0.0
        self.texts: list[str] = []

    def phonemize(self, text: str) -> list[list[str]]:
        self.texts.append(text)
        return [list(text)]

    def synthesize(self, text: str, **options: Any) -> list[SimpleNamespace]:
        sound = room.talk(self._at, self.SECONDS)
        self._at = (self._at + self.SECONDS) % self.ALL
        return [SimpleNamespace(audio_int16_bytes=sound.tobytes())]


@pytest.fixture(scope="module")
def whisper() -> Any:
    from jarvis.voice.models import load_whisper
    return load_whisper(MODELS / "whisper-base.en")


class AtHome:
    """Jarvis and its owner in this room."""

    def __init__(self, j: Jarvis, card: SoundCard, voice: Recorded, stops: list[float]) -> None:
        self.j, self.card, self.voice, self.stops = j, card, voice, stops
        self.false: list[str] = []
        self.wrong: list[float] = []        # by how much the loudspeaker was wrong about its times in every reply
        self._chance = np.random.default_rng(14)
        self._ahead = time.monotonic() - time.perf_counter()

    def listens(self, since: int) -> float | None:
        """When Jarvis has begun to listen."""
        at = self.j.events.find("state", since, state="listening")
        return None if at is None else self.j.events.times[at] - self._ahead

    def talks(self) -> int:
        """Jarvis says something long. The loudspeaker has been closed before, and is wrong about its times by something else now."""
        wait_until(lambda: not self.card.loudspeaker_is_open, 25, "the loudspeaker is closed after a while")
        mark = self.j.send(SAYS)
        wait_until(lambda: self.card.sound_since is not None, 60, "Jarvis talks")
        self.wrong.append(self.card.wrong)
        return mark

    def call(self, name: str) -> tuple[int, float]:
        """1.5 to 4 s after Jarvis has begun to talk. Gives back the place in the events, and the time at which the owner has finished."""
        mark = self.talks()
        begins = self.card.sound_since + self._chance.uniform(1.5, 4)
        sound = room.calls(RECORDINGS / f"{name}.wav")
        self.card.call(sound, begins)
        while time.perf_counter() < begins:
            time.sleep(0.02)
        if self.listens(mark) is not None:
            self.false.append(f"before {name}")
        return len(self.j.events), begins + len(sound) / HEARD

    def outcome(self, mark: int, stops: int, said: int) -> str:
        """What has come of a call by now. Before it, there were so many events, stops and spoken sentences."""
        if len(self.stops) > stops:
            return "stopped"
        sent = self.j.events.find("user", mark)
        if sent is not None:
            return f"sent to Claude: {self.j.events.all[sent]['text']}"
        return "asked again" if SORRY in self.voice.texts[said:] else ""

    def quiet(self) -> None:
        self.j.app.stop_everything()
        wait_until(lambda: self.state == "idle", 20, "silence")

    @property
    def state(self) -> str:
        return next((event["state"] for event in reversed(self.j.events.all) if event["type"] == "state"), "")


@pytest.fixture
def home(tmp_path: Path, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch, whisper: Any) -> Iterator[AtHome]:
    card, voice = SoundCard(), Recorded()
    monkeypatch.setitem(sys.modules, "sounddevice", card)
    monkeypatch.setattr("jarvis.voice.models.load_voice", lambda file: voice)
    monkeypatch.setattr("jarvis.voice.models.load_whisper", lambda folder: whisper)
    stops: list[float] = []
    really = App.stop_everything
    monkeypatch.setattr(App, "stop_everything", lambda app: (stops.append(time.perf_counter()), really(app))[1])
    j = Jarvis(tmp_path, fake, monkeypatch, voice="real", more={"JARVIS_AUDIO_IN": "", "JARVIS_AUDIO_OUT": ""})
    try:
        j.events.until("mic", 0, 60, state="on")
        assert card.microphone_is_open
        yield AtHome(j, card, voice, stops)
    finally:
        j.close()
        card.leave()


@pytest.mark.parametrize("own_voice, least, most", [("taken out", 10, 14), ("left in", 0, 5)])
def test_p06_called_while_it_talks(home: AtHome, monkeypatch: pytest.MonkeyPatch, own_voice: str, least: int, most: int) -> None:
    if own_voice == "left in":
        monkeypatch.setattr("jarvis.voice.echo.OwnVoice.take_out", lambda self, frame, when: frame)
    order = np.random.default_rng(6).permutation(ENGLISH + HINDI)
    found: dict[str, float] = {}
    lost: list[int] = []        # how often the sound card has had no sound until the end of each reply
    for name in order:
        mark, ends = home.call(name)
        while home.listens(mark) is None and time.perf_counter() < ends + 2.5:
            time.sleep(0.02)
        if (hit := home.listens(mark)) is not None:
            found[name] = round(hit - ends, 2)
        while time.perf_counter() < ends:
            time.sleep(0.02)
        home.quiet()
        lost.append(home.card.lost)
    mark = home.talks()
    time.sleep(40)
    if home.listens(mark) is not None:
        home.false.append("in 40 s without a call")
    home.quiet()
    lost.append(home.card.lost)
    print(f"{own_voice}: found {len(found)} of 14 {found}, not {sorted(set(order) - set(found))}, without a call: {home.false}, times without sound: {home.card.lost}")
    assert least <= len(found) <= most and home.false == []
    if own_voice == "taken out":
        # Whisper may be looking for a call just now, and the engine writes its line after that.
        wait_until(lambda: home.j.log.count(" own-voice left=") >= 15, 10, "a line for every reply")
        lines = [(int(left), int(offset), is_found == "yes") for left, offset, is_found in re.findall(r" own-voice left=(\S+) offset=(\S+) found=(\w+)", home.j.log)]
        assert len(lines) == 15, lines
        # Every time the loudspeaker is opened, it is wrong about its times by something else, and the filter has to find just that. Everything else stays the same.
        places = [offset - 1000 * wrong for (_, offset, is_found), wrong in zip(lines, home.wrong, strict=True) if is_found]
        assert len(places) >= 13 and max(places) - min(places) <= 12, (lines, home.wrong)
        # Where this PC was too busy to bring the sound in time, there may have been too little of it in one piece.
        assert all(-40 <= left <= -5 for (left, _, is_found), now, before in zip(lines, lost, [0, *lost]) if is_found and now == before), (lines, lost)


def test_p07_told_to_stop(home: AtHome) -> None:
    """Jarvis falls silent as soon as it has heard its name. What Whisper then makes of a "stop" that was half covered by its voice is another matter."""
    silent, ends_as = [], {}
    for name in STOPS:
        stops, said = len(home.stops), len(home.voice.texts)
        mark, ends = home.call(name)
        # Whisper may need some seconds, and a second look as many again.
        while not home.outcome(mark, stops, said) and time.perf_counter() < ends + (12 if home.listens(mark) else 2.5):
            time.sleep(0.02)
        if home.listens(mark) is not None:
            silent.append(name)
            ends_as[name] = home.outcome(mark, stops, said) or "nothing"
        home.quiet()
    # A misheard "stop" that goes to Claude makes Jarvis talk again. What Whisper isn't sure of only gets the chime ("nothing" here), so that hardly happens.
    sent = [name for name, end in ends_as.items() if end.startswith("sent to Claude")]
    print(f"fell silent at {len(silent)} of 11, not at {[name for name in STOPS if name not in silent]}; then {ends_as}; without a call: {home.false}; "
          f"times without sound: {home.card.lost}")
    assert len(silent) >= 6 and home.false == [] and len(sent) <= 1, ends_as
