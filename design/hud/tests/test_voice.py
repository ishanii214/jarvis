"""Voice from end to end with the real models: section 7, checks E1 to E13, E16, E19 and F13. Files stand in for the microphone and the loudspeaker.

The owner's words are made by Piper with other speakers, and played in real time, so these tests take as long as a conversation."""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import wave
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import psutil
import pytest

import limits
from fake_claude import STORY, FakeClaude
from fake_elevenlabs import FakeElevenLabs
from helpers import PROGRAM, faults, leaks, put_in_place, replace_everywhere, wait_until
from running import Jarvis, Turn
from test_engine import ONLY_ENGLISH, SORRY, Mouth
from test_speaker import JAPANESE, TEXTS

pytestmark = pytest.mark.voice

MODELS = PROGRAM / "models"
IN, OUT = 16_000, 22_050
SPEAKERS = (23, 64, 10, 4, 57, 104, 81, 19, 60, 76, 69, 88)
RECORDINGS = Path(__file__).parent / "recordings"
READ, SAY = "Read the card, then choose.", "Say yes or no, or choose on the card."          # the hints of a card before, in and after the window for a yes
SAY_AGAIN = 'Say "Hey Jarvis", then yes or no. Or choose on the card.'
NO_HINDI = ("Without ElevenLabs, Jarvis can only talk in English: it understands spoken English, and reads only English aloud. Typing works in any language, and the "
            "answer is on the screen. To talk in Hindi or another language, set up ElevenLabs.")
Clip = Any


class Studio:
    """The models, loaded once for all tests: Piper to speak as the owner, Whisper to check what Jarvis said."""

    def __init__(self) -> None:
        from jarvis.voice.models import load_voice, load_whisper
        self.piper = load_voice(MODELS / "piper" / "en_GB-vctk-medium.onnx")
        self.whisper = load_whisper(MODELS / "whisper-base.en")
        self._noise = np.random.default_rng(7)

    def say(self, text: str, speaker: int = 23) -> Clip:
        """Speech at the rate of the microphone."""
        from piper_tts import SynthesisConfig
        from scipy.signal import resample_poly
        raw = b"".join(c.audio_int16_bytes for c in self.piper.synthesize(text, syn_config=SynthesisConfig(speaker_id=speaker)))
        return np.clip(resample_poly(np.frombuffer(raw, np.int16).astype(np.float32), 320, 441), -32768, 32767)

    def play(self, file: Path, *parts: Clip | float) -> float:
        """Speech, and numbers for seconds of silence. Gives back how long it lasts."""
        pieces = [self._noise.normal(0, 25, int(p * IN)) if isinstance(p, (int, float)) else p + self._noise.normal(0, 25, len(p)) for p in (*parts, 0.2)]
        samples = np.clip(np.concatenate(pieces), -32768, 32767).astype(np.int16)
        part = file.with_suffix(".part")
        with wave.open(str(part), "wb") as f:
            f.setparams((1, 2, IN, 0, "NONE", ""))
            f.writeframes(samples.tobytes())
        put_in_place(part, file)
        return len(samples) / IN

    def words(self, samples: np.ndarray) -> list[str]:
        """What Whisper finds in Jarvis's output."""
        from scipy.signal import resample_poly
        sound = resample_poly(samples.astype(np.float32) / 32768, 320, 441).astype(np.float32)
        text = " ".join(s.text for s in self.whisper.transcribe(sound, language="en", beam_size=1)[0])
        return re.findall(r"[a-z0-9']+", text.lower())

    def wait_for(self, said: str, j: Talk, seconds: float, start: int = 0) -> None:
        """Waits until Jarvis has said these words, and tells what it said instead when it hasn't. It listens only when there is something new, because
        Whisper keeps the whole PC busy and Jarvis has to make its next sentence meanwhile."""
        until, known, words = time.monotonic() + seconds, -1, ""
        while said not in words:
            late, sound = time.monotonic() > until, output(j)[start:]
            if len(sound) != known:
                known, words = len(sound), " ".join(self.words(sound))
            elif late:
                states = [(round(at - until + seconds, 1), e["state"], e["hint"]) for at, e in zip(j.events.times, j.events.all) if e["type"] == "state"]
                pytest.fail(f"not said within {seconds} s: {said!r}, but {words!r} ({known / OUT:.1f} s of sound). The states, in seconds from the beginning of "
                            f"this wait: {states[-8:]}")
            else:
                time.sleep(0.1)


@pytest.fixture(scope="module")
def studio() -> Studio:
    return Studio()


def recording(file: Path) -> np.ndarray:
    with wave.open(str(file)) as f:
        assert f.getparams()[:3] == (1, 2, IN)
        return np.frombuffer(f.readframes(f.getnframes()), np.int16)


class Tape:
    """A microphone that hands out sound as fast as the engine takes it."""

    stored = 0

    def __init__(self, *sounds: np.ndarray) -> None:
        self.sounds = list(sounds)
        self.at, self.taken, self.over = 0, 0, False

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def read(self, seconds: float) -> np.ndarray | None:
        while self.sounds and self.at + 1280 > len(self.sounds[0]):
            self.sounds.pop(0)
            self.at = 0
        if not self.sounds:
            self.over = True
            time.sleep(seconds)
            return None
        self.at += 1280
        self.taken += 1
        return self.sounds[0][self.at - 1280:self.at].copy()


def wake_model() -> Any:
    from openwakeword.model import Model
    return Model(wakeword_models=[str(MODELS / "wake" / "hey_jarvis_v0.1.onnx")], inference_framework="onnx",
                 melspec_model_path=str(MODELS / "wake" / "melspectrogram.onnx"), embedding_model_path=str(MODELS / "wake" / "embedding_model.onnx"))


def listener(tape: Tape, threshold: float, states: list[str], **parts: Any) -> Any:
    """The engine with these models. It writes down what it does about listening."""
    from jarvis.voice.engine import Voice
    models = SimpleNamespace(voice=object(), loading=False, failed=[], is_call=None, begins_with_name=None, **parts)
    return Voice(microphone=tape, models=models, speaker=Mouth(), wake_threshold=threshold, send_text=lambda t: None, answer_card=lambda a, b: None,  # type: ignore[arg-type]
                 stop_everything=lambda: None, busy=lambda: False, emit=lambda e: None,
                 on_state=lambda part, value: states.append(value) if part == "listening" else None)


def output(j: Jarvis) -> np.ndarray:
    """All samples that Jarvis has played so far."""
    try:
        with wave.open(str(j.audio_out), "rb") as f:
            assert f.getparams()[:3] == (1, 2, OUT)
            return np.frombuffer(f.readframes(f.getnframes()), np.int16)
    except (FileNotFoundError, EOFError, wave.Error):
        return np.zeros(0, np.int16)


def tone(samples: np.ndarray, hertz: float) -> float:
    """The share of this tone in the sound, from 0 to 1."""
    x = samples.astype(np.float64)
    power = float(np.sum(x * x))
    wave_ = np.exp(-2j * np.pi * hertz * np.arange(len(x)) / OUT)
    return float(2 * abs(np.sum(x * wave_)) ** 2 / len(x) / power) if power > len(x) * 100 else 0.0


def chimes(samples: np.ndarray) -> list[int]:
    """Where 70 ms of 660 Hz are followed by 70 ms of 990 Hz."""
    n, found, at = int(0.07 * OUT), [], 0
    while at + 2 * n <= len(samples):
        if tone(samples[at:at + n], 660) > 0.7 and tone(samples[at + n:at + 2 * n], 990) > 0.7:
            found.append(at)
            at += 2 * n
        else:
            at += 110
    return found


def heard(wanted: str, words: list[str]) -> float:
    """The share of the wanted words that were heard, in their order."""
    expected = re.findall(r"[a-z0-9']+", wanted.lower())
    return sum(m.size for m in SequenceMatcher(None, expected, words, autojunk=False).get_matching_blocks()) / len(expected)


