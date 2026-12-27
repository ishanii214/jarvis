"""An App that speaks and listens with the stand-in for ElevenLabs, for the checks of group H (docs/FEATURE-1-ELEVENLABS.md).

The four speech models are light stand-ins. Every sentence has a tone of its own, those of ElevenLabs from 300 to 1,400 Hz and Piper's from 1,600 Hz on, so the output
tells who has said what. The microphone gets frames of noise for speech and one marked frame for "Hey Jarvis", so a test can count the frames."""
from __future__ import annotations

import json
import math
import os
import wave
import zlib
from collections import deque
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from fake_claude import FakeClaude
from fake_elevenlabs import FakeElevenLabs
from helpers import contents, put_in_place, wait_until
from running import Jarvis

OUT, IN, FRAME = 22_050, 16_000, 1280
VOICE = "voice000000000000003"
# K18: group H runs a second time with "en" here.
LANGUAGES = os.environ.get("JARVIS_TEST_LANGUAGES", "both")
CHOSEN = {"voice_id": VOICE, "voice_name": "Arthur", "language": LANGUAGES}
IN_ENGLISH = "" if LANGUAGES == "en" else " and in English only"          # what the notice about an outage says besides
CALL = "Hey Jarvis"             # what hear() makes the marked frame of
CHIME = round(0.14 * OUT)


class Piper:
    """Says every text as a tone of its own, 30 ms for each character."""

    def __init__(self) -> None:
        self.texts: list[str] = []
        self.config = SimpleNamespace(num_speakers=109, sample_rate=OUT)

    @staticmethod
    def sound(text: str) -> np.ndarray:
        hertz = 1600 + 50 * (zlib.crc32(text.encode()) % 60)
        n = np.arange(round(0.03 * len(text) * OUT))
        return np.round(0.3 * 32767 * np.sin(math.tau * hertz * n / OUT)).astype(np.int16)

    def phonemize(self, text: str) -> list[list[str]]:
        return [["a"] * len(text)]

    def synthesize(self, text: str, *_: Any, **__: Any) -> Iterator[Any]:
        self.texts.append(text)
        yield SimpleNamespace(audio_int16_bytes=self.sound(text).tobytes())


class Whisper:
    """Keeps every recording that it gets, and finds the planned words in it. logprob: how sure it is of them, from now on."""

    def __init__(self) -> None:
        self.recordings: list[bytes] = []
        self.words: deque[str] = deque()
        self.logprob = -0.3

    def transcribe(self, samples: np.ndarray, **_: Any) -> tuple[Iterator[Any], None]:
        self.recordings.append(np.round(samples * 32768).astype(np.int16).tobytes())
        text = self.words.popleft() if self.words else "what did Whisper hear"
        return iter([SimpleNamespace(text=f" {text}", avg_logprob=self.logprob, compression_ratio=1.1)]), None

    @staticmethod
    def is_call(_: Any, sound: np.ndarray) -> bool:
        """Stands in for jarvis.voice.call: whether one of the frames is marked as the name."""
        return any(is_marked(sound[at:]) for at in range(0, len(sound), 1280))


def is_marked(frame: np.ndarray) -> bool:
    # What takes Jarvis's own voice out of the sound also changes this mark a little.
    first, second = frame[:2].tolist()
    return first > 20_000 and second < -20_000


class Detector:
    """Finds speech in every frame that isn't quiet."""

    def predict(self, frame: np.ndarray, frame_size: int = 512) -> float:
        return 0.9 if np.abs(frame).max() > 500 else 0.0

    def reset_states(self, *_: Any) -> None: ...


class WakeWord:
    """Like the real one, it is still a little sure in the frame after the name. Over Jarvis's own voice, that counts too."""

    def __init__(self) -> None:
        self._has_heard = False

    def predict(self, frame: np.ndarray, *_: Any, **__: Any) -> dict[str, float]:
        had_heard, self._has_heard = self._has_heard, is_marked(frame)
        return {"hey_jarvis": 0.99 if self._has_heard else 0.2 if had_heard else 0.0}

    def reset(self) -> None: ...


def who_spoke(sound: np.ndarray, known: dict[str, np.ndarray]) -> list[str]:
    """The names of the sounds in the output, in their order. With "..." behind it, only the beginning of a sound was heard. "?" is something else."""
    wholes = {name: np.trim_zeros(whole, "f") for name, whole in known.items()}
    found, at = [], 0
    while len(rest := np.flatnonzero(sound[at:])):
        at += int(rest[0])
        name, length = "?", 0
        for each, whole in wholes.items():
            here = sound[at:at + len(whole)]
            differs = np.flatnonzero(here != whole[:len(here)])
            count = int(differs[0]) if len(differs) else len(here)
            if count > max(length, 200):
                name, length = each if count == len(whole) else f"{each}...", count
        if name == "?":
            quiet = np.flatnonzero(np.convolve(sound[at:] != 0, np.ones(200), "valid") == 0)
            length = int(quiet[0]) if len(quiet) else len(sound) - at
            name = "chime" if abs(length - CHIME) < 60 else "?"
        found.append(name)
        at += length
    return found


