"""What the speaker makes of a sentence before Piper gets it: check E22, and the interface of 1.6.

Piper needs memory with the square of a sentence's length. On 25 December one "sentence" of 200 numbers took 14 GB, and with them the owner's other programs.
Run as a program, this file reads the texts of E22 aloud with the real voice, but as fast as it can and without a sound, and prints what that took."""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import psutil
import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]

import limits                                                                                                             # noqa: E402
from helpers import PROGRAM, make_paths, wait_until                                                                       # noqa: E402
from jarvis.log import log_file, start_logging                                                                            # noqa: E402
from jarvis.voice.devices import DeviceProblem                                                                            # noqa: E402
from jarvis.voice.speech import Speaker                                                                                   # noqa: E402

MOST_SOUNDS = 200           # by the estimate of 7.5
TOO_MANY = 400              # by Piper's own count
QUIET = " .,;:!?'\"()-\u2026\u2013\u2014\u2019\u201c\u201d"
WORDS = ("the old man walked slowly along the river until he came to a small bridge where a boy was fishing with his grandfather and they talked about the weather "
         "and the price of bread and the new road that nobody wanted ")
TEXTS = {
    "200 numbers": ", ".join(f"{n:03}" for n in range(1, 201)) + ".",
    "one long word": "".join("bcdfghjklmnpqrst"[n * 7 % 16] + "aeiou"[n * 3 % 5] for n in range(1000)) + ".",
    "no full stop": (WORDS * 8)[:1500].rsplit(" ", 1)[0],
}
JAPANESE = ("\u4eca\u65e5\u306f\u671d\u304b\u3089\u96e8\u304c\u964d\u3063\u3066\u3044\u307e\u3057\u305f\u304c\u3001\u5348\u5f8c\u306b\u306a\u308b\u3068\u7a7a\u304c\u6674\u308c\u3066\u3001"
            "\u516c\u5712\u306b\u306f\u305f\u304f\u3055\u3093\u306e\u4eba\u304c\u96c6\u307e\u308a\u307e\u3057\u305f\u3002") * 5


def sounds(piece: str) -> int:
    return sum(1 if c in QUIET or c.islower() else 5 if "A" <= c <= "Z" else 10 for c in piece)


class Swallowed:
    """A loudspeaker that takes every sound at once."""

    delay = 0.0

    def __init__(self) -> None:
        self.samples = 0

    def prepare(self) -> None: ...

    def write(self, samples: np.ndarray) -> None:
        self.samples += len(samples)

    def finish(self) -> None: ...
    def abort(self) -> None: ...
    def close(self) -> None: ...


class Reader:
    """In the place of Piper: writes down what it is to read, and makes a click of it."""

    def __init__(self) -> None:
        self.texts: list[str] = []
        self.config = SimpleNamespace(num_speakers=109, sample_rate=22050)
        self.sounds_of: Callable[[str], int] = len

    def phonemize(self, text: str) -> list[list[str]]:
        return [["a"] * self.sounds_of(text)]

    def synthesize(self, text: str, *_: Any, **__: Any) -> Iterator[Any]:
        self.texts.append(text)
        yield SimpleNamespace(audio_int16_bytes=np.full(2205, 900, np.int16).tobytes())


class Reading:
    """A real Speaker between the two."""

    def __init__(self) -> None:
        self.reader, self.changes = Reader(), []
        models: Any = SimpleNamespace(voice=self.reader, loading=False, failed=[])
        self.speaker = Speaker(Swallowed(), models, 95, self.changes.append, lambda level: None)
        self.speaker.start()

    def of(self, text: str) -> list[str]:
        """The pieces of a text, in the order in which they are read."""
        before = len(self.reader.texts)
        self.speaker.say(text)
        wait_until(lambda: not self.speaker.speaking, 30, "the end of the text")
        return self.reader.texts[before:]


@pytest.fixture
def reading() -> Iterator[Reading]:
    made = Reading()
    yield made
    made.speaker.stop()


def words(text: str) -> list[str]:
    return re.sub(r"[;:,–—.!?]+(?=\s|$)", " ", text).split()