class Timed:
    """Piper, with a note about every piece: its text, when it was begun and ready, and how many seconds of sound it has."""

    def __init__(self, piper: Any) -> None:
        self._piper = piper
        self.notes: list[tuple[str, float, float, float]] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._piper, name)

    def synthesize(self, text: str, *given: Any, **named: Any) -> Iterator[Any]:
        began, size = time.monotonic(), 0
        for chunk in self._piper.synthesize(text, *given, **named):
            size += len(chunk.audio_int16_bytes)
            yield chunk
        self.notes.append((text, began, time.monotonic(), size / 2 / OUT))


class Talk(Jarvis):
    """An App with real voice parts."""

    def __init__(self, studio: Studio, *args: Any, **options: Any) -> None:
        self.studio = studio
        super().__init__(*args, voice="real", **options)

    def ready(self) -> Talk:
        self.events.until("mic", 0, 60, state="on")
        self.events.wait(lambda: self.state == "idle", 60, "a free engine")
        return self

    @property
    def state(self) -> str:
        return next((e["state"] for e in reversed(self.events.all) if e["type"] == "state"), "")

    @property
    def hint(self) -> str:
        return next((e["hint"] for e in reversed(self.events.all) if e["type"] == "state"), "")

    def hear(self, *parts: Clip | float) -> tuple[int, float]:
        """Plays something into the microphone. Gives back the place in the events and the time at which it began."""
        mark, began = len(self.events), time.monotonic()
        self.studio.play(self.audio_in, *parts)
        return mark, began

    def user(self, mark: int, seconds: float = 20) -> str:
        return self.events.all[self.events.until("user", mark, seconds, spoken=True)]["text"].lower()

    def rest(self) -> None:
        """Ends whatever goes on, so that the next thing starts from silence."""
        self.app.stop_everything()
        self.events.wait(lambda: self.state == "idle", 20, "silence")
        time.sleep(0.3)

    def sound_files(self) -> list[Path]:
        return [f for f in self.root.rglob("*") if f.suffix.lower() in (".wav", ".mp3", ".ogg", ".flac", ".raw", ".pcm")]


@pytest.fixture
def talk(tmp_path: Path, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch, studio: Studio) -> Iterator[Callable[..., Talk]]:
    """Apps that speak and listen. The two big models are the ones that are loaded already."""
    made: list[Talk] = []

    def make(folder: str = "one", own_models: bool = False, **options: Any) -> Talk:
        if not own_models:
            monkeypatch.setattr("jarvis.voice.models.load_voice", lambda file: studio.piper)
            monkeypatch.setattr("jarvis.voice.models.load_whisper", lambda folder: studio.whisper)
        base = tmp_path / folder
        base.mkdir(exist_ok=True)
        made.append(Talk(studio, base, fake, monkeypatch, **options))
        return made[-1]

    yield make
    for each in reversed(made):         # the last one first, because each puts back the log that it found
        each.close()
    for each in made:
        assert each.sound_files() == []                                         # E13: whatever happened, no sound was kept
        assert " start " in each.log and leaks(each.log, fake) == []            # A16, for what was spoken as well
        assert "own-voice" not in each.log, "with files for the sound there is no echo to take out"
        assert faults(each.log, each.may_fail) == []


# ---------------------------------------------------------------------------------------------------------------------
# E1 to E4: asking
# ---------------------------------------------------------------------------------------------------------------------

def test_e01_wake_word_pause_question(talk: Callable[..., Talk], studio: Studio) -> None:
    j = talk().ready()
    mark, _ = j.hear(0.3, studio.say("Hey Jarvis."), 1.5, studio.say("What time is it?"))
    question = j.user(mark)
    assert "time" in question and "jarvis" not in question
    j.events.until("state", mark, 30, state="speaking")
    j.events.wait(lambda: j.state != "speaking", 30, "the end of the speech")
    sound = output(j)
    assert len(chimes(sound)) == 1
    assert heard(f"You said: {question}", studio.words(sound)) >= 0.8
    assert "test server" not in " ".join(studio.words(sound))


@pytest.mark.parametrize("voices, number, least", [("hindi", 36, 32), ("indian", 27, 27), ("other", 24, 24)])
def test_e01_recordings_of_other_voices(tmp_path: Path, voices: str, number: int, least: int) -> None:
    """"Hey Jarvis", alone and in a sentence, at the threshold that Jarvis begins with. The recordings were made with Piper: three voices that speak Hindi, three of
    Indians who speak English, and twelve others, most of them at three speeds."""
    from jarvis.settings import load_settings
    threshold = load_settings(tmp_path / "settings.json")[0].wake_threshold
    noise, wake, missed = np.random.default_rng(5), wake_model(), []
    files = sorted(RECORDINGS.glob(f"{voices}-*.wav"))
    assert len(files) == number
    for file in files:
        sound = np.concatenate([np.zeros(int(1.5 * IN)), recording(file), np.zeros(IN)])
        tape, states = Tape(np.clip(sound + noise.normal(0, 25, len(sound)), -32768, 32767).astype(np.int16)), []
        voice = listener(tape, threshold, states, whisper=object(), wake=wake, vad=SimpleNamespace(predict=lambda frame, frame_size: 0.0, reset_states=lambda: None))
        voice.start()
        voice.set_mic(True)
        wait_until(lambda: tape.over or "wake" in states, 30, file.stem)
        voice.stop()
        if "wake" not in states:
            missed.append(file.stem)
    assert number - len(missed) >= least, f"missed at {threshold}: {missed}"


def test_e02_in_one_breath(talk: Callable[..., Talk], studio: Studio) -> None:
    j = talk().ready()
    good, others = [], {}
    for speaker in SPEAKERS[:6]:
        before = len(output(j))
        mark, _ = j.hear(0.3, studio.say("Hey Jarvis, what time is it?", speaker))
        try:
            question = j.user(mark, 8)
        except AssertionError:
            j.rest()
            others[speaker] = "nothing in 8 s"
            continue
        j.events.until("state", mark, 30, state="speaking")
        j.events.wait(lambda: j.state != "speaking", 30, "the end of the speech")
        if "time" in question and "jarvis" not in question and not chimes(output(j)[before:]):
            good.append(speaker)
        else:
            others[speaker] = question, chimes(output(j)[before:])
        j.rest()
    assert len(good) >= 5, others


def test_e03_wake_word_and_silence(talk: Callable[..., Talk], studio: Studio) -> None:
    j = talk().ready()
    mark, _ = j.hear(0.3, studio.say("Hey Jarvis."))
    opened = j.events.times[j.events.until("state", mark, 10, state="listening")]
    ended = j.events.times[j.events.until("state", j.events.until("state", mark, state="listening"), 12, state="idle")]
    assert 6 <= ended - opened <= 7.5 and j.events.find("user", mark) is None and j.calls == []
    assert len(chimes(output(j))) == 1


def test_e03_ordinary_speech(talk: Callable[..., Talk], studio: Studio) -> None:
    j = talk().ready()
    texts = ("I went to the market this morning and bought some apples and a loaf of bread.", "The train to Leeds was late again, so I read half of my book.",
             "Hey, did your brother call you about the garden?", "We should paint the kitchen before the winter comes.",
             "My sister has a new dog. It is small and very loud.", "Harvest is over, and the fields look empty now.", "Can you pass me the salt, please?",
             "Hello there, how are you doing today?")
    parts: list[Any] = [0.3]
    for n, text in enumerate(texts):
        parts += [studio.say(text, SPEAKERS[n]), 0.4]
    mark, began = j.hear(*parts)
    length = sum(p if isinstance(p, float) else len(p) / IN for p in parts)
    assert length >= 25
    while time.monotonic() - began < max(length, 30) + 1:
        time.sleep(0.2)
    assert [e for e in j.events.all[mark:] if e["type"] in ("state", "user")] == [] and j.calls == [] and len(output(j)) == 0