class Talker(Jarvis):
    """voice_key: what stands in the .env. None: no line for ElevenLabs. settings: more than the voice that is chosen; None for an empty file."""

    def __init__(self, base: Path, fake: FakeClaude, eleven: FakeElevenLabs, patch: pytest.MonkeyPatch, *, voice_key: str | None = "", settings: dict[str, Any] | None = None,
                 more: dict[str, str] | None = None, light: bool = True, start: bool = True, **options: Any) -> None:
        self.eleven, self.piper, self.whisper = eleven, Piper(), Whisper()
        patch.setattr("jarvis.voice.models.load_voice", lambda file: self.piper)
        patch.setattr("jarvis.voice.models.load_whisper", lambda folder: self.whisper)
        patch.setattr("jarvis.voice.call.is_call", self.whisper.is_call)
        patch.setattr("jarvis.voice.name.begins_with_name", lambda *_: 0.0)
        if light:
            patch.setattr("openwakeword.model.Model", lambda *_, **__: WakeWord())
            patch.setattr("openwakeword.vad.VAD", lambda *_, **__: Detector())
        self._chance = np.random.default_rng(5)
        super().__init__(base, fake, patch, voice="real", settings=CHOSEN if settings is None else settings, start=False,
                         more={"JARVIS_ELEVENLABS_URL": eleven.url} | (more or {}), **options)
        if voice_key is not None:
            with open(self.paths.env_file, "a", encoding="utf-8") as file:
                file.write(f"ELEVENLABS_API_KEY={voice_key or eleven.key}\n")
        if start:
            self.begin()

    def begin(self) -> None:
        self.app.start()

    def ready(self, text: str = "Voice: Arthur") -> Talker:
        self.events.until("voice_used", 0, 60, text=text)
        self.events.until("mic", 0, 60, state="on")
        return self

    # What the owner says

    def speech(self, frames: int) -> np.ndarray:
        return self._chance.integers(-3000, 3000, frames * FRAME, np.int16)

    def hear(self, *parts: int | str | np.ndarray) -> np.ndarray:
        """Plays silence (a number of frames), the name (CALL) and speech into the microphone. Gives back the whole recording."""
        pieces = []
        for part in parts:
            if isinstance(part, int):
                pieces.append(np.zeros(part * FRAME, np.int16))
            elif isinstance(part, str):
                name = self.speech(7)
                name[-FRAME:][:2] = (32767, -32768)
                pieces.append(name)
            else:
                pieces.append(part)
        whole = np.concatenate(pieces)
        made = self.audio_in.with_suffix(".part")
        with wave.open(str(made), "wb") as file:
            file.setparams((1, 2, IN, 0, "NONE", ""))
            file.writeframes(whole.tobytes())
        put_in_place(made, self.audio_in)
        return whole

    # What it says

    def output(self) -> np.ndarray:
        try:
            with wave.open(str(self.audio_out), "rb") as file:
                return np.frombuffer(file.readframes(file.getnframes()), np.int16)
        except (FileNotFoundError, EOFError, wave.Error):
            return np.zeros(0, np.int16)

    def heard(self, since: int = 0) -> list[str]:
        """E and a number for each sentence by ElevenLabs, P and the text for each one by Piper."""
        known = {f"P {text}": self.piper.sound(text) for text in self.piper.texts}
        for number, request in enumerate(self.eleven.of("speak")):
            if request["body"] and "text" in request["body"]:
                known[f"E{number}"] = np.frombuffer(self.eleven.sound(number), np.int16)
        return who_spoke(self.output()[since:], known)

    def wait_until_silent(self, seconds: float = 40) -> None:
        self.events.wait(lambda: self.state in ("idle", "listening"), seconds, "the end of the speech")

    @property
    def state(self) -> str:
        return next((event["state"] for event in reversed(self.events.all) if event["type"] == "state"), "")

    # What the page shows

    @property
    def name_shown(self) -> str:
        return next((event["text"] for event in reversed(self.events.all) if event["type"] == "voice_used"), "")

    @property
    def notices(self) -> dict[str, dict[str, Any]]:
        """Those of ElevenLabs that are there now, by their id."""
        shown: dict[str, dict[str, Any]] = {}
        for event in self.events.all:
            if event["type"] == "notice" and event["id"].startswith(("elevenlabs", "voice", "listen")):
                shown[event["id"]] = event
            elif event["type"] == "notice_clear":
                shown.pop(event["id"], None)
        return shown

    @property
    def panel(self) -> dict[str, Any]:
        return next((event for event in reversed(self.events.all) if event["type"] == "voice_panel"), {"open": False})

    def saved(self, **wanted: Any) -> dict[str, Any]:
        """The settings in the file. wanted: what has to be there first, because a choice counts a moment before it is written down."""
        if wanted:
            wait_until(lambda: wanted.items() <= json.loads(contents(self.paths.settings_file)).items(), 10, f"{wanted} in the settings")
        return json.loads(contents(self.paths.settings_file))

