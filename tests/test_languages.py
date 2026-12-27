"""All the languages beside English and Hindi: the table, telling them apart, yes, no and stop, and what ElevenLabs gets."""
from __future__ import annotations

import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from jarvis.brain.loop import CHOSEN_LANGUAGE
from jarvis.cancel import CancelToken
from jarvis.language import LastLanguage, chosen_language, language_of, language_to_say, listened_for
from jarvis.lines import LOOK_FIRST, NOT_HEARD, REMINDER, STEP_LIMIT, card_line, other_lines, say_line, spoken_reminder
from jarvis.settings import ALLOWED, LANGUAGES
from jarvis.tongues import ALL_VOICES_MODEL, FAST_VOICE, LINES, TONGUES, code_of
from jarvis.voice.asking import Asker
from jarvis.voice.elevenlabs import ServiceProblem, Transcript
from jarvis.voice.service import VoiceService
from jarvis.voice.text import SpeechFeed, is_stop, split_sentences, speakable, strip_wake_words, yes_or_no
from jarvis.voicepanel import LANGUAGE_ROWS

WITH_LINES = [code for code, tongue in TONGUES.items() if tongue.lines]
ASKED = {
    "pa": "ਹੁਣੇ Chrome ਖੋਲ੍ਹੋ ਅਤੇ ਮੌਸਮ ਦੱਸੋ।", "bn": "এখন Chrome খোলো আর আবহাওয়া বলো।", "mr": "आता क्रोम उघडा आणि हवामान सांगा.",
    "gu": "હવે Chrome ખોલો અને હવામાન કહો.", "ta": "இப்போது குரோம் திறந்து வானிலை சொல்லுங்கள்.", "te": "ఇప్పుడు Chrome తెరిచి వాతావరణం చెప్పండి.",
    "kn": "ಈಗ ಕ್ರೋಮ್ ತೆರೆದು ಹವಾಮಾನ ಹೇಳಿ.", "ml": "ഇപ്പോൾ Chrome തുറന്ന് കാലാവസ്ഥ പറയൂ.", "or": "ବର୍ତ୍ତମାନ କ୍ରୋମ ଖୋଲ ଏବଂ ପାଗ କୁହ।", "as": "এতিয়া ক্ৰোম খোলক আৰু বতৰ কওক।",
    "ur": "ابھی کروم کھولیں اور موسم بتائیں۔", "ne": "अहिले क्रोम खोल्नुहोस् र मौसम कस्तो छ भन्नुहोस्।", "sd": "هاڻي ڪروم کوليو ۽ موسم ٻڌايو.",
    "ko": "지금 크롬을 열고 날씨를 알려 줘.", "ja": "Chromeを開いて天気を教えて。", "zh": "现在打开Chrome，告诉我天气。", "de": "Öffne Chrome und sag mir das Wetter.",
    "fr": "Ouvre Chrome et dis-moi quel temps il fait.", "es": "Abre Chrome y dime qué tiempo hace.", "pt": "Abra o Chrome e me diga como está o tempo.",
    "it": "Apri Chrome e dimmi che tempo fa.", "ru": "Открой Chrome и скажи погоду.", "uk": "Відкрий Chrome і скажи погоду.", "ar": "افتح كروم وأخبرني عن الطقس.",
    "tr": "Chrome'u aç ve bana hava nasıl söyle.", "fa": "کروم را باز کن و هوا را بگو.", "nl": "Open Chrome en zeg mij wat voor weer het is.",
    "pl": "Otwórz Chrome i powiedz mi, jaka jest pogoda.", "sv": "Öppna Chrome och säg mig hur vädret är.", "da": "Åbn Chrome og fortæl mig hvordan vejret er.",
    "no": "Åpne Chrome og si meg hvordan været er.", "fi": "Avaa Chrome ja kerro minulle mikä sää on.", "el": "Άνοιξε το Chrome και πες μου τον καιρό.",
    "cs": "Otevři Chrome a řekni mi, jaké je počasí.", "ro": "Deschide Chrome și spune-mi cum este vremea.", "hu": "Nyisd meg a Chrome-ot és mondd meg, milyen az időjárás.",
    "he": "פתח את Chrome ותגיד לי מה מזג האוויר.", "id": "Buka Chrome dan beri tahu saya bagaimana cuaca hari ini.", "fil": "Buksan ang Chrome at sabihin mo ang panahon ngayon.",
    "vi": "Mở Chrome và cho tôi biết thời tiết hôm nay.", "th": "เปิด Chrome แล้วบอกอากาศวันนี้", "sw": "Fungua Chrome na uniambie hali ya hewa leo.",
    "en": "Open Chrome and tell me the weather.", "hi": "अभी Chrome खोलो और मौसम बताओ।",
}


