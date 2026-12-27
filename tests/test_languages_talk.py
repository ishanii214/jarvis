"""A whole talk in other languages: from the microphone through ElevenLabs and Claude, both as stand-ins, back to the loudspeaker."""
from __future__ import annotations

import json
from collections.abc import Callable

import pytest

from fake_elevenlabs import FakeElevenLabs
from jarvis.lines import LOOK_FIRST
from jarvis.voice.text import speakable
from talking import CHOSEN, Talker
from test_hindi_talk import answer_of, ask, asked, in_order, open_card, silence

ANY = CHOSEN | {"language": "auto"}


def say_and_hear(j: Talker, eleven: FakeElevenLabs, words: str, code: str) -> tuple[str, dict[str, str], list[dict[str, str]]]:
    """The owner says it, and the fake Claude says the same back. What Claude got, how ElevenLabs was asked to listen, and to speak."""
    eleven.language_code = code
    eleven.hears(f"say {words}")
    before = len(eleven.of("speak"))
    shown, _ = asked(j, ask(j))
    j.wait_until_silent()
    silence(j)
    return shown, eleven.of("hear")[-1]["body"], [request["body"] for request in eleven.of("speak")[before:]]


def test_each_question_is_answered_in_its_own_language(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker(settings=ANY).ready()
    for code, sent, model, words in (("ko", "kor", "eleven_flash_v2_5", "지금 날씨가 맑습니다."), ("pa", "pan", "eleven_v3", "ਅੱਜ ਮੌਸਮ ਬਹੁਤ ਸਾਫ਼ ਹੈ।"),
                                     ("de", "deu", "eleven_flash_v2_5", "Das Wetter ist heute schön."), ("hi", "hin", "eleven_flash_v2_5", "आज मौसम बहुत साफ़ है।")):
        shown, form, spoken = say_and_hear(j, eleven, words, sent)
        assert shown == f"say {words}" and "language_code" not in form, code
        assert [(body["text"], body["language_code"], body["model_id"]) for body in spoken] == [(speakable(words), code, model)]
    assert eleven.violations == [] and j.piper.texts == []


def test_a_card_is_asked_and_answered_in_korean(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker(settings=ANY).ready()
    say_and_hear(j, eleven, "지금 날씨가 맑습니다.", "kor")
    before = len(eleven.of("speak"))
    mark = open_card(j)
    assert (LOOK_FIRST.said_in("ko").split(". ")[0] in " ".join(text for text, _ in in_order(j, before))) and {code for _, code in in_order(j, before)} == {"ko"}
    eleven.hears("네.")
    j.hear(j.speech(12), 14)
    j.events.wait(lambda: answer_of(j, mark), 20, "an answer")
    assert answer_of(j, mark) == "yes"
    assert {name: value for name, value in eleven.of("hear")[-1]["body"].items() if "language" in name} == {"language_code": "ko", "secondary_language_codes": "en"}


def test_a_choice_counts_at_once_and_stays(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker(settings=ANY).ready()
    j.app.choose_language("bgc")
    shown, form, _ = say_and_hear(j, eleven, "मन्नै आज का मौसम बता दे।", "hi")
    assert (form["language_code"], form["secondary_language_codes"]) == ("hi", "en")
    context = j.bodies[-1]["messages"][-1]["content"][0]["text"]
    assert "Language: Haryanvi" in context
    j.events.wait(lambda: json.loads(j.app._paths.settings_file.read_text(encoding="utf-8"))["language"] == "bgc", 5, "the choice in the file")
    j.app.choose_language("auto")
    _, form, _ = say_and_hear(j, eleven, "Das Wetter ist heute schön.", "deu")
    assert "language_code" not in form and "Language:" not in j.bodies[-1]["messages"][-1]["content"][0]["text"]


@pytest.mark.parametrize("text, code", [("say 오늘은 여기까지입니다.", "ko"), ("say ঠিক আছে, হয়ে গেছে।", "bn")])
def test_what_is_typed_is_read_aloud_in_its_language(talker: Callable[..., Talker], eleven: FakeElevenLabs, text: str, code: str) -> None:
    j = talker(settings=ANY).ready()
    mark = j.send(text)
    j.events.until("state", mark, 30, state="speaking")
    j.wait_until_silent()
    assert {spoken for _, spoken in in_order(j)} == {code} and eleven.violations == []