def test_e04_a_follow_up(talk: Callable[..., Talk], studio: Studio) -> None:
    j = talk().ready()
    mark, _ = j.hear(0.3, studio.say("Hey Jarvis, what time is it?"))
    j.user(mark)
    speaking = j.events.until("state", mark, 30, state="speaking")
    ended = j.events.times[j.events.wait(lambda: next((i for i in range(speaking, len(j.events)) if j.events.all[i]["type"] == "state"
                                                       and j.events.all[i]["state"] != "speaking"), None), 30, "the end of the speech")]
    opened = j.events.until("state", speaking, 5, state="listening")
    assert 0.2 < j.events.times[opened] - ended < 1.0 or j.events.times[opened] == ended
    assert j.events.all[opened]["hint"] == "Anything else? No need to say my name."
    sound = output(j)
    time.sleep(max(0.0, ended + 2 - time.monotonic()))
    mark, _ = j.hear(studio.say("And tomorrow?"))
    assert "tomorrow" in j.user(mark)
    # After a longer pause behind the name there is one before the reply (7.3, step 4). The window after the reply has none.
    assert [at for at in chimes(sound) if at > OUT / 2] == [] and len(j.fake.requests) >= 2


def test_e04_no_follow_up_after_typing(talk: Callable[..., Talk], studio: Studio) -> None:
    j = talk().ready()
    mark = j.send("say Good evening.")
    j.events.until("state", mark, 30, state="speaking")
    ended = j.events.wait(lambda: j.state == "idle" and time.monotonic(), 30, "the end")
    time.sleep(max(0.0, ended + 2 - time.monotonic()))
    mark, _ = j.hear(studio.say("And tomorrow?"))
    time.sleep(5)
    assert j.events.find("user", mark) is None and j.events.find("state", mark) is None and len(j.calls) == 1


# ---------------------------------------------------------------------------------------------------------------------
# E5 and E6: interrupting
# ---------------------------------------------------------------------------------------------------------------------

def test_e05_interrupting_a_story(talk: Callable[..., Talk], studio: Studio) -> None:
    j = talk().ready()
    assert heard(STORY, studio.words(interrupt_a_story(j, studio))) < 0.8


def interrupt_a_story(j: Talk, studio: Studio) -> np.ndarray:
    """Jarvis has to be silent half a second after its name. Gives back what was heard until then."""
    mark = j.send("Tell me a story")
    j.events.until("state", mark, 30, state="speaking")
    wait_until(lambda: len(output(j)) > 4 * OUT, 20, "four seconds of the story")
    heard_from, _ = j.hear(studio.say("Hey Jarvis."))
    sizes: list[tuple[float, int]] = []
    until = time.monotonic() + 6
    hit = None
    while time.monotonic() < until and (hit is None or time.monotonic() < hit + 1.5):
        sizes.append((time.monotonic(), j.audio_out.stat().st_size))
        at = j.events.find("state", heard_from, state="listening")
        hit = j.events.times[at] if at is not None and hit is None else hit
        time.sleep(0.01)
    assert hit is not None, "the wake word wasn't heard"
    sound = output(j)
    ends = chimes(sound)
    at_hit = max(size for when, size in sizes if when <= hit) // 2
    after = (ends[-1] if ends and ends[-1] > at_hit else len(sound)) - at_hit
    assert after <= 0.5 * OUT, f"{after / OUT:.2f} s of the story were played after the hit"
    assert len(sound) < 12 * OUT
    j.rest()
    return sound


def working(j: Talk) -> int:
    """A request that goes on for a while."""
    mark = j.send("play slow")
    j.events.until("reply_text", mark)
    return mark


def asked_since(j: Talk, mark: int) -> list[str]:
    return [" ".join(re.findall(r"[a-z']+", e["text"].lower())) for e in j.events.all[mark:] if e["type"] == "user"]


def test_e06_a_pause_and_stop(talk: Callable[..., Talk], studio: Studio) -> None:
    j = talk().ready()
    mark = working(j)
    j.hear(studio.say("Hey Jarvis."), 1.2, studio.say("Stop."))
    j.events.until("reply_close", mark, 12, note="Stopped")
    j.events.wait(lambda: j.state == "idle", 5, "idle")
    j.fake.wait(lambda: j.fake.hung_up == 1, 5)
    assert len(j.calls) == 1 and asked_since(j, mark) == ["play slow"]


def test_e06_stop_in_one_breath(talk: Callable[..., Talk], studio: Studio) -> None:
    """Three ways to say it, by four voices. Whisper hears something else in the name nearly every time, and one of the twelve may go wrong."""
    j = talk().ready()
    failed = []
    for speaker in (87, 92, 26, 4):
        for words in ("Hey Jarvis, stop.", "Hey Jarvis, stop it!", "Hey Jarvis, cancel that."):
            mark = working(j)
            j.hear(0.3, studio.say(words, speaker))
            j.events.wait(lambda: j.events.find("reply_close", mark) is not None, 25, "the end of the reply")
            j.rest()
            note = j.events.all[j.events.until("reply_close", mark)]["note"]
            if (note, asked_since(j, mark)) != ("Stopped", ["play slow"]):
                failed.append((speaker, words, note, asked_since(j, mark)))
    assert len(failed) <= 1, failed


def test_e06_the_bus_stop(talk: Callable[..., Talk], studio: Studio) -> None:
    """Nothing is going on that could be stopped, so it is a request. Whisper also hears "must stop"."""
    j = talk().ready()
    mark, _ = j.hear(0.3, studio.say("Hey Jarvis, bus stop."))
    j.user(mark)
    [words] = asked_since(j, mark)
    assert re.fullmatch(r"\w+ stop", words)


@pytest.mark.parametrize("speaker", [23, 87])
def test_e06_do_not_stop(talk: Callable[..., Talk], studio: Studio, speaker: int) -> None:
    j = talk().ready()
    mark = working(j)
    j.hear(0.3, studio.say("Hey Jarvis, don't stop.", speaker))
    j.events.wait(lambda: j.state == "listening", 10, "the name was heard")
    j.events.until("reply_close", mark, 120)
    turn = Turn(j.events.all[mark:])
    assert turn.closed == [""] and turn.shown[0].rstrip().endswith("200.") and asked_since(j, mark) == ["play slow"]
    j.rest()                            # reading all the numbers aloud would take five minutes


# ---------------------------------------------------------------------------------------------------------------------
# H12 of docs/FEATURE-1-ELEVENLABS.md: E1, E2, E4, E5 and E6 when ElevenLabs speaks and listens
# ---------------------------------------------------------------------------------------------------------------------

class NotAsked:
    """Whisper, which has nothing to do here."""

    def __init__(self) -> None:
        self.asked = 0

    def transcribe(self, *_: Any, **__: Any) -> tuple[Iterator[Any], None]:
        self.asked += 1
        return iter([]), None


class Ears:
    """What was sent to ElevenLabs of the owner's words."""

    def __init__(self, j: Talk, eleven: FakeElevenLabs, studio: Studio) -> None:
        self.j, self.eleven, self.studio, self.checked = j, eleven, studio, 0

    def one(self, word: str) -> bool:
        """What was sent last holds a piece of what the microphone has heard now, sample for sample, and this word is in it. Before it, ElevenLabs may have got the
        beginning alone, because every short pause may have been the end (test_ahead.py)."""
        new = self.eleven.of("hear")[self.checked:]
        self.checked += len(new)
        assert 1 <= len(new) <= 3
        sound, silence = new[-1]["file"], bytes(2 * 1280 * 40)                    # Before and after the file, the microphone hears silence.
        at = (silence + recording(self.j.audio_in).tobytes() + silence).find(sound)
        assert at >= 0 and at % (2 * 1280) == 0 and len(sound) % (2 * 1280) == 0
        samples = np.frombuffer(sound, np.int16).astype(np.float32) / 32768
        return word in " ".join(s.text for s in self.studio.whisper.transcribe(samples, language="en", beam_size=1)[0]).lower()