def phrases(text: str) -> list[str]:
    return [phrase.strip() for phrase in text.split(",")]


# The table

@pytest.mark.parametrize("code", WITH_LINES)
def test_a_language_has_all_it_needs(code: str) -> None:
    tongue = TONGUES[code]
    assert set(tongue.lines) == set(LINES) and all(text.strip() == text != "" for text in tongue.lines.values())
    assert {name for name, text in tongue.lines.items() if "{text}" in text} == {"reminder", "late_reminder"}
    assert {name for name, text in tongue.lines.items() if "{n}" in text} == {"step_limit"}
    assert tongue.yes and tongue.no and tongue.stop and tongue.own and len(tongue.iso3) == 3


def test_the_languages_the_owner_named_are_there() -> None:
    names = {tongue.name for tongue in TONGUES.values()}
    assert {"Punjabi", "Haryanvi", "Korean", "German", "Japanese", "Hindi", "English"} <= names and len(names) == len(TONGUES) > 45
    assert all(tongue.base in TONGUES for tongue in TONGUES.values() if tongue.base) and "Haryanvi" == TONGUES["bgc"].name and TONGUES["bgc"].base == "hi"


def test_the_window_offers_them_all_once() -> None:
    ids = [row["id"] for row in LANGUAGE_ROWS]
    assert ids[0] == "auto" and len(ids) == len(set(ids)) and set(ids) == set(LANGUAGES) - {"hi"}
    assert all(ALLOWED["language"](choice) for choice in ids) and not ALLOWED["language"]("xx")
    json.dumps(LANGUAGE_ROWS)


# Which language it is

@pytest.mark.parametrize("code, text", ASKED.items(), ids=ASKED)
def test_a_sentence_gives_itself_away(code: str, text: str) -> None:
    assert language_of(text) == code


@pytest.mark.parametrize("text", ["open chrome and die in the game", "play la vie en rose for me", "what is the menu del dia", "I want to eat en route", "Tell me about the der die das rule",
                                  "make a new folder on my desktop", "Search for cafe con leche near me"])
def test_english_with_foreign_words_stays_english(text: str) -> None:
    assert language_of(text) == "en"


def test_the_last_language_follows_the_owner() -> None:
    last = LastLanguage("auto")
    seen = []
    for text, heard in ((ASKED["ko"], "ko"), ("ok", "en"), (ASKED["de"], ""), ("Öffne Spotify", "de"), (ASKED["hi"], "hi"), ("Spotify kholo", "ur"), (ASKED["pa"], "pa"), (ASKED["en"], "en")):
        last.follow(text, heard)
        seen.append(last.now)
    assert seen == ["ko", "ko", "de", "de", "hi", "hi", "pa", "en"]


def test_a_few_english_words_change_nothing() -> None:
    last = LastLanguage("auto")
    for before in ("hi", "de", "ko"):
        last.follow(ASKED[before], before)
        for text in ("Thank you.", "open chrome", "Very good", "ok"):
            last.follow(text, "en")
        assert last.now == before
    last.follow("What is the time in Delhi?", "en")
    assert last.now == "en"


def test_a_chosen_language_counts_from_the_start_and_english_alone_never_changes() -> None:
    last = LastLanguage("ta")
    assert last.now == "ta" and bool(last)
    last.choose("bgc")
    assert last.now == "hi" and chosen_language(last) == "Haryanvi" and "Haryanvi" in CHOSEN_LANGUAGE.format(name=chosen_language(last))
    last.choose("en")
    last.follow(ASKED["ko"])
    assert last.now == "en" and not last
    assert [chosen_language(LastLanguage(choice)) for choice in ("auto", "both", "hi", "en")] == [""] * 4


@pytest.mark.parametrize("choice, now", [("pa", "pa"), ("ur", "ur"), ("auto", "hi"), ("ko", "hi")])
def test_punjabi_and_urdu_written_down_as_hindi_stay_what_was_chosen(choice: str, now: str) -> None:
    last = LastLanguage(choice)
    last.follow("आज मौसम केहो जैसा है?")
    assert last.now == now


def test_siblings_go_on_as_they_were() -> None:
    assert [language_of(TONGUES[code].lines["done"], code) for code in ("mr", "ne", "uk", "as", "ru", "bn")] == ["mr", "ne", "uk", "as", "ru", "bn"]
    assert language_of("Который час, скажи мне это?", "uk") == "ru" and language_of(ASKED["hi"], "mr") == "hi" and language_of(ASKED["bn"], "as") == "bn" and language_of(ASKED["ar"], "ur") == "ar"
    assert language_of("Ada masalah dan saya tidak bisa buka", "ms") in ("ms", "id") and language_of("det er på en og jeg", "da") == "da" and language_of("det er på en og jeg", "no") == "no"