@pytest.mark.parametrize("name", TEXTS)
def test_e22_no_piece_is_long(reading: Reading, name: str) -> None:
    pieces = reading.of(TEXTS[name])
    assert len(pieces) >= 5 and max(map(sounds, pieces)) <= MOST_SOUNDS, [(sounds(p), p[:60]) for p in pieces]
    if name == "one long word":
        assert re.sub(r"\W", "", "".join(pieces)) == TEXTS[name].strip("."), "letters are missing"
    else:
        assert words(" ".join(pieces)) == words(TEXTS[name]), "words are missing, cut in two or out of order"


def test_e22_every_number_once_and_in_order(reading: Reading) -> None:
    pieces = reading.of(TEXTS["200 numbers"])
    assert [int(n) for piece in pieces for n in re.findall(r"\d+", piece)] == list(range(1, 201))
    assert pieces[0] == "001, 002, 003, 004, 005, 006," and pieces[-1] == "199, 200." and len(pieces) == 34         # "001," counts as 31, and 6 * 31 + 5 = 191


A, B, C = "a" * 9 + " ", "b" * 9 + " ", "c" * 9 + " "                # ten sounds each


@pytest.mark.parametrize("text, expected", [
    # 200 fit, 201 don't
    ("a" * 200, ["a" * 200]), ("a" * 201, ["a" * 200, "a"]), ("a" * 450, ["a" * 200, "a" * 200, "a" * 50]), ("A" * 41, ["A" * 40, "A"]), ("7" * 21, ["7" * 20, "7"]),
    ("7%" * 21, ["7%" * 10, "7%" * 10, "7%"]),
    # the last place for a breath, although more words would fit
    (A * 10 + "one, " + B * 5 + "two, " + C * 10, [(A * 10 + "one, " + B * 5 + "two,").strip(), (C * 10).strip()]),
    *[(A * 10 + f"one{mark}" + B * 15, [A * 10 + f"one{mark}".strip(), (B * 15).strip()]) for mark in ("; ", ": ", ", ", " \u2013 ", " - ", "\u2014")],
    # too early for one, or none at all: the last space
    ("one, " + A * 25, ["one, " + (A * 19).strip(), (A * 6).strip()]), (A * 25, [(A * 20).strip(), (A * 5).strip()]),
    # marks that belong to a word or a number are no place for a breath
    *[(A * 10 + word + " " + B * 15, [A * 10 + word + " " + (B * n).strip(), (B * (15 - n)).strip()]) for word, n in (("1,249.50", 3), ("21:10", 5), ("well-known", 8))],
])
def test_e22_where_a_sentence_is_cut(reading: Reading, text: str, expected: list[str]) -> None:
    assert reading.of(text) == expected


@pytest.mark.parametrize("sentence", [
    "Done, boss.", "The next train leaves at 14:05 from platform 3, and the one after that at 14:35.",
    "You have 3 meetings tomorrow: one with Dr. Patel at 9:30, one with the bank at 11, and one with your sister in the afternoon.",
    "a" * 60 + " " + "b" * 60 + "."])
def test_e22_an_ordinary_sentence_stays_whole(reading: Reading, sentence: str) -> None:
    assert reading.of(sentence) == [sentence]


@pytest.mark.parametrize("number", ["1,249.50", "21:10", "3.5", "-12.75", "2026-12-25", "50%", "1234567.89", "+91 98765 43210"])
def test_e22_a_number_is_never_cut(reading: Reading, number: str) -> None:
    """Whatever stands in front of it, so that the limit falls on every place in it."""
    for before in range(0, 40):
        text = "and so on " * 15 + "x" * before + f" costs {number} pounds, " + "and nobody knows why that is so " * 8 + "at all."
        pieces = reading.of(text)
        assert max(map(sounds, pieces)) <= MOST_SOUNDS
        whole = [n for n in number.split() if not any(n in piece for piece in pieces)]
        assert whole == [], (before, pieces)