@pytest.fixture
def with_eleven(talk: Callable[..., Talk], studio: Studio, eleven: FakeElevenLabs, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Talk, Ears]]:
    from jarvis.voice.call import is_call
    from jarvis.voice.name import begins_with_name
    whisper = NotAsked()
    j = talk(start=False, settings={"voice_id": "voice000000000000003", "voice_name": "Arthur"}, more={"JARVIS_ELEVENLABS_URL": eleven.url})
    monkeypatch.setattr("jarvis.voice.models.load_whisper", lambda folder: whisper)
    # It may still be asked whether Jarvis was called while it was speaking.
    monkeypatch.setattr("jarvis.voice.call.is_call", lambda _, sound, look=is_call: look(studio.whisper, sound))
    monkeypatch.setattr("jarvis.voice.name.begins_with_name", lambda _, sound, look=begins_with_name: look(studio.whisper, sound))
    with open(j.paths.env_file, "a", encoding="utf-8") as file:
        file.write(f"ELEVENLABS_API_KEY={eleven.key}\n")
    j.app.start()
    j.events.until("voice_used", 0, 60, text="Voice: Arthur")
    yield j.ready(), Ears(j, eleven, studio)
    assert whisper.asked == 0 and not any(e["type"] == "notice" and e["id"].startswith("elevenlabs") for e in j.events.all)
    assert eleven.key not in j.log


def test_h12_wake_word_pause_question(with_eleven: tuple[Talk, Ears], studio: Studio, eleven: FakeElevenLabs) -> None:
    j, ears = with_eleven
    eleven.hears("What time is it?")
    mark, _ = j.hear(0.3, studio.say("Hey Jarvis."), 1.5, studio.say("What time is it?"))
    assert j.user(mark) == "what time is it?" and ears.one("time")
    j.events.until("state", mark, 30, state="speaking")
    j.events.wait(lambda: j.state != "speaking", 30, "the end of the speech")
    assert len(chimes(output(j))) == 1
    assert eleven.of("speak")[0]["body"]["text"] == "You said: What time is it?"
    j.rest()


def test_h12_in_one_breath(with_eleven: tuple[Talk, Ears], studio: Studio, eleven: FakeElevenLabs) -> None:
    j, ears = with_eleven
    good = []
    for speaker in SPEAKERS[:6]:
        before = len(output(j))
        eleven.hears("Hey Jarvis, what time is it?")
        mark, _ = j.hear(0.3, studio.say("Hey Jarvis, what time is it?", speaker))
        try:
            question = j.user(mark, 8)
        except AssertionError:
            ears.checked = len(eleven.of("hear"))
            j.rest()
            continue
        if ears.one("time") and question == "what time is it?" and not chimes(output(j)[before:]):
            good.append(speaker)
        j.rest()
    assert len(good) >= 5, good


def test_h12_a_follow_up(with_eleven: tuple[Talk, Ears], studio: Studio, eleven: FakeElevenLabs) -> None:
    j, ears = with_eleven
    eleven.hears(*["Hey Jarvis, what time is it?"] * 3)                      # It goes out again after every short pause in it.
    mark, _ = j.hear(0.3, studio.say("Hey Jarvis, what time is it?"))
    j.user(mark)
    assert ears.one("time")
    speaking = j.events.until("state", mark, 30, state="speaking")
    opened = j.events.until("state", speaking, 30, state="listening")
    assert j.events.all[opened]["hint"] == "Anything else? No need to say my name."
    time.sleep(2)
    eleven._words.clear()
    eleven.hears(*["And tomorrow?"] * 3)
    mark, _ = j.hear(studio.say("And tomorrow?"))
    assert j.user(mark) == "and tomorrow?" and ears.one("tomorrow") and len(j.calls) == 2
    j.rest()


def test_h12_no_follow_up_after_typing(with_eleven: tuple[Talk, Ears], studio: Studio, eleven: FakeElevenLabs) -> None:
    j, _ = with_eleven
    mark = j.send("say Good evening.")
    j.events.until("state", mark, 30, state="speaking")
    j.events.wait(lambda: j.state == "idle", 30, "the end")
    time.sleep(1.5)
    mark, _ = j.hear(studio.say("And tomorrow?"))
    time.sleep(5)
    assert j.events.find("user", mark) is None and eleven.of("hear") == [] and len(j.calls) == 1


def test_h12_interrupting_a_story(with_eleven: tuple[Talk, Ears], studio: Studio, eleven: FakeElevenLabs) -> None:
    j, _ = with_eleven
    interrupt_a_story(j, studio)
    assert len(eleven.of("hear")) <= 1 and not any(e["type"] == "user" and e.get("spoken") for e in j.events.all), "there was nothing but the name"


def test_h12_a_pause_and_stop(with_eleven: tuple[Talk, Ears], studio: Studio, eleven: FakeElevenLabs) -> None:
    j, ears = with_eleven
    mark = working(j)
    eleven.hears("Hey Jarvis.", "Stop.")                                     # The name goes out as well, because it might have been all.
    j.hear(studio.say("Hey Jarvis."), 1.2, studio.say("Stop."))
    j.events.until("reply_close", mark, 12, note="Stopped")
    assert ears.one("stop") and len(j.calls) == 1 and asked_since(j, mark) == ["play slow"]


def test_h12_stop_in_one_breath(with_eleven: tuple[Talk, Ears], studio: Studio, eleven: FakeElevenLabs) -> None:
    j, ears = with_eleven
    failed = []
    for speaker in (87, 92, 26, 4):
        for words in ("Hey Jarvis, stop.", "Hey Jarvis, stop it!", "Hey Jarvis, cancel that."):
            mark = working(j)
            eleven.hears(words)
            j.hear(0.3, studio.say(words, speaker))
            j.events.wait(lambda: j.events.find("reply_close", mark) is not None, 25, "the end of the reply")
            note = j.events.all[j.events.until("reply_close", mark)]["note"]
            heard_it = len(eleven.of("hear")) == ears.checked + 1 and ears.one("cancel" if "cancel" in words else "stop")
            j.rest()
            if (note, asked_since(j, mark), heard_it) != ("Stopped", ["play slow"], True):
                failed.append((speaker, words, note, asked_since(j, mark), heard_it))
            ears.checked = len(eleven.of("hear"))
    assert len(failed) <= 1, failed


@pytest.mark.parametrize("words, stops", [("Hey Jarvis, bus stop.", False), ("Hey Jarvis, don't stop.", True)])
def test_h12_not_every_stop_is_one(with_eleven: tuple[Talk, Ears], studio: Studio, eleven: FakeElevenLabs, words: str, stops: bool) -> None:
    """The first is said while nothing goes on, and is a request. The second lets the request go on."""
    j, _ = with_eleven
    mark = working(j) if stops else len(j.events)
    eleven.hears(words)
    began = time.monotonic()
    j.hear(0.3, studio.say(words))
    if not stops:
        assert j.user(mark) == "bus stop."
    else:
        eleven.wait(lambda: len(eleven.of("hear")) == 1, 20)
        time.sleep(max(3.0, began + 8 - time.monotonic()))
        assert j.events.find("reply_close", mark) is None and asked_since(j, mark) == ["play slow"]
    j.rest()


# ---------------------------------------------------------------------------------------------------------------------
# G3: a countdown has to be easy to stop, because a restart against the owner's will can cost them unsaved work
# ---------------------------------------------------------------------------------------------------------------------

