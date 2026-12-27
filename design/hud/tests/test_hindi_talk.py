"""Hindi and Hinglish in a running Jarvis: K6 to K16 and K18 of docs/FEATURE-2-HINDI.md, with the stand-ins for Claude and ElevenLabs.

What needs no conversation is in test_hindi_words.py, and K14 in Latin letters in test_conversation.py. Tests with `talker` play sound into files and take as long as speaking does;
those with `jarvis` have no sound at all. K19 to K21 need the owner."""
from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from fake_elevenlabs import FakeElevenLabs
from helpers import HINDI, wait_until
from hindi_lines import COUNTDOWN, DONE, NOT_HEARD, ONE_MOMENT, ONLY_ENGLISH, PC_STAYS_ON, PROBLEMS, YES_OR_NO, hindi, nfc
from jarvis.app import App
from jarvis.brain.loop import Brain
from jarvis.language import has_devanagari, language_of
from jarvis.tools.registry import ToolBox
from jarvis.voice.text import speakable, split_sentences
from running import Jarvis, RecordingSpeaker, SilentVoice, last_words
from talking import CALL, CHOSEN, Piper, Talker, WakeWord
from test_problems import SPEC_PROBLEMS

SORRY, WHICH = "Sorry, I didn't catch that.", "Sorry, was that a yes or a no?"
STAYS_ON, KNOWS = "I didn't catch that, so the PC stays on.", "I only understand spoken English right now."
COPIED = ("I'd need to read what you last copied. Shall I?", nfc(hindi("`look_at_screen`", 1)))
A_SCRIPT = ("I'd need to run a small script for that. Shall I?", nfc(hindi("`run_powershell`")))
NOTICE = ("Without ElevenLabs, Jarvis can only talk in English: it understands spoken English, and reads only English aloud. Typing works in any language, and the answer is "
          "on the screen. To talk in Hindi or another language, set up ElevenLabs.")
FULL = {"model_id": "scribe_v3", "file_format": "pcm_s16le_16", "tag_audio_events": "false"}
LISTENS_FOR = {"both": {"language_code": "hi", "secondary_language_codes": "en"}, "en": {"language_code": "en"}, "hi": {"language_code": "hi"}}
ANSWER_FIRST = "Answer the card first: type yes or no, or press Esc for no."
ANSWER_IN_LOG = r" card tool=\S+ level=\S+ answer=(\w+)"
CLIPBOARD, SCRIPT = "call read_clipboard {}", 'call run_powershell {"script": "Get-Date", "purpose": "x"}'


# What the owner does. A command for the fake Claude, such as "call read_clipboard {}", looks like English. Sent with spoken=True, it leaves the last language as it is,
# because only the engine follows words that were spoken.

def last_is_hindi(j: Jarvis) -> None:
    """The owner types something in Hinglish, and the answer is over."""
    j.finish(j.send("say kya haal hai"))
    if isinstance(j, Talker):
        silence(j)


def silence(j: Talker) -> None:
    """Ends the reply and the window after it."""
    j.app.stop_everything()
    j.events.wait(lambda: j.state == "idle", 10, "silence")
    j.events.quiet()


def ask(j: Talker, words: int = 12) -> int:
    """The owner says the name and a question. Gives back the place in the events."""
    j.events.quiet()
    mark = len(j.events)
    j.hear(4, CALL, j.speech(words), 14)
    return mark


def asked(j: Talker, mark: int) -> tuple[str, str]:
    """What the window shows of it, and what Claude is told about where the words come from. Both have to get the same words."""
    shown = j.events.all[j.events.until("user", mark, 20, spoken=True)]["text"]
    j.events.until("reply_text", mark, 20)
    source, words = told(j)
    assert words == shown
    return shown, source


def told(j: Jarvis) -> tuple[str, str]:
    """The third line of the context block, and the owner's words."""
    context, words = j.bodies[-1]["messages"][-1]["content"][:2]
    return context["text"].splitlines()[2], words["text"]


def aloud(j: Talker) -> list[str]:
    """Everything that ElevenLabs or Piper was asked to say, in no particular order."""
    return [*j.piper.texts, *(request["body"]["text"] for request in j.eleven.of("speak") if request["body"])]


def until_said(j: Talker, line: str, times: int = 1) -> None:
    j.events.wait(lambda: aloud(j).count(line) >= times, 20, f"{line} ({times})")


def in_order(j: Talker, since: int = 0) -> list[tuple[str, str | None]]:
    """What ElevenLabs was asked to say, and in which language."""
    return [(request["body"]["text"], request["body"].get("language_code")) for request in j.eleven.of("speak")[since:]]


def reply(j: Talker, text: str) -> int:
    """A typed request whose answer is this text, until it has been said. Gives back where its events begin."""
    mark = j.send(f"say {text}")
    j.events.until("state", mark, 30, state="speaking")
    j.wait_until_silent()
    return mark


def open_card(j: Talker, call: str = CLIPBOARD) -> int:
    """A card whose line has been said, so that an answer can come. Gives back where the events of the request begin."""
    mark = j.send(call, spoken=True)
    at = j.events.until("card", mark, 10)
    j.events.until("state", at, 20, state="approval", hint="Say yes or no, or choose on the card.")
    time.sleep(0.8)                     # a yes in the first 0.7 s doesn't count
    return mark


def answer_of(j: Jarvis, mark: int) -> str:
    """How the card was answered, or "" while it is open. The window isn't told, so this comes from the log, a moment later."""
    if j.events.find("card_close", mark) is None:
        return ""
    closed = sum(event["type"] == "card_close" for event in j.events.all)
    j.events.wait(lambda: len(re.findall(ANSWER_IN_LOG, j.log)) >= closed, 5, "the answer in the log")
    return re.findall(ANSWER_IN_LOG, j.log)[-1]


def about_hindi(j: Jarvis) -> list[dict[str, Any]]:
    """Every time that the notice has appeared."""
    return [event for event in j.events.all if event["type"] == "notice" and event["id"] == "hindi"]


def voice_lines(j: Jarvis) -> list[str]:
    return [line for line in j.log.splitlines() if re.search(r"\bvoice\b.*=", line)]