def test_e22_with_many_kinds_of_long_text(reading: Reading) -> None:
    """Texts that nobody has thought of. Every one of them has to come out complete."""
    chance = np.random.default_rng(25)
    parts = ["word", "a", "12", "3,5", "1999", "it's", "well-known", "x" * 90, "7" * 70, "(or not)", "\"so\"", "£9.99", "@", "—", "–", "10:30", "no.", "A.B.C"]
    joins = [" ", " ", " ", ", ", "; ", ": ", " – ", "—", "...", "/"]
    for _ in range(150):
        text = "".join(str(chance.choice(parts)) + str(chance.choice(joins)) for _ in range(int(chance.integers(1, 120))))
        pieces = reading.of(text)
        assert all(sounds(p) <= MOST_SOUNDS for p in pieces), text
        kept = re.sub(r"[^A-Za-z0-9]", "", "".join(pieces))
        assert kept == re.sub(r"[^A-Za-z0-9]", "", text), text


@pytest.fixture
def logged(tmp_path: Path) -> Iterator[Callable[[], str]]:
    """What Jarvis has written into its log."""
    loggers = [logging.getLogger("jarvis"), logging.getLogger()]
    before = [(logger.handlers, logger.level) for logger in loggers]
    paths = make_paths(tmp_path)
    paths.logs.mkdir(parents=True, exist_ok=True)
    start_logging(paths, False)
    yield lambda: log_file(paths).read_text("utf-8")
    for logger, (handlers, level) in zip(loggers, before, strict=True):
        for handler in set(logger.handlers) - set(handlers):
            handler.close()
        logger.handlers = handlers
        logger.setLevel(level)


def test_e22_what_has_too_many_sounds_after_all_is_left_out(reading: Reading, logged: Callable[[], str]) -> None:
    """The estimate can be wrong. Piper's own count decides."""
    reading.reader.sounds_of = lambda text: TOO_MANY + ("strange" in text)
    assert reading.of("This is fine.") == ["This is fine."]
    assert "long-sentence" not in logged()
    assert reading.of("This is strange.") == []
    assert reading.of("And this is fine again.") == ["And this is fine again."]
    assert len(re.findall(r"problem .*where=long-sentence", logged())) == 1 and "strange" not in logged()


GREEK = "\u03a3\u03ae\u03bc\u03b5\u03c1\u03b1"                            # "today"
RUSSIAN = "\u0421\u0435\u0433\u043e\u0434\u043d\u044f \u0438\u0434\u0451\u0442 \u0434\u043e\u0436\u0434\u044c."


@pytest.mark.parametrize("text, said", [
    # the voice would read "Japanese letter, Japanese letter"
    ("Good morning is \u304a\u306f\u3088\u3046\u3054\u3056\u3044\u307e\u3059, ohay\u014d gozaimasu.", ["Good morning is ohay\u014d gozaimasu."]),
    (JAPANESE, []), (RUSSIAN, []), (GREEK + ".", []), ("\u4eca\u5929\u4e0b\u96e8\u3002", []), ("\u0647\u0637\u0644 \u0627\u0644\u0645\u0637\u0631.", []),
    ("\uc548\ub155\ud558\uc138\uc694.", []), ("\u05e9\u05dc\u05d5\u05dd.", []), ("\u0e2a\u0e27\u0e31\u0e2a\u0e14\u0e35.", []), ("\u0928\u092e\u0938\u094d\u0924\u0947.", []),
    ("In Russian that is \u0434\u043e\u0436\u0434\u044c or dozhd.", ["In Russian that is or dozhd."]),
    ("Here it is: \u6771\u4eacTower is in Tokyo.", ["Here it is: is in Tokyo."]),
    (f"The word {GREEK} has six letters.", ["The word has six letters."]),
    # Latin letters of any language, single Greek ones, and signs
    *[(text, [text]) for text in (
        "\u00dcbermorgen f\u00e4hrt Zo\u00eb nach S\u00e3o Paulo.", "Na\u00efve P\u00f3r and \u0141\u00f3d\u017a are names.", "Vi\u1ec7t Nam is a country.",
        "The value of \u03c0 is about 3.14.", "Alpha is \u03b1, and beta is \u03b2.", "It is 5 \u00b5m wide.", "It is 5 \u03bcm wide.", "It has 20 \u03a9 or 10 k\u03a9.",
        "It costs 5 \u20ac or 400 \u20b9.", "It is 20 \u00b0C outside.")],
])
def test_e22_only_latin_letters_are_read(reading: Reading, text: str, said: list[str]) -> None:
    assert reading.of(text) == said