SAY_STOP, STAYS_ON = 'Say "stop", or press "Stop it".', "Stopped. The PC stays on."


def shutting_down(j: Talk) -> int:
    """A countdown that the owner has agreed to. Gives back the place of its event once the reply has been heard and Jarvis listens."""
    j.answer = "yes"
    begins = j.events.until("countdown", j.send('call power {"action": "shut_down"}'), at="")
    j.events.wait(lambda: j.state == "listening" and j.hint == SAY_STOP, 20, "the window after the reply")
    return begins


def lasted(j: Talk, begins: int) -> float:
    return j.events.times[j.events.until("countdown_close", begins, 50)] - j.events.times[begins]


def switched_off(j: Talk) -> bool:
    log = j.paths.dry_run_log           # there is none while a trial run has done nothing yet
    return log.exists() and '"action": "power"' in log.read_text(encoding="utf-8")


@pytest.mark.parametrize("words", ["Stop.", "No, don't."])
def test_g03_stopped_without_its_name(talk: Callable[..., Talk], studio: Studio, words: str) -> None:
    j = talk().ready()
    begins = shutting_down(j)
    j.hear(0.3, studio.say(words))
    assert lasted(j, begins) < 28
    j.events.until("hint", begins, text=STAYS_ON)
    j.events.wait(lambda: j.state == "idle", 5, "idle")
    assert not switched_off(j) and asked_since(j, begins) == []


def test_g03_other_words_change_nothing(talk: Callable[..., Talk], studio: Studio) -> None:
    j = talk().ready()
    begins = shutting_down(j)
    said = len(output(j))
    j.hear(0.3, studio.say("Nice weather today."))
    assert 29 < lasted(j, begins) < 46
    wait_until(lambda: switched_off(j), 5, "the shutdown")
    assert asked_since(j, begins) == [] and len(output(j)) == said, "not a word about it"


def test_g03_stopped_by_words_that_nobody_can_understand(talk: Callable[..., Talk], studio: Studio) -> None:
    """The owner wanted something, and it may well have been a stop."""
    j = talk().ready()
    begins = shutting_down(j)
    said = len(output(j))
    j.hear(0.3, studio.say("Hey Jarvis."))
    wait_until(lambda: chimes(output(j)[said:]), 15, "the chime")
    j.hear(0.3, studio.say("la la la la, " * 5))
    assert lasted(j, begins) < 29
    studio.wait_for("stays on", j, 20, said)
    assert not switched_off(j) and asked_since(j, begins) == []


def test_g03_its_name_alone(talk: Callable[..., Talk], studio: Studio) -> None:
    """The owner has said it to stop the shutdown, and thinks at the chime that it has worked."""
    j = talk().ready()
    begins = shutting_down(j)
    said = len(output(j))
    j.hear(0.3, studio.say("Hey Jarvis."))
    try:
        wait_until(lambda: chimes(output(j)[said:]), 15, "the chime")
    except AssertionError:
        pytest.fail(f"no chime, but {studio.words(output(j)[said:])} after {asked_since(j, begins)}")
    assert lasted(j, begins) < 28
    studio.wait_for("stays on", j, 20, said)
    assert not switched_off(j) and asked_since(j, begins) == []


@pytest.mark.slow
def test_g03_somebody_who_goes_on_and_on(talk: Callable[..., Talk], studio: Studio) -> None:
    """The moment waits for 15 s at most. Whoever still speaks then after its name has wanted something, so the PC stays on."""
    j = talk().ready()
    begins = shutting_down(j)
    story = [studio.say(s) for s in ("Hey Jarvis, tell me what the weather is going to be like in the mountains next weekend, because my brother and I want to go there,",
                                     "and also in the week after that, because my sister may want to come along with her children,",
                                     "and then please look for a small hotel near the lake with a garden and a place for two cars,",
                                     "and find out how long the train takes from here and what the tickets cost.")]
    time.sleep(j.events.times[begins] + 28 - time.monotonic())
    j.hear(*story)
    assert 44 < lasted(j, begins) < 48
    time.sleep(1)
    assert not switched_off(j)


def test_g03_stopped_in_the_last_second(talk: Callable[..., Talk], studio: Studio) -> None:
    """The moment itself waits for somebody who is speaking."""
    j = talk().ready()
    begins = shutting_down(j)
    stop = studio.say("Hey Jarvis, stop.")
    time.sleep(j.events.times[begins] + 29 - time.monotonic())
    j.hear(stop)
    assert 29 < lasted(j, begins) < 46
    j.events.until("hint", begins, text=STAYS_ON)
    time.sleep(1)
    assert not switched_off(j) and asked_since(j, begins) == []


# ---------------------------------------------------------------------------------------------------------------------
# E7 and E8: cards
# ---------------------------------------------------------------------------------------------------------------------

def open_card(j: Talk, words: str = "call read_clipboard") -> int:
    """Asks for something with a card, and waits until its line has been heard."""
    mark = j.send(words)
    j.events.until("card", mark)
    return mark


@pytest.mark.parametrize("words, status", [("Yes.", "done"), ("No.", "declined")])
def test_e07_yes_and_no(talk: Callable[..., Talk], studio: Studio, words: str, status: str) -> None:
    j = talk().ready()
    for speaker in SPEAKERS[:4]:
        mark = open_card(j)
        j.events.until("state", mark, 20, hint=SAY)
        j.hear(0.4, studio.say(words, speaker))
        try:
            turn = j.finish(mark, 12)
        except AssertionError:
            # Whisper wasn't sure. Then Jarvis asks again, and the card stays open.
            assert j.events.find("card_close", mark) is None
            j.stop(mark)
            j.rest()
            continue
        assert [s for _, s in turn.steps] == [status]
        j.rest()
    answered = [e["status"] for e in j.events.all if e["type"] == "step" and e["status"] in ("done", "declined")]
    assert answered.count(status) >= 3 and set(answered) == {status}, "a word may be misheard now and then, but never for its opposite"
    assert "Shall I".lower() in " ".join(studio.words(output(j)))


def test_e07_nothing_is_said(talk: Callable[..., Talk]) -> None:
    j = talk().ready()
    mark = open_card(j)
    j.events.until("state", mark, 2, state="approval", hint=READ)
    window = j.events.until("state", mark, 20, hint=SAY)
    closed = j.events.until("state", window, 20, hint=SAY_AGAIN)
    assert 14.5 < j.events.times[closed] - j.events.times[window] < 17
    time.sleep(1)
    assert j.events.find("card_close", mark) is None and j.state == "approval"
    j.rest()


@pytest.mark.parametrize("third", [0, 1, 2])
def test_e07_the_wake_word_alone_never_agrees(talk: Callable[..., Talk], studio: Studio, third: int) -> None:
    """Four speakers for each card, because a card lasts two minutes and each window 15 seconds."""
    j = talk().ready()
    mark = open_card(j)
    windows = 0
    for speaker in SPEAKERS[third * 4:third * 4 + 4]:
        j.events.wait(lambda: j.state == "approval" and j.hint == SAY_AGAIN, 30, "the engine to wait")
        time.sleep(1.2)
        at, _ = j.hear(studio.say("Hey Jarvis.", speaker))
        j.events.wait(lambda: j.events.find("state", at, hint=SAY) is not None or time.monotonic() > j.events.times[-1] + 5, 12)
        windows += j.events.find("state", at, hint=SAY) is not None
    j.events.wait(lambda: j.hint == SAY_AGAIN, 20, "the end of the last window")
    assert windows >= 3, "the wake word was hardly ever heard, so this shows nothing"
    assert j.events.find("card_close", mark) is None
    j.rest()
    assert [s for _, s in Turn(j.events.all[mark:]).steps] == ["stopped"]