@pytest.fixture(autouse=True)
def no_hindi_for_the_built_in_voice(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """It would read out the names of the letters, or Hinglish as if it were English. This holds in every test here."""
    got: list[str] = []
    synthesize = Piper.synthesize

    def note(self: Piper, text: str, *more: Any, **named: Any) -> Any:
        got.append(text)
        return synthesize(self, text, *more, **named)

    monkeypatch.setattr(Piper, "synthesize", note)
    yield
    assert [text for text in got if has_devanagari(text) or language_of(text) == "hi"] == []


@pytest.fixture
def given(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    """What Jarvis gives its voice: each text, and with Hindi what the built-in voice says instead."""
    texts: list[tuple[str, ...]] = []
    for part, name in ((RecordingSpeaker, "say"), (SilentVoice, "announce")):
        def note(self: Any, *said: str, before: Any = getattr(part, name), **named: str) -> None:
            texts.append((*said, *named.values()))
            before(self, *said, **named)

        monkeypatch.setattr(part, name, note)
    return texts


# ---------------------------------------------------------------------------------------------------------------------
# K6 and K7: what is heard, and what Claude is told
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("languages", LISTENS_FOR)
def test_k07_what_elevenlabs_listens_for(talker: Callable[..., Talker], eleven: FakeElevenLabs, languages: str) -> None:
    j = talker(settings=CHOSEN | {"language": languages}).ready()
    # The ज़ of the third one is one sign, that of the fourth two. Both have to stay as they are.
    for words in ("Chrome खोलो", "Spotify बंद करो, और 7 बजे उठा देना।", "\u095bरा calculator खोलो", "\u091c\u093cरा calculator खोलो", "Open Chrome, please."):
        eleven.hears(words)
        assert asked(j, ask(j)) == (words, "Input: spoken")
        assert eleven.of("hear")[-1]["body"] == FULL | LISTENS_FOR[languages]
        silence(j)
    # It turns the full form down. The other one names no language.
    eleven.plan("hear", "field")
    eleven.hears("Chrome खोलो")
    assert asked(j, ask(j)) == ("Chrome खोलो", "Input: spoken")
    assert eleven.of("hear")[-1]["body"] == {"model_id": "scribe_v3"} and j.whisper.recordings == [] and j.notices == {} and about_hindi(j) == []
    silence(j)


def test_k06_typed_words_and_a_second_opinion(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    j.finish(j.send("say चलो देखते हैं।"))
    assert told(j) == ("Input: typed", "say चलो देखते हैं।")
    # ElevenLabs finds no words in English speech, so it is Whisper that has them.
    eleven.plan("hear", "silence")
    j.whisper.words.append("what is on my screen")
    reply(j, "All of this is in English now.")
    assert asked(j, ask(j)) == ("what is on my screen", "Input: spoken, English only")
    silence(j)
    # What Whisper has made of it isn't English. ElevenLabs can hear, so nobody has to be told that only English works.
    eleven.plan("hear", "silence")
    j.whisper.words.append("Kitna ho gaya")
    mark = ask(j)
    until_said(j, SORRY)
    silence(j)
    assert j.events.find("user", mark) is None and KNOWS not in aloud(j) and about_hindi(j) == []


@pytest.mark.parametrize("languages, source", [("both", "Input: spoken, English only"), ("hi", "Input: spoken, English only"), ("en", "Input: spoken")])
def test_k06_words_from_whisper(talker: Callable[..., Talker], languages: str, source: str) -> None:
    j = talker(voice_key=None, settings=CHOSEN | {"language": languages}).ready("Voice: built-in")
    j.whisper.words.append("what time is it")
    assert asked(j, ask(j)) == ("what time is it", source)
    silence(j)
    j.finish(j.send("say that is all"))
    assert told(j)[0] == "Input: typed"


# ---------------------------------------------------------------------------------------------------------------------
# K8: ElevenLabs speaks Hindi
# ---------------------------------------------------------------------------------------------------------------------

REPLIES: list[tuple[str, list[tuple[str, str | None]]]] = [
    ("हो गया। फ़ाइल Documents में है।", [("हो गया।", "hi"), ("फ़ाइल Documents में है।", "hi")]),
    ("Ho gaya hai. File Documents mein hai.", [("Ho gaya hai.", "hi"), ("File Documents mein hai.", "hi")]),
    ("All of it is done. The file is in Documents.", [("All of it is done.", None), ("The file is in Documents.", None)]),
    ("Ho gaya. The file is in Documents.", [("Ho gaya.", "hi"), ("The file is in Documents.", None)]),
    ("बैटरी 82% है। Alarm 7:30 baje ka hai.", [("बैटरी बयासी प्रतिशत है।", "hi"), ("Alarm साढ़े सात बजे ka hai.", "hi")]),
    ("The word नमस्ते means hello. ठीक है?", [("The word नमस्ते means hello.", None), ("ठीक है?", "hi")]),
]


def test_k08_each_sentence_in_its_language(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    for text, expected in REPLIES:
        since, before = len(eleven.of("speak")), len(j.output())
        mark = reply(j, text)
        assert in_order(j, since) == [(nfc(sentence), code) for sentence, code in expected], text
        assert j.heard(before) == [f"E{since + n}" for n in range(len(expected))]
        assert "".join(event["text"] for event in j.events.all[mark:] if event["type"] == "reply_text") == text, "the window keeps digits and spelling"
    assert j.piper.texts == [] and j.notices == {} and about_hindi(j) == []
    # What was said before goes along, as in every request.
    [first, second] = [request["body"] for request in eleven.of("speak")[:2]]
    assert "previous_text" not in first and second["previous_text"] == first["text"]


def test_k08_the_modest_form_names_no_language(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    eleven.plan("speak", "field")
    reply(j, "हो गया। फ़ाइल मिल गई।")
    assert [sorted(request["body"]) for request in eleven.of("speak")] == [["apply_text_normalization", "language_code", "model_id", "text"], *[["model_id", "text"]] * 2]
    assert j.heard() == ["E1", "E2"] and j.notices == {}


@pytest.mark.parametrize("text, cut", [
    ("मैं जार्विस हूँ, और आपके कंप्यूटर पर आपकी मदद करने के लिए हर वक़्त यहीं पर हूँ।", False), ("मैं आपके कंप्यूटर पर आपकी मदद करने के लिए हर वक़्त यहीं पर बैठा हुआ हूँ, जी हाँ।", True),
], ids=["with its name", "without its name"])
def test_k08_its_own_name(talker: Callable[..., Talker], monkeypatch: pytest.MonkeyPatch, text: str, cut: bool) -> None:
    """The wake model hears the name in everything. Jarvis may only take that for a call when it can't be its own voice."""
    hears = threading.Event()
    monkeypatch.setattr(WakeWord, "predict", lambda self, frame, *_, **__: {"hey_jarvis": 0.9 if hears.is_set() else 0.0})
    j = talker().ready()
    mark = j.send(f"say {text}")
    at = j.events.until("state", mark, 20, state="speaking")
    wait_until(lambda: j.output().any(), 5, "its voice")
    hears.set()
    if cut:
        j.events.until("state", at, 5, state="listening")
        hears.clear()
        silence(j)
        return
    while j.state == "speaking":
        time.sleep(0.01)
    hears.clear()
    time.sleep(0.5)
    assert [event["state"] for event in j.events.all[at:] if event["type"] == "state"] == ["speaking", "idle"] and j.heard() == ["E0"]


# ---------------------------------------------------------------------------------------------------------------------
# K9: without ElevenLabs
# ---------------------------------------------------------------------------------------------------------------------

def test_k09_the_notice_is_the_one_of_the_document() -> None:
    assert f'"{NOTICE}" Button: "Open the voice panel"' in HINDI


def silent_reply(j: Talker, text: str) -> None:
    """A reply of which nothing may be heard, and Jarvis may not even seem to speak."""
    before = len(j.piper.texts), len(j.output())
    mark = j.send(f"say {text}")
    assert j.finish(mark).shown == [text]
    time.sleep(0.7)
    assert j.events.find("state", mark, state="speaking") is None and (len(j.piper.texts), len(j.output())) == before


def test_k09_hindi_is_only_shown(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker(voice_key=None).ready("Voice: built-in")
    silent_reply(j, "Ho gaya hai. File mil gayi hai. The file is in Documents.")
    [notice] = about_hindi(j)
    assert (notice["text"], notice["action"], notice["action_label"]) == (NOTICE, "voice_panel", "Open the voice panel")
    silent_reply(j, "हाँ, कल सुबह। 10 बजे ठीक रहेगा। See you then.")
    before = len(j.piper.texts)
    reply(j, "Now I speak English again. This is the second sentence.")
    assert j.piper.texts[before:] == ["Now I speak English again.", "This is the second sentence."]
    # An English beginning is heard, and with the first Hindi sentence it ends, because half an answer makes no sense.
    before = len(j.piper.texts)
    reply(j, "Here is the file you wanted. Ho gaya hai. This one stays silent, too.")
    assert j.piper.texts[before:] == ["Here is the file you wanted."]
    # A card has to be heard.
    last_is_hindi(j)
    before = len(j.piper.texts)
    mark = open_card(j)
    assert " ".join(j.piper.texts[before:]) == COPIED[0]
    silence(j)
    assert answer_of(j, mark) == "stopped"
    assert about_hindi(j) == [notice] and eleven.requests == []


def test_k09_the_notice_goes_with_a_key(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker(voice_key=None, settings={}).ready("Voice: built-in")
    silent_reply(j, "हो गया।")
    assert len(about_hindi(j)) == 1
    mark = len(j.events)
    j.app.open_voice_panel()
    j.app.save_voice_key(eleven.key)
    j.events.until("notice_clear", mark, 20, id="hindi")
    j.events.until("voice_used", mark, 20)
    j.app.close_voice_panel()
    since = len(eleven.of("speak"))
    reply(j, "फ़ाइल मिल गई।")
    assert in_order(j, since) == [(nfc("फ़ाइल मिल गई।"), "hi")]
    # The owner goes back to the built-in voice. It has been explained already.
    j.app.open_voice_panel()
    j.events.wait(lambda: j.panel.get("voices"), 10, "the voices")
    mark = len(j.events)
    j.app.use_built_in_voice()
    j.events.until("voice_used", mark, 10, text="Voice: built-in")
    j.app.close_voice_panel()
    silent_reply(j, "अब फिर से सिर्फ़ स्क्रीन पर।")
    assert len(about_hindi(j)) == 1


@pytest.mark.parametrize("options, has_button", [
    ({"settings": CHOSEN | {"voice_service": "built-in"}}, True), ({"voice_key": None, "settings": {}, "more": {"JARVIS_ELEVENLABS_URL": ""}}, False),
], ids=["the built-in voice is chosen", "a trial run without the address"])
def test_k09_when_elevenlabs_isnt_set_up(talker: Callable[..., Talker], eleven: FakeElevenLabs, options: dict[str, Any], has_button: bool) -> None:
    j = talker(**options)
    j.events.until("mic", 0, 60, state="on")
    silent_reply(j, "हो गया। फ़ाइल मिल गई।")
    [notice] = about_hindi(j)
    assert notice["text"] == NOTICE and (notice["action"], notice["action_label"]) == (("voice_panel", "Open the voice panel") if has_button else ("", ""))
    assert eleven.requests == []


def test_k09_with_the_voice_switched_off(talker: Callable[..., Talker]) -> None:
    """Nobody expects to hear anything, so there is nothing to explain."""
    j = talker(voice_key=None).ready("Voice: built-in")
    j.app.set_voice(False)
    silent_reply(j, "हो गया।")
    assert about_hindi(j) == []
    j.app.set_voice(True)
    silent_reply(j, "अब यह सुनाई देना चाहिए।")
    assert len(about_hindi(j)) == 1


# ---------------------------------------------------------------------------------------------------------------------
# K10: ElevenLabs fails in the middle of Hindi
# ---------------------------------------------------------------------------------------------------------------------

TROUBLE = "ElevenLabs has a problem on its side, so Jarvis speaks with its built-in voice{} for now. It tries again by itself."


def test_k10_an_outage(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    eleven.plan("speak", "fine", "broken", "broken")
    reply(j, "हो गया। फ़ाइल मिल गई। अब उसे खोल रहा हूँ।")
    time.sleep(1)
    assert j.heard() == ["E0"] and j.piper.texts == []
    assert {name: notice["text"] for name, notice in j.notices.items()} == {"elevenlabs-speak": TROUBLE.format(" and in English only")} and about_hindi(j) == []
    # During the rest a reply in Hindi is silent, and one in English is heard.
    silent_reply(j, "हो गया।")
    reply(j, "This one is in English.")
    assert j.piper.texts == ["This one is in English."] and about_hindi(j) == []


def test_k10_at_the_line_of_a_card(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    last_is_hindi(j)
    since = len(eleven.of("speak"))
    eleven.plan("speak", "broken", "broken")
    open_card(j)
    assert in_order(j, since)[0][1] == "hi" and " ".join(j.piper.texts) == COPIED[0]
    assert list(j.notices) == ["elevenlabs-speak"] and about_hindi(j) == []
    silence(j)


def test_k10_other_outages(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """Listening alone, and both."""
    j = talker().ready()
    eleven.plan("hear", "late")
    j.whisper.words.append("what is the weather like")
    asked(j, ask(j))
    assert j.notices["elevenlabs-hear"]["text"] == "ElevenLabs is answering too slowly, so Jarvis listens on this PC and in English only for now. It tries again by itself."
    silence(j)
    eleven.plan("speak", "bad_key")
    reply(j, "This one is in English.")
    assert j.notices["elevenlabs"]["text"] == ("ElevenLabs no longer accepts your key, so Jarvis speaks and listens without it and in English only. Create a new key and paste it in "
                                               "the voice panel.")


# ---------------------------------------------------------------------------------------------------------------------
# K11: ElevenLabs isn't sure, or finds no words
# ---------------------------------------------------------------------------------------------------------------------

def test_k11_words_that_it_isnt_sure_of(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """A noise becomes words in Hindi, too, and nobody has said those. Nobody else could check them, either."""
    j = talker().ready()
    eleven.plan("hear", "hindi_unsure")
    mark = ask(j)
    until_said(j, SORRY)
    assert j.events.find("user", mark) is None and j.whisper.recordings == [] and j.calls == []
    silence(j)


def test_k11_no_words_seven_times(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    eleven.plan("hear", *["hindi_silence"] * 7)
    for n in range(1, 7):
        assert "elevenlabs-hear" not in j.notices, n
        mark = ask(j)
        until_said(j, SORRY, n)
        assert j.events.find("user", mark) is None and j.whisper.recordings == []
        silence(j)
    assert [request["body"] for request in eleven.of("hear")] == [FULL | LISTENS_FOR["both"]] * 3 + [{"model_id": "scribe_v3"}] * 3
    j.whisper.words.append("what time is it")
    assert asked(j, ask(j)) == ("what time is it", "Input: spoken, English only")
    assert len(eleven.of("hear")) == 6 and len(j.whisper.recordings) == 1
    assert {name: notice["text"] for name, notice in j.notices.items()} == {
        "elevenlabs-hear": "Jarvis can't use what ElevenLabs sends back, so it listens on this PC and in English only until the next start."}
    silence(j)


def test_k11_words_in_between(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """Only three in a row say that something is wrong. And a noise without words says nothing."""
    j = talker().ready()
    eleven.plan("hear", "hindi_silence", "hindi_silence", "fine", "hindi_silence", "hindi_silence", "fine")
    for n in range(6):
        mark = ask(j)
        j.events.wait(lambda: j.events.find("user", mark, spoken=True) is not None or aloud(j).count(SORRY) == n + 1 - n // 3, 20, "an answer or an apology")
        silence(j)
    assert all(request["body"] == FULL | LISTENS_FOR["both"] for request in eleven.of("hear")) and len(eleven.of("hear")) == 6 and j.notices == {} and j.whisper.recordings == []


def test_k11_a_short_noise(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """Fewer than four frames of speech don't prove that there have been words, so they don't count against the form of the request."""
    j = talker().ready()
    eleven.plan("hear", *["hindi_silence"] * 4)
    for n in range(1, 5):
        open_card(j)
        j.hear(j.speech(3), 14)
        until_said(j, WHICH, n)
        silence(j)
    assert [request["body"] for request in eleven.of("hear")] == [FULL | LISTENS_FOR["both"]] * 4 and j.whisper.recordings == [] and j.notices == {}


# ---------------------------------------------------------------------------------------------------------------------
# K12: Whisper, while the owner talks in Hindi
# ---------------------------------------------------------------------------------------------------------------------

def test_k12_the_first_words_are_hindi(talker: Callable[..., Talker]) -> None:
    """Nothing has been typed or said before that would tell the language."""
    j = talker(voice_key=None).ready("Voice: built-in")
    for n, expected in enumerate(([SORRY, KNOWS], [SORRY], [SORRY])):
        j.whisper.words.append("Kya haal hai")
        mark, said = ask(j), len(j.piper.texts)
        j.events.wait(lambda: len(j.piper.texts) >= said + len(expected), 20, "what Jarvis says about it")
        j.wait_until_silent()
        silence(j)
        assert j.piper.texts[said:] == expected and j.events.find("user", mark) is None, n
    assert [notice["text"] for notice in about_hindi(j)] == [NOTICE] and j.calls == []


def test_k12_a_follow_up_closes_without_a_word(talker: Callable[..., Talker]) -> None:
    """Nobody has called Jarvis in it, so it may have been meant for somebody else."""
    j = talker(voice_key=None).ready("Voice: built-in")
    j.whisper.words += ["what time is it", "Kitna ho gaya"]
    mark = ask(j)
    asked(j, mark)
    at = j.events.until("state", mark, 30, state="listening", hint="Anything else? No need to say my name.")
    said, asked_before = len(j.piper.texts), len(j.calls)
    j.hear(3, j.speech(12), 14)
    j.events.until("state", at + 1, 20, state="idle")
    time.sleep(1)
    assert len(j.whisper.recordings) == 2 and len(j.piper.texts) == said and len(j.calls) == asked_before


def test_k12_what_whisper_makes_of_hindi(talker: Callable[..., Talker]) -> None:
    j = talker(voice_key=None).ready("Voice: built-in")
    last_is_hindi(j)
    asked_before = len(j.calls)
    notices_before = len(about_hindi(j))
    assert notices_before == 1, "the answer in Hinglish has been left out"
    explained = False
    for words, logprob in (("Kitna ho gaya", -0.3), ("Can you do the guy", -0.8), ("Can you do the guy", -0.71), ("खोल दो", -0.1)):
        j.whisper.words.append(words)
        j.whisper.logprob = logprob
        said = len(j.piper.texts)
        mark = ask(j)
        expected = [SORRY] if explained else [SORRY, KNOWS]
        explained = True
        j.events.wait(lambda: len(j.piper.texts) >= said + len(expected), 20, "what Jarvis says about it")
        silence(j)
        assert j.piper.texts[said:] == expected and j.events.find("user", mark) is None, (words, logprob)
    assert len(j.calls) == asked_before and len(about_hindi(j)) == 1
    # A no and a stop count however they were heard.
    j.whisper.logprob = -0.9
    for words, answer in (("Nahi.", "no"), ("Stop.", "stopped"), ("Ruko.", "stopped"), ("No.", "no")):
        j.whisper.words.append(words)
        mark = open_card(j)
        j.hear(j.speech(8), 14)
        j.events.until("card_close", mark, 15)
        assert answer_of(j, mark) == answer, words
        silence(j)
    # Good English gets through, also in the middle of Hindi.
    for logprob, words in ((-0.3, "What time is it?"), (-0.69, "Open the calendar")):
        j.whisper.words.append(words)
        j.whisper.logprob = logprob
        assert asked(j, ask(j)) == (words, "Input: spoken, English only")
        silence(j)
    # It never changes the last language. Typing does, and then Whisper needs to be only as sure as ever.
    j.whisper.words.append("Can you do the guy")
    j.whisper.logprob = -0.8
    ask(j)
    until_said(j, SORRY, 5)
    silence(j)
    j.finish(j.send("say that is all for now"))
    silence(j)
    j.whisper.words.append("Can you do the guy")
    assert asked(j, ask(j)) == ("Can you do the guy", "Input: spoken, English only")
    silence(j)
    taken = [line for line in voice_lines(j) if "taken_for_hindi" in line]
    assert len(taken) >= 11 and "taken_for_hindi=true" in "".join(taken) and "taken_for_hindi=false" in "".join(taken)
    assert "Kitna" not in j.log and "calendar" not in j.log and "खोल" not in j.log


# ---------------------------------------------------------------------------------------------------------------------
# K13 and K14: a stop, and answers at a card
# ---------------------------------------------------------------------------------------------------------------------

STORY = "यह एक बहुत लंबी कहानी है, जो तब तक चलती रहती है जब तक कोई उसे बीच में रोक नहीं देता।"


def test_a_spoken_stop_in_the_middle_of_a_reply(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """While ElevenLabs reads out something in Hindi. What is heard of the name can be anything."""
    j = talker().ready()
    for n, words in enumerate(("हे जार्विस, रुको।", "बस, चुप हो जाओ।", "Jarvis, रहने दो।", "सर्विस, रुको।", "yaar bas")):
        eleven.hears(words)
        mark = j.send(f"say {STORY} {STORY}")
        j.events.until("state", mark, 20, state="speaking")
        j.hear(2, CALL, j.speech(6), 13)
        eleven.wait(lambda: len(eleven.of("hear")) == n + 1, 15)
        j.events.wait(lambda: j.state == "idle", 10, "silence")
        size = len(j.output())
        time.sleep(1)
        assert len(j.output()) == size and [event["text"] for event in j.events.all[mark:] if event["type"] == "user"] == [f"say {STORY} {STORY}"], words


def test_what_stands_before_band_karo_has_to_stop(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """Said while Jarvis talks: it is about the song, and not about Jarvis."""
    j = talker().ready()
    eleven.hears("गाना बंद करो।")
    mark = j.send(f"say {STORY} {STORY}")
    j.events.until("state", mark, 20, state="speaking")
    j.hear(2, CALL, j.speech(14), 13)
    j.events.until("user", mark, 30, text="गाना बंद करो।")


def test_typed_stops(jarvis: Callable[..., Jarvis]) -> None:
    j = jarvis()
    for n, words in enumerate(("ruko", "bas kr", "रहने दो", "रुको।", "chup"), 1):
        mark = j.send("play slow", spoken=True)
        j.events.until("reply_text", mark)
        at = j.send(words)
        j.events.until("accepted", at)
        turn = j.finish(mark)
        assert [event["text"] for event in turn.of("user")] == ["play slow"] and len(j.calls) == n, words


ANSWERS = [         # what ElevenLabs hears; how sure it is of the least certain word; what comes of it; "" means that Jarvis asks again
    ("हाँ।", -0.05, "yes"), ("हाँ?", -0.05, ""), ("नहीं।", -0.05, "no"), ("ठीक है, मत करो।", -0.05, "no"), ("कर दो ना।", -0.05, ""),
    ("हाँ।", -0.29, "yes"), ("हाँ।", -0.31, ""), ("हाँ।", None, ""), ("नहीं।", -2.0, "no"), ("रहने दो।", -2.0, "stopped"), ("ठीक है", -0.05, "yes"), ("हाँ, लेकिन...", -0.05, ""), ("हा हा हा", -0.05, ""),
    ("अच्छा, यह क्या है?", -0.05, ""), ("जी हाँ, कर दीजिए।", -0.05, "yes"),
]


@pytest.mark.parametrize("part", range(3))
def test_k13_spoken_answers(talker: Callable[..., Talker], eleven: FakeElevenLabs, part: int) -> None:
    j = talker().ready()
    last_is_hindi(j)
    since = len(eleven.of("speak"))
    wrong = {}
    for words, lowest, expected in ANSWERS[part::3]:
        eleven.hears(words)
        eleven.logprob = lowest
        again = aloud(j).count(nfc(YES_OR_NO))
        mark = open_card(j)
        j.hear(j.speech(8), 14)
        j.events.wait(lambda: answer_of(j, mark) or aloud(j).count(nfc(YES_OR_NO)) > again, 15, f"an answer to {words}")
        found = answer_of(j, mark)
        if found != expected:
            wrong[words, lowest] = found
        silence(j)
    assert wrong == {} and j.whisper.recordings == [] and WHICH not in aloud(j)
    # Jarvis keeps the sound, so ElevenLabs makes it only once.
    assert [entry for entry in in_order(j, since) if entry[0] == speakable(COPIED[1])] == [(speakable(COPIED[1]), "hi")]


@pytest.mark.parametrize("words, answer", [("हाँ।", "yes"), ("ठीक है, कर दो", "yes"), ("नहीं।", "no")])
def test_k13_a_script(talker: Callable[..., Talker], eleven: FakeElevenLabs, words: str, answer: str) -> None:
    """A spoken yes is enough for this one too."""
    j = talker().ready()
    last_is_hindi(j)
    mark = open_card(j, SCRIPT)
    assert A_SCRIPT[1] in aloud(j)
    eleven.hears(words)
    j.hear(4, CALL, 12, j.speech(8), 14)
    j.events.until("card_close", mark, 15)
    assert answer_of(j, mark) == answer
    silence(j)


def test_k13_a_yes_from_whisper(talker: Callable[..., Talker]) -> None:
    """ "Han." can be anything, so it is asked again. An English yes counts."""
    j = talker(voice_key=None).ready("Voice: built-in")
    last_is_hindi(j)
    for words, logprob, expected in (("Han.", -0.2, ""), ("Theek hai.", -0.1, ""), ("Yes.", -0.2, "yes")):
        j.whisper.words.append(words)
        j.whisper.logprob = logprob
        again = j.piper.texts.count(WHICH)
        mark = open_card(j)
        j.hear(j.speech(8), 14)
        j.events.wait(lambda: answer_of(j, mark) or j.piper.texts.count(WHICH) > again, 15, words)
        assert answer_of(j, mark) == expected, words
        silence(j)


@pytest.mark.parametrize("call", [CLIPBOARD, 'call write_file {"path": "Documents\\\\{name}.bat", "text": "dir"}'], ids=["the clipboard", "a file that can run"])
def test_k14_typed_in_devanagari(jarvis: Callable[..., Jarvis], call: str) -> None:
    j = jarvis()

    def card(name: str) -> int:
        mark = j.send(call.replace("{name}", name), spoken=True)
        j.events.until("card", mark)
        time.sleep(0.8)
        return mark

    for n, (words, status) in enumerate([("हाँ", "done"), ("ठीक है, कर दो", "done"), ("नहीं", "declined"), ("मत करो", "declined"), ("रहने दो", "stopped")]):
        mark = card(f"run{n}")
        at = j.send(words)
        j.events.until("accepted", at)
        turn = j.finish(mark)
        assert [last for _, last in turn.steps] == [status], words
    mark = card("last")
    for words in ("हाँ?", "हाँ लेकिन", "जी", "kar do na", "haan..."):
        at = j.send(words)
        assert j.events.all[j.events.until("hint", at)]["text"] == ANSWER_FIRST, words
        assert j.events.find("accepted", at) is None and answer_of(j, mark) == ""
    j.stop(mark)


# ---------------------------------------------------------------------------------------------------------------------
# K15: what Jarvis says by itself
# ---------------------------------------------------------------------------------------------------------------------

STAGES = [("say hello there, my friend", "en"), ("say kya haal hai", "hi"), ("ok", "hi"), ("open chrome", "hi"), ("What is the time in Delhi now?", "en"), ("आवाज़ कम करो", "hi")]


def pair(english: str, line: str, language: str) -> tuple[str, ...]:
    return (nfc(line), english) if language == "hi" else (english,)


def test_k15_cards_follow_the_last_language(jarvis: Callable[..., Jarvis], given: list[tuple[str, ...]]) -> None:
    j = jarvis()
    j.answer = "no"
    for typed, language in STAGES:
        j.ask(typed)
        for call, (english, line) in ((CLIPBOARD, COPIED), (SCRIPT, A_SCRIPT)):
            since = len(given)
            turn = j.ask(call, spoken=True)
            assert given[since] == pair(english, line, language), (typed, call)
            [shown] = turn.of("card")
            assert not has_devanagari(json.dumps(shown, ensure_ascii=False)), "the card itself is English"


def test_k15_hindi_for_good(jarvis: Callable[..., Jarvis], given: list[tuple[str, ...]]) -> None:
    """The owner has chosen Hindi in the settings. So it is Hindi from the first line on, whatever they type."""
    j = jarvis(settings={"language": "hi"})
    j.answer = "no"
    for typed in ("", "What is the time in Delhi now?"):
        if typed:
            j.ask(typed)
        since = len(given)
        j.ask(CLIPBOARD, spoken=True)
        assert given[since] == pair(*COPIED, "hi")


def test_k15_problems(jarvis: Callable[..., Jarvis], given: list[tuple[str, ...]]) -> None:
    j = jarvis()
    for typed, language in STAGES[1:2] + STAGES[4:5]:
        j.ask(typed)
        for play, code in (("status_402", "no_credit"), ("event_error", "overloaded"), ("refuse", "refused"), ("cut", "cut_off"), ("status_413", "too_big")):
            since = len(given)
            turn = j.ask(f"play {play}", spoken=True)
            [first, *_], _ = split_sentences(SPEC_PROBLEMS[code].text, final=True)
            assert given[since:][-1] == pair(first, speakable(PROBLEMS[code]), language), code
            assert turn.problems == [SPEC_PROBLEMS[code].text], "what is shown stays English"


def test_k15_what_is_a_reply(jarvis: Callable[..., Jarvis], given: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch) -> None:
    """These two lines are shown in the last language, and Claude gets them back as its own words."""
    monkeypatch.setitem(Brain.__init__.__kwdefaults__, "max_calls", 3)
    english = "I've taken 3 steps on this and it isn't finished. Shall I carry on?"
    line = hindi("3.5").replace("40", "3")
    j = jarvis()
    for typed, language in STAGES[1:2] + STAGES[4:5]:
        j.ask(typed)
        for play, texts in (("loop", (english, line)), ("done_silently", ("Done.", DONE))):
            since = len(given)
            turn = j.ask(f"play {play}", spoken=True)
            shown = texts[1] if language == "hi" else texts[0]
            assert turn.shown[-1] == shown and turn.problems == []
            said = given[since:]
            assert (said[-1] == (speakable(shown), texts[0])) if language == "hi" else (" ".join(text for text, in said).endswith(texts[0])), said
            j.ask("ok")
            assert last_words(j.bodies[-1]) == shown


def test_k15_one_moment(jarvis: Callable[..., Jarvis], given: list[tuple[str, ...]], monkeypatch: pytest.MonkeyPatch) -> None:
    run = ToolBox.run

    def slow(self: ToolBox, *args: Any, **named: Any) -> Any:
        time.sleep(1.4)
        return run(self, *args, **named)

    j = jarvis()
    last_is_hindi(j)
    monkeypatch.setattr(ToolBox, "run", slow)
    for typed, language in (("ok", "hi"), ("What is the time in Delhi now?", "en")):
        j.ask(typed)
        since = len(given)
        j.ask("call list_reminders {}", spoken=True)
        assert given[since] == pair("One moment.", ONE_MOMENT, language)
    # The next message is typed while this one is being worked on. It has to wait, but it tells the language already.
    since = len(given)
    mark = j.send("call list_reminders {}", spoken=True)
    j.events.until("step", mark)
    j.app.send_text("aur kitna time lagega?", False)
    j.events.until("next", mark)
    wait_until(lambda: len(given) > since, 5, "the line")
    assert given[since] == pair("One moment.", ONE_MOMENT, "hi")
    j.finish(mark)


def test_k15_sorry(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """The lines of the engine, through ElevenLabs. What it has heard clearly changes the language, what it hasn't doesn't."""
    j = talker().ready()

    def apology(expected: str, code: str | None) -> None:
        since = len(eleven.of("speak"))
        eleven.plan("hear", "hindi_silence")
        ask(j)
        eleven.wait(lambda: len(eleven.of("speak")) > since, 20)
        silence(j)
        assert in_order(j, since) == [(expected, code)]

    apology(SORRY, None)
    last_is_hindi(j)
    apology(nfc(NOT_HEARD), "hi")
    j.finish(j.send("ok"))
    silence(j)
    apology(nfc(NOT_HEARD), "hi")
    for words, line, code in (("What is the time in Delhi?", SORRY, None), ("ok", SORRY, None), ("समय क्या हुआ है", nfc(NOT_HEARD), "hi"), ("Thank you.", nfc(NOT_HEARD), "hi")):
        eleven.hears(words)
        asked(j, ask(j))
        silence(j)
        apology(line, code)
    assert j.piper.texts == [] and all(KNOWS != text and nfc(ONLY_ENGLISH) != text for text in aloud(j)), "ElevenLabs understands more than English"


def test_k15_only_english_said_in_hindi(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """The key may only speak. So Whisper listens, and ElevenLabs says that this doesn't work in Hindi."""
    j = talker().ready()
    last_is_hindi(j)
    eleven.plan("hear", "no_permission")
    since = len(eleven.of("speak"))
    j.whisper.words += ["Kitna ho gaya", "Kitna ho gaya"]
    ask(j)
    until_said(j, nfc(ONLY_ENGLISH))
    j.wait_until_silent()
    silence(j)
    assert in_order(j, since) == [(nfc(NOT_HEARD), "hi"), (nfc(ONLY_ENGLISH), "hi")]
    # Jarvis has kept the sound of this sentence, so ElevenLabs isn't asked for it again.
    j.events.until("state", ask(j), 20, state="speaking")
    j.events.quiet(0.5)
    silence(j)
    assert aloud(j).count(nfc(ONLY_ENGLISH)) == 1 and j.piper.texts == [], "once is enough"
    assert about_hindi(j) == [] and "and in English only" in j.notices["elevenlabs-hear"]["text"], "the notice about the key has said so"


def countdown(j: Talker) -> int:
    """The PC is about to go to sleep, and Jarvis has finished speaking."""
    j.answer = "yes"
    mark = j.send('call power {"action": "sleep"}', spoken=True)
    j.events.until("countdown", mark, 20)
    j.events.quiet(0.3)
    j.wait_until_silent()
    return mark


def test_k15_a_countdown_is_stopped_in_hindi(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    last_is_hindi(j)
    for how, words in (("with the name", "रहने दो।"), ("without it", "मत करो।"), ("without it", "नहीं, रुको।")):
        eleven.hears(words)
        mark = countdown(j)
        j.hear(4, *([CALL] if how == "with the name" else []), j.speech(8), 14)
        j.events.until("countdown_close", mark, 15)
        j.events.until("hint", mark, 5, text="Stopped. The PC stays on.")
        silence(j)
    # Something else that nobody has understood. Losing work would be worse than a PC that stays on.
    eleven.plan("hear", "hindi_silence")
    mark = countdown(j)
    j.hear(4, CALL, j.speech(8), 14)
    j.events.until("countdown_close", mark, 15)
    until_said(j, nfc(PC_STAYS_ON))
    silence(j)
    assert not j.paths.dry_run_log.exists() or '"action": "power"' not in j.paths.dry_run_log.read_text(encoding="utf-8")


@pytest.mark.slow
def test_k15_the_last_half_minute_of_a_plan(jarvis: Callable[..., Jarvis], given: list[tuple[str, ...]]) -> None:
    j = jarvis()
    j.answer = "yes"
    last_is_hindi(j)
    mark = j.send('call power {"action": "restart", "minutes": 1}', spoken=True)
    j.finish(mark)
    since = len(given)
    j.events.until("countdown", mark, 50, at="")
    wait_until(lambda: len(given) > since, 3, "the spoken line")
    assert given[since:] == [(nfc(COUNTDOWN["restart"]), "Restarting in thirty seconds.")]
    j.app.stop_everything()
    j.events.until("countdown_close", mark)


# ---------------------------------------------------------------------------------------------------------------------
# K16: reminders
# ---------------------------------------------------------------------------------------------------------------------

REMINDERS = ["दूध लाना है", "doodh lana hai", "call the bank", "dentist"]


def write_reminders(root: Path, due: datetime) -> None:
    """Before the app is made, because it reads them then. root: its folder."""
    made = [{"id": f"r{n}", "text": text, "due": f"{due:%Y-%m-%dT%H:%M}", "repeat": "none", "created": "2026-12-01T10:00"} for n, text in enumerate(REMINDERS, 1)]
    (root / "data").mkdir(parents=True)
    (root / "data" / "reminders.json").write_text(json.dumps({"format": 1, "next": len(made) + 1, "fired": [], "reminders": made}, ensure_ascii=False), encoding="utf-8")


def when(late: bool) -> tuple[datetime, str, str, str]:
    """When they were due; how the window says it, the voice in Hindi, and the built-in voice when it can't read the text."""
    now = datetime.now()
    if not late:
        return now, "A reminder: ", "याद दिला दूँ: ", "You have a reminder. It's on the screen."
    due = (now - timedelta(days=1)).replace(hour=19, minute=30, second=0, microsecond=0)
    return (due, "While I was away you had a reminder for yesterday at 19:30: ", "इस बीच कल शाम साढ़े सात बजे का एक रिमाइंडर था: ",
            "While I was away you had a reminder. It's on the screen.")


def said_and_shown(j: Talker, eleven: FakeElevenLabs, late: bool, languages: str) -> None:
    """Each reminder goes by its own words. "dentist" could be either, so there the last language counts, which at a start is English unless the owner has chosen Hindi."""
    _, frame, frame_in_hindi, _ = when(late)
    eleven.wait(lambda: len(eleven.of("speak")) + len(j.piper.texts) >= 4, 60)
    j.wait_until_silent()
    shown = [event["text"] for event in j.events.all if event["type"] == "reminder"]
    assert sorted(shown) == sorted([f"{frame}दूध लाना है।", f"{frame}doodh lana hai.", f"{frame}call the bank.", f"{frame}dentist."])
    assert j.piper.texts == []
    assert sorted(in_order(j), key=str) == sorted([
        (nfc(f"{frame_in_hindi}दूध लाना है।"), "hi"), (nfc(f"{frame_in_hindi}doodh lana hai।"), "hi"), (speakable(f"{frame}call the bank."), None),
        (nfc(f"{frame_in_hindi}dentist।"), "hi") if languages == "hi" else (speakable(f"{frame}dentist."), None)], key=str)


@pytest.mark.parametrize("late", [False, True], ids=["on time", "late"])
@pytest.mark.parametrize("languages", ["both", "hi"])
def test_k16_reminders_with_elevenlabs(talker: Callable[..., Talker], eleven: FakeElevenLabs, late: bool, languages: str) -> None:
    """Late, as after the PC has slept."""
    j = talker(settings=CHOSEN | {"language": languages}).ready()
    due, *_ = when(late)
    for text in REMINDERS:
        j.app._reminders.add(text, due, "none")
    said_and_shown(j, eleven, late, languages)


@pytest.mark.parametrize("languages", ["both", "hi"])
def test_k16_reminders_missed_while_jarvis_was_off(talker: Callable[..., Talker], eleven: FakeElevenLabs, tmp_path: Path, languages: str) -> None:
    """At a start they are due before ElevenLabs is ready. The owner has chosen its voice, and should hear them as at any other time."""
    write_reminders(tmp_path / "one" / "root", when(late=True)[0])
    said_and_shown(talker(settings=CHOSEN | {"language": languages}), eleven, True, languages)


def test_k16_missed_reminders_wait_20_seconds_at_most(talker: Callable[..., Talker], eleven: FakeElevenLabs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Here ElevenLabs never gets ready, because the start doesn't come to its end. Then the voice that is there says them (SPEC 7.8)."""
    due, frame, _, unread = when(late=True)
    write_reminders(tmp_path / "one" / "root", due)
    held, load = threading.Event(), App._load_brain
    monkeypatch.setattr(App, "_load_brain", lambda self: held.wait(120) and load(self))
    started = time.monotonic()
    j = talker()
    try:
        j.events.wait(lambda: sum(event["type"] == "reminder" for event in j.events.all) == 4, 10, "all four on the screen, at once")
        j.events.wait(lambda: j.piper.texts, 45, "the first of them")
        assert 20 <= time.monotonic() - started < 35
        wanted = " ".join([unread, unread, f"{frame}call the bank.", f"{frame}dentist."])
        j.events.wait(lambda: len(" ".join(j.piper.texts)) >= len(wanted), 60, "the others")
        # It never gets as far as "idle" here.
        j.events.wait(lambda: j.state == "starting", 40, "the end of the speech")
        assert " ".join(j.piper.texts) == wanted and eleven.requests == []
    finally:
        held.set()


@pytest.mark.parametrize("late", [False, True], ids=["on time", "late"])
def test_k16_reminders_without_it(talker: Callable[..., Talker], tmp_path: Path, late: bool) -> None:
    due, frame, _, unread = when(late)
    write_reminders(tmp_path / "one" / "root", due)
    j = talker(voice_key=None)
    wanted = [unread, unread, f"{frame}call the bank.", f"{frame}dentist."]
    j.events.wait(lambda: len(" ".join(j.piper.texts)) >= len(" ".join(wanted)), 60, "all four")
    j.wait_until_silent()
    said = " ".join(j.piper.texts)
    assert said.count(unread) == 2 and all(said.count(line) == 1 for line in wanted[2:]) and len(said) == len(" ".join(wanted))
    assert about_hindi(j) == [], "it has said that there is something to read"


# ---------------------------------------------------------------------------------------------------------------------
# K18: only English. Group H runs once more with JARVIS_TEST_LANGUAGES=en (see talking.py).
# ---------------------------------------------------------------------------------------------------------------------

def test_k18_everything_jarvis_says_is_english(jarvis: Callable[..., Jarvis], given: list[tuple[str, ...]]) -> None:
    j = jarvis(settings={"language": "en"})
    j.answer = "no"
    for typed in ("say kya haal hai", "आवाज़ कम करो", "ok"):
        j.ask(typed)
        for call, english in ((CLIPBOARD, COPIED[0]), (SCRIPT, "I'd need to run a small script for that. Shall I?")):
            since = len(given)
            j.ask(call, spoken=True)
            assert given[since] == (english,)
        j.ask("play status_402", spoken=True)
        [first, *_], _ = split_sentences(SPEC_PROBLEMS["no_credit"].text, final=True)
        assert given[-1] == (first,)
        assert j.ask("play done_silently", spoken=True).shown[-1:] == ["Done."]


def test_k18_with_elevenlabs(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker(settings=CHOSEN | {"language": "en"}).ready()
    last_is_hindi(j)
    # An answer in Hindi is still said in Hindi, and nothing is left out.
    assert in_order(j)[0][1] == "hi"
    # Without words Whisper gets a try, whatever language ElevenLabs thinks it was.
    eleven.plan("hear", "hindi_silence")
    j.whisper.words.append("what time is it")
    assert asked(j, ask(j)) == ("what time is it", "Input: spoken")
    silence(j)
    eleven.plan("hear", "silence")
    j.whisper.words.append("")
    ask(j)
    until_said(j, SORRY)
    silence(j)
    eleven.plan("speak", "broken", "broken")
    reply(j, "This one is in English.")
    assert j.notices["elevenlabs-speak"]["text"] == TROUBLE.format("")
    assert about_hindi(j) == [] and nfc(NOT_HEARD) not in aloud(j)


# ---------------------------------------------------------------------------------------------------------------------
# Section 9: the sample, the panel and the log
# ---------------------------------------------------------------------------------------------------------------------

SAMPLES = {"both": "Hello, I'm Jarvis. नमस्ते, बताइए, क्या मदद चाहिए?", "hi": "Hello, I'm Jarvis. नमस्ते, बताइए, क्या मदद चाहिए?", "en": "Hello, I'm Jarvis. What can I do for you?"}


@pytest.mark.parametrize("languages", SAMPLES)
def test_section_9_the_sample(talker: Callable[..., Talker], eleven: FakeElevenLabs, languages: str) -> None:
    j = talker(settings=CHOSEN | {"language": languages}).ready()
    j.app.open_voice_panel()
    j.events.wait(lambda: j.panel.get("voices"), 10, "the voices")
    j.app.hear_voice("voice000000000000005")
    eleven.wait(lambda: eleven.of("speak"), 15)
    j.wait_until_silent()
    [body] = [request["body"] for request in eleven.of("speak")]
    assert body["text"] == nfc(SAMPLES[languages]) and body.get("language_code") == (None if languages == "en" else "hi")


CODES = [       # what the answer says about its language; the words; whether Whisper gets the recording when nobody is sure of them
    ("eng", "Open the door.", True), ("en", "Open the door.", True), ("en", "दरवाज़ा खोलो", False), ("eng", "Chrome खोलो", False), ("hin", "दरवाज़ा खोलो", False), ("", "Open the door.", False),
    ("urd", "دروازہ کھولو", False),
]


def test_section_4_odd_codes(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """Hindi must never get to Whisper, whatever ElevenLabs calls it. If it is unsure of it, Jarvis asks again, and if it is sure, the words are taken as they are."""
    j = talker().ready()
    for code, words, is_english in CODES:
        eleven.language_code = code
        before = len(j.whisper.recordings)
        j.whisper.words.append("open the dog")
        for eleven.logprob in (-1.5, 0.0):
            eleven.hears(words)
            mark = ask(j)
            if eleven.logprob < 0 and not is_english:
                j.events.until("state", mark, 20, state="speaking")
                assert j.events.find("user", mark) is None, (code, words)
            else:
                expected = ("open the dog", "Input: spoken, English only") if eleven.logprob < 0 else (words, "Input: spoken")
                assert asked(j, mark) == expected, (code, words)
            silence(j)
        assert len(j.whisper.recordings) == before + is_english
        j.whisper.words.clear()


def test_section_9_the_log(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    eleven.hears("क्या यह ठीक है?", "Chrome खोलो", "Open the door.")
    for _ in range(3):
        asked(j, ask(j))
        silence(j)
    lines = voice_lines(j)
    found = [tuple(re.search(rf"\b{name}=(\S*)", line)[1] for name in ("language", "letters", "question")) for line in lines if "use=hear" in line]
    assert found == [("hi", "devanagari", "true"), ("hi", "both", "false"), ("en", "latin", "false")], lines
    assert not any(word in j.log for word in ("ठीक", "Chrome", "खोलो", "door"))