def test_e22_a_stop_forgets_the_rest(reading: Reading) -> None:
    """The pieces of a sentence belong together: after a stop none of them is read any more."""
    reading.speaker.pause(True)
    reading.speaker.say(TEXTS["no full stop"])
    assert reading.speaker.speaking
    reading.speaker.hush()
    reading.speaker.pause(False)
    before = len(reading.reader.texts)
    assert reading.of("And now something else.") == ["And now something else."] and len(reading.reader.texts) == before + 1
    assert not reading.speaker.speaking


def test_the_trouble_is_over_when_a_sentence_was_heard(reading: Reading) -> None:
    """10.2: the notice about the loudspeaker goes. It isn't enough that something could be opened."""
    told: list[str] = []
    speaker, loudspeaker = reading.speaker, reading.speaker._loudspeaker
    speaker.on_trouble = told.append
    works = {"write": True, "finish": True}

    def use(name: str) -> Callable[..., None]:
        def do(*_: np.ndarray) -> None:
            if not works[name]:
                raise DeviceProblem("No sound.")
        return do

    loudspeaker.write, loudspeaker.finish = use("write"), use("finish")     # type: ignore[method-assign]
    reading.of("One.")
    assert told == [] and speaker.will_be_heard
    works["write"] = False
    reading.of("Two."), reading.of("Three.")
    assert told == ["No sound."] and not speaker.will_be_heard
    works["write"], works["finish"] = True, False
    reading.of("Four.")
    assert told == ["No sound."] and not speaker.will_be_heard
    works["finish"] = True
    reading.of("Five."), reading.of("Six.")
    assert told == ["No sound.", ""] and speaker.will_be_heard


@pytest.mark.slow
@pytest.mark.voice
@pytest.mark.minutes(20)
def test_e22_the_memory_it_takes() -> None:
    """In a process of its own, because one that has read a long text already may have kept the memory."""
    ran = subprocess.run([sys.executable, __file__], capture_output=True, text=True, timeout=1100, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert ran.returncode in (0, 139, 0xC0000005) and ran.stdout.strip(), ran.stderr[-2000:]
    found = json.loads(ran.stdout.strip().splitlines()[-1])
    print(found)
    assert found.keys() == {*TEXTS, "Japanese"}
    for name, took in found.items():
        assert took["seconds of sound"] > 30 if name in TEXTS else took["seconds of sound"] == 0, (name, took)
        assert took["more MB"] <= 300, (name, took)


def main(say: Callable[..., None] = print) -> None:
    limits.hold()
    from jarvis.voice.models import Models
    models = Models(PROGRAM / "models")
    models.load(lambda: None)
    assert models.failed == [], models.failed
    mouth, me = Swallowed(), psutil.Process()
    speaker = Speaker(mouth, models, 95, lambda on: None, lambda level: None)
    speaker.start()

    def read(text: str) -> None:
        speaker.say(text)
        while speaker.speaking:
            time.sleep(0.02)

    read("Good evening. Everything is ready.")
    before, most, found = me.memory_info().private, 0, {}

    def look() -> None:
        nonlocal most
        while True:
            most = max(most, me.memory_info().private)
            time.sleep(0.01)

    threading.Thread(target=look, daemon=True).start()
    for name, text in {**TEXTS, "Japanese": JAPANESE}.items():
        began, samples = time.monotonic(), mouth.samples
        most = 0
        read(text)
        found[name] = {"more MB": round((most - before) / limits.MB), "seconds of sound": round((mouth.samples - samples) / 22050), "seconds": round(time.monotonic() - began)}
    say(json.dumps(found), flush=True)


if __name__ == "__main__":
    main()