def test_e08_a_script_takes_a_spoken_yes(talk: Callable[..., Talk], studio: Studio) -> None:
    j = talk().ready()
    mark = open_card(j, 'call run_powershell {"script": "Get-Date", "purpose": "x"}')
    j.events.wait(lambda: j.hint == SAY, 20, "the hint")
    assert "run a small script" in " ".join(studio.words(output(j)))
    j.hear(studio.say("Hey Jarvis."), 1.5, studio.say("Yes."))
    j.events.until("card_close", mark, 20)
    # Not before PowerShell has ended, because rest() stops that, too.
    assert [s for _, s in j.finish(mark, 60).steps] == ["done"]
    j.rest()


# ---------------------------------------------------------------------------------------------------------------------
# E22: sentences that go on and on. What becomes of all their pieces is in test_speaker.
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", TEXTS)
def test_e22_the_first_sound(talk: Callable[..., Talk], studio: Studio, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    j, piper = talk(start=False), Timed(studio.piper)
    monkeypatch.setattr("jarvis.voice.models.load_voice", lambda file: piper)
    j.app.start()
    j.ready()
    j.ask("say Good evening, everything is ready.")
    j.events.wait(lambda: j.state == "idle" and len(output(j)) > OUT, 30, "a first sentence")
    start, me = len(output(j)), psutil.Process()
    before = most = me.memory_info().private
    mark = j.send(f"say {TEXTS[name]}")
    began = j.events.times[j.events.until("reply_text", mark, 20)]
    while len(output(j)) == start:
        most = max(most, me.memory_info().private)
        assert time.monotonic() < began + 60, "nothing is heard"
        time.sleep(0.02)
    waited = time.monotonic() - began
    while time.monotonic() < began + waited + 5:
        most = max(most, me.memory_info().private)
        time.sleep(0.02)
    text_ends = max(at for event, at in zip(j.events.all, j.events.times) if event["type"] == "reply_text" and at <= began + waited)
    j.rest()
    assert (most - before) / limits.MB <= 300
    text, asked, ready, seconds = next(note for note in piper.notes if note[1] > began)
    power, cpu = psutil.sensors_battery(), psutil.cpu_percent(1)
    parts = (f"{waited:.1f} s after the first words on screen, {began + waited - text_ends:.1f} s after the last. Its first piece has {len(text)} characters and {seconds:.1f} s of "
             f"sound. Piper began it after {asked - began:.1f} s and took {ready - asked:.1f} s. The processor is {cpu:.0f}% busy.")
    print(name, parts)
    assert waited < (3 if power is None or power.power_plugged else 9), parts


def test_e22_between_two_english_sentences(talk: Callable[..., Talk], studio: Studio) -> None:
    """The voice knows no Japanese. It would say "Japanese letter" for every sign, 15 s for 20 of them. It stays silent from there on, because half an answer would be
    worse than none."""
    j = talk().ready()
    first, last = "Your answer comes from the library.", "That was everything about the weather."          # Whisper may write "Here is" as "here's".
    mark = j.send(f"say {first} {JAPANESE} {last}")
    studio.wait_for("from the library", j, 30)
    j.events.wait(lambda: j.state == "idle", 15, "silence")
    words = studio.words(output(j))
    assert heard(first, words) >= 0.8 and "weather" not in words and len(words) <= 9, words
    assert len(output(j)) / OUT < 5
    assert j.finish(mark).shown == [f"{first} {JAPANESE} {last}"]


# ---------------------------------------------------------------------------------------------------------------------
# K9 and E20: Hindi, which neither Piper nor this Whisper knows
# ---------------------------------------------------------------------------------------------------------------------

def notices(j: Jarvis) -> list[str]:
    return [e["text"] for e in j.events.all if e["type"] == "notice" and e["id"] == "hindi"]


def test_k09_hindi_is_only_shown_and_english_is_heard(talk: Callable[..., Talk], studio: Studio, monkeypatch: pytest.MonkeyPatch) -> None:
    for_piper, synthesize = [], studio.piper.synthesize

    def spy(text: str, *more: Any, **options: Any) -> Any:
        for_piper.append(text)
        return synthesize(text, *more, **options)

    monkeypatch.setattr(studio.piper, "synthesize", spy)
    j = talk().ready()
    for words in ("Ho gaya hai. File Documents mein hai. The rest is in English.", "Haan, kal subah. Das baje theek rahega. See you then."):
        assert j.ask(f"say {words}").shown == [words]
        time.sleep(1.5)
        assert len(output(j)) == 0
        assert notices(j) == [NO_HINDI]
    assert j.events.find("state", state="speaking") is None and for_piper == []
    mark = j.send("say All good here. The word \u0928\u092e\u0938\u094d\u0924\u0947 means hello. Everything is ready.")
    studio.wait_for("everything is ready", j, 30)
    assert j.events.find("state", mark, state="speaking") is not None
    assert " ".join(for_piper[1].split()) == "The word means hello."
    j.finish(mark)
    j.events.wait(lambda: j.state == "idle", 15, "silence")
    start = len(output(j))
    mark = open_card(j, "play hindi_card")
    studio.wait_for("shall i", j, 20, start)
    assert "minute" not in " ".join(studio.words(output(j)[start:]))
    before = len(for_piper)
    j.app.answer_card(j.events.all[j.events.until("card", mark)]["id"], "no", "click")
    assert j.finish(mark).shown == ["Ek minute, main dekh raha hoon.", "Ho gaya hai. That is all."]
    time.sleep(1)
    assert len(for_piper) == before and notices(j) == [NO_HINDI]
    assert not any("\u0900" <= c <= "\u097f" for text in for_piper for c in text)


class Stopwatch:
    """Whisper, with the time that each recording took."""

    def __init__(self, whisper: Any) -> None:
        self.whisper = whisper
        self.took: list[float] = []

    def transcribe(self, samples: np.ndarray, **options: Any) -> tuple[Iterator[Any], None]:
        began = time.perf_counter()
        segments = list(self.whisper.transcribe(samples, **options)[0])         # the work is done while they are read
        self.took.append(time.perf_counter() - began)
        return iter(segments), None


def test_e20_hindi_takes_no_longer_than_english(studio: Studio) -> None:
    from openwakeword.vad import VAD
    whisper, wake, vad = Stopwatch(studio.whisper), wake_model(), VAD(str(MODELS / "wake" / "silero_vad.onnx"))
    noise = np.random.default_rng(5)

    def seconds(file: Path) -> float | None:
        """None when the wake word wasn't heard."""
        whisper.took.clear()
        sound = np.concatenate([np.zeros(int(1.5 * IN)), recording(file), np.zeros(2 * IN)])
        tape = Tape(np.clip(sound + noise.normal(0, 25, len(sound)), -32768, 32767).astype(np.int16))
        voice = listener(tape, 0.3, [], whisper=whisper, vad=vad, wake=wake)
        voice.start()
        voice.set_mic(True)
        wait_until(lambda: tape.over, 90, file.stem)
        voice.stop()
        return sum(whisper.took) if whisper.took else None

    english = sorted(t for file in sorted(RECORDINGS.glob("indian-*-[12]-1.0.wav")) if (t := seconds(file)) is not None)
    hindi = {file: t for file in sorted(RECORDINGS.glob("hindi-*-[123]-*.wav")) if (t := seconds(file)) is not None}
    usual = english[len(english) // 2]
    print(f"English {english[0]:.2f} to {english[-1]:.2f} s, Hindi {min(hindi.values()):.2f} to {max(hindi.values()):.2f} s")
    assert len(english) >= 5 and len(hindi) >= 22
    slow = {file.stem: round(t, 2) for file, t in hindi.items() if t > 2 * usual and (seconds(file) or 0) > 2 * usual}          # another program may have been busy once
    assert slow == {}, f"English took {usual:.2f} s"


def test_e20_spoken_hindi(talk: Callable[..., Talk], monkeypatch: pytest.MonkeyPatch) -> None:
    from jarvis.voice.speech import Speaker
    said, say = [], Speaker.say

    def spy(self: Any, text: str, *more: Any) -> None:
        said.append(text)
        say(self, text, *more)

    monkeypatch.setattr(Speaker, "say", spy)
    j = talk().ready()
    not_understood: list[str] = []
    for file in sorted(RECORDINGS.glob("hindi-*-[123]-*.wav"), key=lambda f: f.stem[::-1]):
        said.clear()
        mark, _ = j.hear(0.3, recording(file).astype(np.float64))
        length = len(recording(file)) / IN
        try:
            j.events.wait(lambda: j.events.find("user", mark, spoken=True) is not None or said, length + 8)
        except AssertionError:
            continue                                            # the wake word wasn't heard, see E1
        if j.events.find("user", mark, spoken=True) is None:
            wait_until(lambda: j.state == "idle" and time.monotonic() - j.events.times[-1] > 0.6, 20, "silence, not only between two sentences")
            not_understood.append(" ".join(said))
            assert notices(j) == [NO_HINDI]
        j.rest()
        if len(not_understood) == 2:
            break
    assert not_understood == [f"{SORRY} {ONLY_ENGLISH}", SORRY]


# ---------------------------------------------------------------------------------------------------------------------
# E9: its own name
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("sentence, hit", [("I am Jarvis.", False), ("Hello, this is a sentence that takes a few seconds.", True)])
def test_e09_its_own_name(talk: Callable[..., Talk], monkeypatch: pytest.MonkeyPatch, sentence: str, hit: bool) -> None:
    import openwakeword.model
    score = [0.0]
    monkeypatch.setattr(openwakeword.model, "Model", lambda *a, **k: SimpleNamespace(predict=lambda frame: {"hey_jarvis": score[0]}))
    j = talk().ready()
    mark = j.send(f"say {sentence}")
    j.events.until("state", mark, 20, state="speaking")
    wait_until(lambda: len(output(j)) > 0, 20, "the beginning of the sentence")
    score[0] = 0.9
    # Jarvis falls silent a moment before it shows that it listens, and after its own name nothing comes of the hit for a second.
    j.events.wait(lambda: j.state != "speaking", 10, "the end of the sentence")
    time.sleep(0.6)
    score[0] = 0.0
    said_to_the_end = len(output(j)) > 2 * OUT
    assert (j.events.find("state", mark, state="listening") is not None) is hit
    assert not (hit and said_to_the_end), "it was interrupted"
    j.rest()


# ---------------------------------------------------------------------------------------------------------------------
# E10: reminders
# ---------------------------------------------------------------------------------------------------------------------

class Clock:
    """The clock of the reminders. A test sets it forward."""

    def __init__(self) -> None:
        self.ahead = timedelta(0)

    def __call__(self) -> datetime:
        return datetime.now() + self.ahead


@pytest.mark.parametrize("while_", ["speaking", "window", "card", "idle", "stop"])
def test_e10_a_reminder(talk: Callable[..., Talk], studio: Studio, monkeypatch: pytest.MonkeyPatch, while_: str) -> None:
    from jarvis.brain.loop import Brain
    from jarvis.reminders import Reminders
    clock = Clock()
    made: list[Reminders] = []

    def with_clock(path: Path, on_due: Any, now: Any = None, *more: Any) -> Reminders:
        made.append(Reminders(path, on_due, clock, *more))
        return made[-1]

    def slow_to_report(**options: Any) -> Brain:
        """Between the end of a request and the report of it lies a moment in which a reminder can begin."""
        def report(*how: Any, tell: Callable[..., None] = options["on_finished"]) -> None:
            time.sleep(1)
            tell(*how)

        return Brain(**options | {"on_finished": report})

    replace_everywhere(monkeypatch, Reminders, with_clock)
    if while_ == "stop":
        replace_everywhere(monkeypatch, Brain, slow_to_report)
    j = talk().ready()
    due = (clock() + timedelta(minutes=30)).replace(second=0, microsecond=0)
    made[0].add("call the bank", due, "none")
    mark = len(j.events)
    if while_ == "speaking":
        mark = j.send("Tell me a story")
        j.events.until("state", mark, 20, state="speaking")
    elif while_ == "window":
        j.hear(studio.say("Hey Jarvis."))
        j.events.until("state", mark, 10, state="listening")
    elif while_ == "card":
        mark = open_card(j)
        j.events.until("state", mark, 20, hint=SAY)
    elif while_ == "stop":
        mark = j.send("play stall")
        j.events.until("state", mark, 20, state="thinking")
    clock.ahead = due + timedelta(seconds=1) - datetime.now()
    made[0].add("something far away", due + timedelta(days=300), "none")           # adding one wakes the thread, as a change of the clock doesn't
    changed = time.monotonic()
    at = j.events.until("reminder", mark, 5)
    shown = j.events.times[at]
    assert "call the bank" in j.events.all[at]["text"]
    assert shown - changed < 1
    busy_state = {"speaking": "speaking", "window": "listening", "card": "approval", "idle": None, "stop": None}[while_]
    if while_ == "stop":
        j.app.stop_everything()
    if while_ == "card":
        time.sleep(1.5)
        at = len(output(j))
        assert "reminder" not in studio.words(output(j))
        j.app.answer_card(j.events.all[j.events.until("card", mark)]["id"], "no", "click")
    elif busy_state:
        j.events.wait(lambda: j.state != busy_state, 30, "the end of the other thing")
        at = len(output(j))
        assert "reminder" not in studio.words(output(j)[:at])
    studio.wait_for("call the bank", j, 20)
    time.sleep(2)
    assert " ".join(studio.words(output(j))).count("call the bank") == 1
    j.events.wait(lambda: j.state == "idle", 10, "idle")
    assert [e["hint"] for e in j.events.all if e["type"] == "state"][-1] != "Anything else? No need to say my name."


def test_e10_a_reminder_waits_for_the_key(talk: Callable[..., Talk], studio: Studio, fake: FakeClaude, tmp_path: Path) -> None:
    """While the owner is busy with the key, it is only shown."""
    data, due = tmp_path / "one" / "root" / "data", datetime.now()
    data.mkdir(parents=True)
    (data / "reminders.json").write_text(json.dumps({"format": 1, "next": 2, "fired": [], "reminders": [
        {"id": "r1", "text": "call the bank", "due": f"{due:%Y-%m-%dT%H:%M}", "repeat": "none", "first": f"{due:%Y-%m-%dT%H:%M}"}]}))
    j = talk(key=None)
    j.events.until("key_panel", 0, 30, open=True)
    j.events.until("reminder", 0, 30)
    time.sleep(10)          # the big models are there already, so Jarvis could have spoken long since
    assert len(output(j)) == 0 and j.events.find("mic", 0, state="on") is None, "without a key nothing that is said could be answered"
    j.app.save_key(fake.key)
    studio.wait_for("call the bank", j, 30)
    assert j.events.find("key_panel", 0, open=False) is not None


# ---------------------------------------------------------------------------------------------------------------------
# E11, E12 and E19: switched off, or missing
# ---------------------------------------------------------------------------------------------------------------------

def test_e11_the_mic_button(talk: Callable[..., Talk], studio: Studio) -> None:
    import json
    j = talk().ready()
    mark, _ = j.hear(studio.say("Hey Jarvis."), 1.0, studio.say("What is the capital of France, and how many people live there?"))
    j.events.until("state", mark, 10, state="listening")
    time.sleep(2)
    j.app.set_mic(False)
    j.events.until("mic", mark, 2, state="off")
    j.events.wait(lambda: j.state == "idle", 5, "idle")
    time.sleep(3)
    assert j.events.find("user", mark) is None and j.calls == [] and j.hint == "The mic is off. Click the ring to talk, or type below."
    assert json.loads(j.paths.settings_file.read_text())["mic_on"] is False
    j.close()
    again = talk()
    again.events.wait(lambda: again.state == "idle", 60, "idle")
    again.hear(studio.say("Hey Jarvis, what time is it?"))
    time.sleep(5)
    assert again.events.find("mic", state="on") is None and again.calls == [] and again.hint == "The mic is off. Click the ring to talk, or type below."
    mark = len(again.events)
    again.app.set_mic(True)
    again.events.until("mic", mark, 10, state="on")
    mark, _ = again.hear(0.3, studio.say("Hey Jarvis, what time is it?"))
    assert "time" in again.user(mark)
    again.rest()


@pytest.mark.parametrize("missing, notice, listens, speaks", [
    ("piper/en_GB-vctk-medium.onnx", ("voice", "Jarvis can't speak, because a file in the folder models\\piper is missing or damaged. Answers appear on screen. "
                                               "Put the file back and start Jarvis again."), True, False),
    ("whisper-base.en/model.bin", ("listen", "Jarvis can't listen, because a file in the folder models is missing or damaged. Typing works. Put the file back "
                                             "and start Jarvis again."), False, True),
    ("wake/hey_jarvis_v0.1.onnx", ("listen", "Jarvis can't listen, because a file in the folder models is missing or damaged. Typing works. Put the file back "
                                             "and start Jarvis again."), False, True),
    ("wake/silero_vad.onnx", ("listen", "Jarvis can't listen, because a file in the folder models is missing or damaged. Typing works. Put the file back "
                                        "and start Jarvis again."), False, True),
])
def test_e12_a_missing_file(talk: Callable[..., Talk], studio: Studio, tmp_path: Path, missing: str, notice: tuple[str, str], listens: bool, speaks: bool) -> None:
    models = tmp_path / "models"
    for file in MODELS.rglob("*"):
        name = file.relative_to(MODELS).as_posix()
        if file.is_file() and name != missing:
            (models / name).parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(file, models / name)
            except OSError:                 # the temporary folder is on another drive
                shutil.copyfile(file, models / name)
    j = talk(own_models=True, start=False)
    j.may_fail = {"load-voice", "load-whisper", "load-wake", "load-vad"}
    from jarvis.app import App
    j.app = App(replace(j.env, paths=replace(j.paths, models=models)), window=True)
    j.app.bus.subscribe(j._got)
    j.app.start()
    found = j.events.all[j.events.until("notice", 0, 60)]
    assert (found["id"], found["text"]) == notice
    mark = j.send("say Good evening everybody.")
    j.events.wait(lambda: Turn(j.events.all[mark:]).shown == ["Good evening everybody."], 20, "the answer")
    if speaks:
        studio.wait_for("good evening everybody", j, 20)
        assert j.events.find("mic", state="on") is None
        assert next(e["state"] for e in reversed(j.events.all) if e["type"] == "mic") == "unavailable"
    if listens:
        j.events.until("mic", 0, 60, state="on")
        j.events.wait(lambda: j.state == "idle", 10, "idle")
        mark, _ = j.hear(0.3, studio.say("Hey Jarvis, what time is it?"))
        assert "time" in j.user(mark)
        j.finish(mark)
        assert len(studio.words(output(j))) == 0
    assert [e["id"] for e in j.events.all if e["type"] == "notice"] == [notice[0]]


def test_e19_the_voice_button(talk: Callable[..., Talk], studio: Studio) -> None:
    j = talk().ready()
    j.app.set_voice(False)
    j.events.until("voice", 0, 5, on=False)
    mark, _ = j.hear(0.3, studio.say("Hey Jarvis."), 1.5, studio.say("What time is it?"))
    assert "time" in j.user(mark)
    follow_up = j.events.until("state", mark, 15, hint="Anything else? No need to say my name.")
    assert "You said" in Turn(j.events.all[mark:]).shown[0]
    j.events.until("state", follow_up, 20, state="idle")                                    # Its answer was a question, so the owner gets 15 s to think.
    mark = open_card(j)
    opened = j.events.times[j.events.until("card", mark)]
    window = j.events.times[j.events.until("state", mark, 5, hint=SAY)]
    assert 0.2 < window - opened < 1.2
    j.hear(0.4, studio.say("Maybe."))
    j.events.until("hint", mark, 10, text="Sorry, was that a yes or a no?")
    j.events.wait(lambda: j.hint == SAY, 10, "the second window")
    j.hear(0.4, studio.say("Yes.", 64))
    assert [s for _, s in j.finish(mark, 15).steps] == ["done"]
    assert len(output(j)) == 0, "not even the chime"
    j.close()
    again = talk().ready()
    assert [e["on"] for e in again.events.all if e["type"] == "voice"][-1] is False
    again.ask("say Good evening.")
    time.sleep(1)
    assert len(output(again)) == 0
    again.app.set_voice(True)
    again.events.until("voice", 0, 5, on=True)
    again.ask("say Good evening everybody.")
    studio.wait_for("good evening everybody", again, 15)


# ---------------------------------------------------------------------------------------------------------------------
# E16 and F13
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.slow
@pytest.mark.minutes(45)
def test_e16_half_an_hour_between_two_wake_words(studio: Studio) -> None:
    """The real models, with a microphone that hands out the half hour as fast as the engine takes it."""
    from openwakeword.vad import VAD
    noise = np.random.default_rng(3).normal(0, 25, IN * 60).astype(np.int16)
    call = np.concatenate([studio.say("Hey Jarvis.").astype(np.int16), noise[:IN * 8]])
    tape = Tape(noise[:IN * 5], call, *[noise] * 30, call)
    states: list[str] = []
    voice = listener(tape, 0.3, states, whisper=studio.whisper, vad=VAD(str(MODELS / "wake" / "silero_vad.onnx")), wake=wake_model())
    voice.start()
    voice.set_mic(True)
    wait_until(lambda: len(tape.sounds) <= 31, 30, "the first minute")
    me = psutil.Process()
    before = me.memory_info().private
    while not tape.over:        # 22,500 frames of about 12 ms each. However slow the PC is at the moment, it must go on.
        taken = tape.taken
        wait_until(lambda: tape.over or tape.taken >= taken + 100, 60, "100 more frames")
    grown = me.memory_info().private - before
    voice.stop()
    windows = [n for n, s in enumerate(states) if s == "wake" and (n == 0 or states[n - 1] == "")]
    assert len(windows) == 2, states
    assert grown < 20_000_000, f"{grown / 1e6:.0f} MB more"


def test_f13_levels_while_speaking(talk: Callable[..., Talk]) -> None:
    j = talk().ready()
    mark = j.send("Tell me a story")
    j.events.until("state", mark, 20, state="speaking")
    began = time.monotonic()
    time.sleep(10)
    sounds = [sound for when, sound in j.events.levels if began <= when <= began + 10]
    values = [value for value, _ in sounds]
    assert 20 < len(values) <= 150 and all(0 <= v <= 20 and isinstance(v, int) for v in values) and max(values) > 8
    assert all(a != b for a, b in zip(sounds, sounds[1:]))
    j.rest()
    time.sleep(0.3)
    assert j.events.levels[-1][1][0] == 0


def test_audio_files_that_cannot_be_used(talk: Callable[..., Talk]) -> None:
    """Another format is a problem of the device, not a crash (7.10)."""
    j = talk(start=False)
    j.may_fail = {"sound"}
    with wave.open(str(j.audio_in), "wb") as f:
        f.setparams((2, 2, 44_100, 0, "NONE", ""))
        f.writeframes(b"\0" * 4000)
    j.app.start()
    j.events.until("mic", 0, 60, state="unavailable")
    assert j.ask("say hello").shown == ["hello"]