# Yes, no and stop

@pytest.mark.parametrize("code", WITH_LINES)
def test_yes_no_and_stop(code: str) -> None:
    tongue = TONGUES[code]
    assert [phrase for phrase in phrases(tongue.yes) if yes_or_no(phrase, code) != "yes"] == []
    assert [phrase for phrase in phrases(tongue.no) if yes_or_no(phrase, code) != "no"] == []
    assert [phrase for phrase in phrases(tongue.stop) if not is_stop(phrase, code)] == []
    assert [phrase for phrase in phrases(tongue.yes) if is_stop(phrase, code)] == []
    assert [phrase for phrase in phrases(tongue.stop) if yes_or_no(phrase, code) == "yes"] == []


@pytest.mark.parametrize("code", WITH_LINES)
def test_what_jarvis_asks_is_never_a_yes_of_its_own(code: str) -> None:
    lines = TONGUES[code].lines
    assert [name for name in lines if yes_or_no(lines[name], code) == "yes" or is_stop(lines[name], code)] == []


def test_a_word_only_counts_in_its_own_language() -> None:
    assert yes_or_no("ja", "de") == "yes" and yes_or_no("ja", "hi") == "unclear" and yes_or_no("ja") == "unclear"
    assert yes_or_no("네.", "en") == "yes" and yes_or_no("はい？", "ja") == "unclear" and yes_or_no("sí, pero no", "es") == "no"
    assert is_stop("자비스, 멈춰") and is_stop("ਜਾਰਵਿਸ ਰੁਕੋ") and not is_stop("basta", "en") and is_stop("basta", "it")


def test_its_name_in_other_alphabets() -> None:
    for text, rest in (("ジャービス、天気を教えて", "天気を教えて"), ("헤이 자비스 날씨 알려 줘", "날씨 알려 줘"), ("Джарвис, открой Chrome", "открой Chrome"), ("ਹੇ ਜਾਰਵਿਸ, ਮੌਸਮ ਦੱਸੋ", "ਮੌਸਮ ਦੱਸੋ"), ("贾维斯打开Chrome", "打开Chrome")):
        assert strip_wake_words(text) == rest


# What is said

@pytest.mark.parametrize("code", WITH_LINES)
def test_its_own_lines_come_in_the_language(code: str) -> None:
    said: list[tuple[str, ...]] = []
    for line in (NOT_HEARD, STEP_LIMIT.filled(n=40), REMINDER.filled(text="Zoom", end="")):
        say_line(line, code, lambda *words: said.append(words))
    assert [len(words) for words in said] == [2, 2, 2] and "40" in said[1][0] and "Zoom" in said[2][0]
    assert [words[1] for words in said] == [speakable(NOT_HEARD.en), speakable(STEP_LIMIT.en.format(n=40)), "A reminder: Zoom"]
    card = card_line("Shall I delete 3 files?", "")
    assert card.said_in(code) == LOOK_FIRST.said_in(code) != card.en and card.said_in("en") == card.said_in("hi") == "Shall I delete 3 files?"


def test_the_shelf_knows_them_as_they_are_said() -> None:
    assert [text for text in other_lines() if speakable(text, language_of(text) or "") != text] == []


def test_a_reminder_in_another_language_is_not_left_to_the_built_in_voice() -> None:
    assert spoken_reminder("치과 가기").en == "You have a reminder. It's on the screen." and "치과 가기" in spoken_reminder("치과 가기").said_in("ko")


@pytest.mark.parametrize("text, sentences", [("終わりました。次は？", 2), ("ٹھیک ہے۔ ہو گیا۔", 2), ("完成了！好的。", 2), ("ਹੋ ਗਿਆ। ਠੀਕ ਹੈ।", 2), ("Listo. ¿Algo más?", 2)])
def test_sentences_end_with_their_own_marks(text: str, sentences: int) -> None:
    assert len(split_sentences(text, final=True)[0]) == sentences


@pytest.mark.parametrize("code, text", [(code, text) for code, text in ASKED.items() if code != "en"], ids=[code for code in ASKED if code != "en"])
def test_a_reply_goes_to_the_voice_whole_and_never_to_the_built_in_one(code: str, text: str) -> None:
    said: list[tuple[str, ...]] = []
    feed = SpeechFeed(lambda *words: said.append(words), LastLanguage("auto"))
    feed.start_request()
    feed.begin()
    feed.add(text)
    feed.end()
    assert "".join(words[0] for words in said).replace(" ", "") == speakable(text).replace(" ", "") and {words[1:] for words in said} == {("",)}
    letters = [char for char in text if char.isalnum()]
    assert [char for char in speakable(text) if char.isalnum()] == letters or code == "hi"


