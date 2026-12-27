"""ElevenLabs listens (checks H12 to H16 of docs/FEATURE-1-ELEVENLABS.md): what is sent, what counts as understood, and when Whisper does it instead.

The microphone gets counted frames of noise and one marked frame for the wake word. H12 with real recordings is in test_voice.py."""
from __future__ import annotations

import time
from collections.abc import Callable

import numpy as np
import pytest

from fake_elevenlabs import FakeElevenLabs
from talking import CALL, FRAME, IN_ENGLISH, LANGUAGES, Talker

FULL = {"model_id": "scribe_v3", "file_format": "pcm_s16le_16", "tag_audio_events": "false"} | {
    "both": {"language_code": "hi", "secondary_language_codes": "en"}, "en": {"language_code": "en"}}[LANGUAGES]
YES_OR_NO = "Sorry, was that a yes or a no?"
HERE = f"listens on this PC{IN_ENGLISH}"
FOR_NOW = "for now. It tries again by itself."
NOT_AGAIN = "until the next start."


def place(part: bytes, whole: np.ndarray) -> int:
    """At which frame of the whole recording this part begins. It has to be an exact piece of it."""
    at = whole.tobytes().find(part)
    assert at >= 0 and at % (2 * FRAME) == 0 and len(part) % (2 * FRAME) == 0, "these aren't the samples of the microphone"
    return at // (2 * FRAME)


def span(part: bytes, whole: np.ndarray) -> tuple[int, int]:
    """The first frame of a part of the recording, and the one after its last."""
    first = place(part, whole)
    return first, first + len(part) // (2 * FRAME)


def ask(j: Talker, words: int = 12) -> tuple[np.ndarray, int]:
    """The owner says the name and a question. Gives back what was heard and the place in the events."""
    j.events.quiet()
    mark = len(j.events)
    return j.hear(20, CALL, j.speech(words), 20), mark


def asked(j: Talker, mark: int, seconds: float = 20) -> str:
    return j.events.all[j.events.until("user", mark, seconds, spoken=True)]["text"]


def silence(j: Talker) -> None:
    """Ends the reply and the window after it."""
    j.app.stop_everything()
    j.events.wait(lambda: j.state == "idle", 10, "silence")


def aloud(j: Talker) -> list[str]:
    """Everything that ElevenLabs or Piper was asked to say."""
    return [*j.piper.texts, *(request["body"]["text"] for request in j.eleven.of("speak") if request["body"])]


# ---------------------------------------------------------------------------------------------------------------------
# H12 to H14: the owner's words
# ---------------------------------------------------------------------------------------------------------------------