# What ElevenLabs gets

class Link:
    """Takes down what is asked, and hears what the test says."""

    def __init__(self, *heard: Transcript | ServiceProblem) -> None:
        self.said: list[dict[str, str]] = []
        self.asked: list[dict[str, str]] = []
        self.heard = list(heard)

    def prepare(self) -> None: ...

    def speak(self, voice: str, body: dict[str, str], whole: bool, token: CancelToken, seconds: float) -> Iterator[np.ndarray]:
        self.said.append(body)
        yield np.zeros(4, np.int16)

    def hear(self, samples: Any, modest: bool, token: CancelToken, seconds: float, languages: dict[str, str]) -> Transcript:
        self.asked.append(languages)
        found = self.heard.pop(0)
        if isinstance(found, Exception):
            raise found
        return found


@pytest.mark.parametrize("code, text", ASKED.items(), ids=ASKED)
def test_the_right_model_speaks(code: str, text: str) -> None:
    link = Link()
    asker = Asker(link, "eleven_flash_v2_5", lambda model: None)
    list(asker.say("v", text, "Before.", CancelToken()))
    [body] = link.said
    assert body["model_id"] == ("eleven_flash_v2_5" if code in FAST_VOICE else ALL_VOICES_MODEL)
    assert body.get("language_code") == (None if code == "en" else code) and ("previous_text" in body) == (code in FAST_VOICE)


def test_a_short_sentence_is_said_in_the_language_of_the_talk() -> None:
    link = Link()
    list(Asker(link, "m", lambda model: None).say("v", "Listo.", "", CancelToken(), "es"))
    assert link.said[0]["language_code"] == "es" and language_to_say("Chrome", "en") is None


def service(choice: str, now: str, *heard: Transcript | ServiceProblem) -> tuple[VoiceService, Link]:
    last = LastLanguage(choice)
    last.now = now
    link = Link(*heard)
    settings = SimpleNamespace(language=choice, voice_model="m", voice_service="auto", voice_id="v", voice_name="n")
    made = VoiceService(SimpleNamespace(voice_url="http://localhost"), settings, save=lambda values: None, emit=lambda event: None, on_change=lambda: None, language=last)
    made._asker = Asker(link, "m", lambda model: None)
    return made, link


def heard_as(text: str, language: str, certainty: float = 1.0, is_told: bool = False) -> Transcript:
    return Transcript(text, -0.1, -0.1, language, is_told, certainty)


SOUND = np.zeros(1600, np.int16)


def test_a_sentence_is_heard_without_naming_a_language() -> None:
    made, link = service("auto", "hi", heard_as(ASKED["ko"], "kor"))
    heard = made.hear(SOUND, CancelToken())
    assert link.asked == [{}] and heard.language == "ko" == code_of("kor") and heard.is_clear and heard.is_sure and not heard.is_english


def test_a_doubtful_word_is_heard_once_more_with_the_language_until_here() -> None:
    made, link = service("auto", "en", heard_as("Huh.", "eng", 0.38), heard_as("हाँ।", "hin", 1.0, True))
    assert made.hear(SOUND, CancelToken()).text == "हाँ।" and link.asked == [{}, {"language_code": "hi", "secondary_language_codes": "en"}]
    made, link = service("auto", "ko", heard_as("Ne.", "eng", 0.37), ServiceProblem("refused"), ServiceProblem("refused"))
    assert made.hear(SOUND, CancelToken()).text == "Ne." and link.asked[1] == {"language_code": "ko", "secondary_language_codes": "en"}
    made, link = service("auto", "en", heard_as("Stop.", "eng", 0.98))
    assert made.hear(SOUND, CancelToken()).text == "Stop." and link.asked == [{}]


def test_an_answer_to_a_card_is_told_its_language_at_once() -> None:
    made, link = service("auto", "ja", heard_as("はい。", "jpn", 1.0, True))
    assert made.hear(SOUND, CancelToken(), is_answer=True).language == "" and link.asked == [{"language_code": "ja", "secondary_language_codes": "en"}]


@pytest.mark.parametrize("choice, expected", [("both", ("hi", "en")), ("hi", ("hi", None)), ("en", ("en", None)), ("ko", ("ko", "en")), ("bgc", ("hi", "en")), ("gom", ("mr", "en")), ("auto", (None, None))])
def test_what_a_choice_means_for_listening(choice: str, expected: tuple[str | None, str | None]) -> None:
    fields = listened_for(LastLanguage(choice))
    assert (fields.get("language_code"), fields.get("secondary_language_codes")) == expected