def test_h12_only_what_was_said(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    eleven.hears("What time is it?")
    heard, mark = ask(j)
    assert asked(j, mark) == "What time is it?"
    [request] = eleven.of("hear")
    assert request["body"] == FULL and request["path"] == "/v1/speech-to-text" and request["query"] == {}
    # From 14 frames before the hit, which is in frame 26, until 3 quiet frames have followed frame 38. It has been sent while the owner was still speaking.
    assert span(request["file"], heard) == (12, 42)
    assert j.whisper.recordings == [] and j.notices == {}
    silence(j)


def test_h12_the_name_is_taken_out(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    eleven.hears("Hey Jarvis, open the calendar.")
    _, mark = ask(j)
    assert asked(j, mark) == "open the calendar."
    silence(j)


# play: how many times it is asked, the id of the notice, and its text
FAILURES = {
    "late": (1, "elevenlabs-hear", f"ElevenLabs is answering too slowly, so Jarvis {HERE} {FOR_NOW}"),
    "busy": (2, "elevenlabs-hear", f"ElevenLabs is getting too many requests from your account, so Jarvis {HERE} {FOR_NOW}"),
    "broken": (2, "elevenlabs-hear", f"ElevenLabs has a problem on its side, so Jarvis {HERE} {FOR_NOW}"),
    "gone": (2, "elevenlabs", f"ElevenLabs can't be reached, so Jarvis speaks and listens without it{IN_ENGLISH} {FOR_NOW}"),
    "page": (2, "elevenlabs-hear", f"Jarvis can't use what ElevenLabs sends back, so it {HERE} {NOT_AGAIN}"),
    "field": (2, "elevenlabs-hear", f"ElevenLabs turned Jarvis's request down, so Jarvis {HERE} {NOT_AGAIN} ElevenLabs says: Field required"),
    "unknown": (2, "elevenlabs-hear", f"ElevenLabs turned Jarvis's request down, so Jarvis {HERE} {NOT_AGAIN} ElevenLabs says: Please contact us."),
    "model": (2, "elevenlabs-hear", f"ElevenLabs turned Jarvis's request down, so Jarvis {HERE} {NOT_AGAIN} ElevenLabs says: That model isn't supported."),
    "no_permission": (1, "elevenlabs-hear", f"Your ElevenLabs key isn't allowed to turn speech into text, so Jarvis {HERE}. Allow it on the ElevenLabs key page and start "
                                            "Jarvis again, or paste another key in the voice panel."),
    "no_credit": (1, "elevenlabs", f"Your ElevenLabs account has no credit left, or its plan doesn't include this, so Jarvis speaks and listens without it{IN_ENGLISH}. Check your plan "
                                   "on the ElevenLabs site. Jarvis tries again every hour."),
    "bad_key": (1, "elevenlabs", f"ElevenLabs no longer accepts your key, so Jarvis speaks and listens without it{IN_ENGLISH}. Create a new key and paste it in the voice panel."),
}


@pytest.mark.parametrize("play", FAILURES)
def test_h13_whisper_does_it(talker: Callable[..., Talker], eleven: FakeElevenLabs, play: str) -> None:
    times, number, text = FAILURES[play]
    j = talker().ready()
    eleven.plan("hear", *[play] * times)
    j.whisper.words.append("Hey Jarvis what is the weather like")
    heard, mark = ask(j)
    assert asked(j, mark) == "what is the weather like"
    requests = eleven.of("hear")
    samples = [r["file"] if "file_format" in r["body"] else r["file"][44:] for r in requests]           # a wav file begins with 44 bytes about itself
    # The first try goes out while the owner speaks. What comes after it knows all that was recorded until Jarvis took it for the end.
    everything = j.whisper.recordings[0]
    (first, end), whole = span(everything, heard), [everything] * (times - 1)
    assert first == 12 and 48 <= end <= 51 and span(samples[0], heard) == (12, 42) and samples[1:] == whole
    if play in ("page", "field", "unknown", "model"):
        assert requests[1]["body"] == {"model_id": "scribe_v3"}, "the second try is in the modest form"
    else:
        assert all(r["body"] == FULL for r in requests)
    assert len(j.whisper.recordings) == 1
    # 4 s and a quarter of the recording, with the repeats. Then Whisper has it, and here it answers at once.
    took = j.events.times[j.events.until("user", mark, spoken=True)] - requests[0]["at"]
    assert took < 4 + len(everything) / 2 / 16_000 / 4 + 1, f"{took:.1f} s"
    j.events.until("notice", mark, 5, id=number)
    assert {i: n["text"] for i, n in j.notices.items()} == {number: text}
    silence(j)
    _, mark = ask(j)
    asked(j, mark)
    assert len(eleven.of("hear")) == times and len(j.whisper.recordings) == 2, "it was asked during its rest"
    silence(j)


def test_h13_nobody_is_there(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    eleven.stop()
    j.whisper.words.append("open the door")
    _, mark = ask(j)
    assert asked(j, mark) == "open the door" and list(j.notices) == ["elevenlabs"]
    silence(j)


@pytest.mark.parametrize("how", ["stop", "mic off"])
def test_h13_the_owner_has_changed_their_mind(talker: Callable[..., Talker], eleven: FakeElevenLabs, how: str) -> None:
    j = talker().ready()
    eleven.plan("hear", "late")
    _, mark = ask(j)
    eleven.wait(lambda: len(eleven.of("hear")) == 1)
    time.sleep(0.5)
    pressed = time.monotonic()
    if how == "stop":
        j.app.stop_everything()
    else:
        j.app.set_mic(False)
    eleven.wait(lambda: eleven.hung_up == 1, 2)
    time.sleep(max(0.0, pressed + 7 - time.monotonic()))
    assert j.events.find("user", mark) is None and j.whisper.recordings == [] and j.notices == {} and len(eleven.of("hear")) == 1 and j.calls == []
    assert j.state == "idle"


def test_h14_only_a_text(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    eleven.plan("hear", "bare")
    eleven.hears("Read me the news.")
    _, mark = ask(j)
    assert asked(j, mark) == "Read me the news." and j.whisper.recordings == []
    silence(j)


@pytest.mark.parametrize("play", ["silence", "laugh", "unsure"])
def test_h14_a_second_opinion(talker: Callable[..., Talker], eleven: FakeElevenLabs, play: str) -> None:
    """After the third in a row, ElevenLabs isn't asked any more."""
    j = talker().ready()
    eleven.plan("hear", *[play] * 3)
    j.whisper.words += ["the first one", "the second one", "the third one", "the fourth one"]
    for n, words in enumerate(("the first one", "the second one", "the third one"), 1):
        assert j.notices == {}
        _, mark = ask(j)
        assert asked(j, mark) == words and len(eleven.of("hear")) == n and len(j.whisper.recordings) == n
        # ElevenLabs had it a little sooner, without the silence at its end.
        assert eleven.of("hear")[-1]["file"] in j.whisper.recordings[-1]
        silence(j)
    j.events.until("notice", 0, 5, id="elevenlabs-hear")
    assert j.notices["elevenlabs-hear"]["text"] == f"Jarvis can't use what ElevenLabs sends back, so it {HERE} {NOT_AGAIN}"
    _, mark = ask(j)
    assert asked(j, mark) == "the fourth one" and len(eleven.of("hear")) == 3
    silence(j)


def test_h14_a_clear_answer_in_between(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    eleven.plan("hear", "silence", "silence", "fine", "silence", "silence")
    for _ in range(6):
        _, mark = ask(j)
        asked(j, mark)
        silence(j)
    assert len(eleven.of("hear")) == 6 and j.notices == {}


def test_h14_nobody_has_understood_it(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """Neither of them finds a word, three times. That says nothing against ElevenLabs."""
    j = talker().ready()
    eleven.plan("hear", *["silence"] * 3)
    for n in range(1, 4):
        j.whisper.words.append("")
        _, mark = ask(j)
        j.events.wait(lambda: len(aloud(j)) == n, 15, "it says that it hasn't understood")
        assert len(j.whisper.recordings) == n and j.events.find("user", mark) is None
        silence(j)
    _, mark = ask(j)
    assert asked(j, mark) == "What time is it?" and j.notices == {}
    silence(j)


# ---------------------------------------------------------------------------------------------------------------------
# H15: a spoken yes
# ---------------------------------------------------------------------------------------------------------------------

def card(j: Talker) -> int:
    """A card, and the window for its answer. Gives back where the events of the request begin."""
    mark = j.send("call read_clipboard {}")
    at = j.events.until("card", mark, 10)
    j.events.until("state", at, 20, state="approval", hint="Say yes or no, or choose on the card.")
    time.sleep(0.3)
    return mark


def decided(j: Talker, mark: int) -> str:
    """What the card was answered with, as the step says that waited for it, or "" while the card is open."""
    def ended() -> list[str]:
        return [event["status"] for event in j.events.all[mark:] if event["type"] == "step" and event["status"] in ("done", "declined")]

    if j.events.find("card_close", mark) is None:
        return ""
    j.events.wait(lambda: bool(ended()), 10, "the step ends")
    return {"done": "yes", "declined": "no"}[ended()[0]]


@pytest.mark.parametrize("text, logprob, play, frames, expected", [
    ("Yes.", -0.05, "fine", 8, "yes"), ("Yes.", -0.05, "fine", 4, "yes"), ("Yes.", -0.29, "fine", 8, "yes"), ("Yes.", -0.31, "fine", 8, ""), ("Yes.", -0.5, "fine", 8, ""),
    ("Yes.", None, "fine", 8, ""), ("Yes.", 0.2, "fine", 8, ""), ("Yes.", -0.05, "silence", 8, ""), ("Yes.", -0.05, "bare", 8, ""), ("Yes.", -0.05, "fine", 3, ""),
    ("Yes, but wait.", -0.05, "fine", 10, "no"), ("No.", -0.9, "fine", 8, "no"),
])
def test_h15_answers(talker: Callable[..., Talker], eleven: FakeElevenLabs, text: str, logprob: float | None, play: str, frames: int, expected: str) -> None:
    j = talker().ready()
    eleven.logprob = logprob
    eleven.plan("hear", play)
    eleven.hears(text)
    j.whisper.words.append("Yes.")
    mark = card(j)
    j.hear(j.speech(frames), 20)
    if expected:
        j.events.until("card_close", mark, 10)
        assert decided(j, mark) == expected and YES_OR_NO not in aloud(j)
    else:
        j.events.wait(lambda: YES_OR_NO in aloud(j), 10, YES_OR_NO)
        assert decided(j, mark) == ""
    silence(j)


def test_h15_a_yes_for_a_script(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """The one card that used to need a hand at the PC"""
    j = talker().ready()
    eleven.hears("Yes.")
    mark = j.send('call run_powershell {"script": "Get-Date", "purpose": "x"}')
    at = j.events.until("card", mark, 10)
    j.events.until("state", at, 20, state="approval", hint="Say yes or no, or choose on the card.")
    time.sleep(0.8)
    j.hear(j.speech(8), 14)
    j.events.until("card_close", mark, 15)
    assert decided(j, mark) == "yes"
    silence(j)


# ---------------------------------------------------------------------------------------------------------------------
# H16: what stays on the PC
# ---------------------------------------------------------------------------------------------------------------------

def test_h16_talk_without_the_name(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    j.hear(*[part for _ in range(12) for part in (j.speech(20), 12)])
    time.sleep(32)
    assert eleven.requests == [] and j.whisper.recordings == [] and j.calls == []


def test_h16_a_cough(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """In the window after the chime."""
    j = talker().ready()
    j.hear(20, CALL, 12, j.speech(1), 90)
    at = j.events.until("state", 0, 10, state="listening")
    j.events.until("state", at, 15, state="idle")
    # It goes out while it is still being said, before anybody can know that it is no word. Nothing comes of it.
    assert len(eleven.of("hear")) <= 1 and j.whisper.recordings == [] and j.calls == []
