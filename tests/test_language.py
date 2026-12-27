"""Hindi and Hinglish, as far as the first version has them: FEATURE-2 sections 3, 5, 6 and "Its name", checks K1 and K2."""
from __future__ import annotations

import re

import pytest

from helpers import HINDI, PROGRAM, constant, exact
from jarvis.language import has_devanagari, language_of
from jarvis.voice.text import after_name, is_spoken_stop, is_stop, strip_wake_words, yes_or_no
from test_text import NO, NOT_BEFORE_A_STOP, STOP, YES

# ---------------------------------------------------------------------------------------------------------------------
# K1: which language
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, language", [
    # the table of section 3
    ("kitna hogya?", "hi"), ("spotify band kr do", "hi"), ("ye calls and meetings join kr skta h?", "hi"), ("haan", "hi"), ("Volume 40 par set hai.", "hi"),
    ("आपकी Downloads फ़ोल्डर में 3 PDF files हैं।", "hi"),
    ("make a best ai which can do anything", "en"), ("Give it to me on the main screen.", "en"), ("The word नमस्ते means hello.", "en"),
    ("ok", None), ("open chrome", None), ("42", None), ("net slow h", None), ('What does "kya" mean in English?', None),
    # 1: one in Devanagari, and at most twice as many others
    ("नमस्ते", "hi"), ("नमस्ते my friend", "hi"), ("नमस्ते my dear friend", "en"), ("क्रोम खोलो and then open Word", "hi"), ("क्रोम खोलो and then open Word please", "en"),
    ("कल 3 बजे", "hi"), ("क", "hi"),
    # 2: two different ones of the list, or one with two letters among at most four words
    ("Kitna Hogya", "hi"), ("KYA HUA", "hi"), ("please tell me when the next meeting is, thik hai", "hi"), ("open the kholo file", "hi"), ("open the kholo file now", None),
    ("kya kya kya kya kya", None), ("open it h", None), ("h ko", "hi"), ("the word haan, 42 times 7", "hi"),
    # 3 and 4
    ("", None), ("?!", None), ("12:30", None), ("good morning", None), ("good morning Jarvis", "en"), ("main screen par the use", "en"), ("don't do it", "en"),
])
def test_k01_which_language(text: str, language: str | None) -> None:
    assert language_of(text) == language


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?:])\s+|\n+", text) if s.strip()]


def test_k01_english_texts_are_never_hindi() -> None:
    texts = {"SYSTEM_PROMPT": exact("SYSTEM_PROMPT"), "README.md": (PROGRAM / "README.md").read_text(encoding="utf-8").partition("## Hindi and Hinglish")[0]}
    wrong = [(name, s) for name, text in texts.items() for s in sentences(text) if language_of(s) == "hi"]
    assert wrong == [] and len(sentences(texts["SYSTEM_PROMPT"])) > 60


def test_k01_the_words() -> None:
    """The whole list, and none of the English words that are missing on purpose."""
    words = set(exact("HINDI_WORDS", HINDI).split())
    assert set(constant("HINDI_WORDS")) == words and len(words) > 250
    assert not words & set("main me to so par the is in are do hi mat band use ho tum kal zara".split())
    for word in words - {"h"}:
        assert language_of(word) == "hi" and language_of(f"open the {word.upper()} file") == "hi", word


@pytest.mark.parametrize("text, has", [("नमस्ते", True), ("open क now", True), ("3 बजे", True), ("kitna hogya", False), ("", False), ("Zoë", False), ("日本", False), ("Привет", False)])
def test_k01_devanagari(text: str, has: bool) -> None:
    assert has_devanagari(text) is has


# ---------------------------------------------------------------------------------------------------------------------
# K2: words that mean something
# ---------------------------------------------------------------------------------------------------------------------

STOP_HINDI = ["ruk", "ruko", "ruk jao", "bas", "bas karo", "band karo", "chup", "chup raho", "chup karo", "chup ho jao", "rehne do", "jaane do", "chhodo", "chhod do",
              "stop karo", "stop kar do", "cancel karo", "cancel kar do", "रुक", "रुको", "रुक जाओ", "बस", "बस करो", "बंद करो", "चुप", "चुप रहो", "चुप करो", "चुप हो जाओ",
              "रहने दो", "जाने दो", "छोड़ो", "छोड़ दो", "स्टॉप", "स्टॉप करो", "कैंसल", "कैंसल करो", "कैंसल कर दो"]
NO_HINDI = ["nahi", "mat", "mana", "ruk", "ruko", "roko", "rehne", "chhodo", "chhod", "नहीं", "मत", "मना", "रुक", "रुको", "रोको", "रहने", "छोड़ो", "छोड़", "नो", "नॉट", "डोंट", "वेट", "स्टॉप",
            "कैंसल"]
NO_FIRST = ["na", "ना", "न"]
YES_ENGLISH = ["yes", "yeah", "yep", "yup", "sure", "ok", "okay", "go ahead", "do it", "go on", "please do", "approved"]
YES_HINDI = ["haan", "theek hai", "bilkul", "zaroor", "karo", "kar do", "kar lo", "हाँ", "ठीक है", "बिल्कुल", "ज़रूर", "करो", "कर दो", "कर लो", "यस", "ओके"]


def dressed(phrase: str) -> list[str]:
    """The same words the way somebody says or types them."""
    return [phrase, phrase.upper(), phrase.capitalize() + ".", f"{phrase}।", f"Hey Jarvis, {phrase}", f"हे जार्विस, {phrase}", f"arre jarvish {phrase}", f"{phrase} ji", f"{phrase} जी",
            f"{phrase} boss", f"{phrase} yaar", f"{phrase}, sir", f"  {phrase}  please", f"{phrase} भाई!", f"{phrase} प्लीज़"]


@pytest.mark.parametrize("phrase", STOP + STOP_HINDI)
def test_k02_every_stop_phrase(phrase: str) -> None:
    for heard in dressed(phrase):
        assert is_stop(heard), heard
    for heard in (f"gaana {phrase} abhi", f"{phrase} Spotify", f"maine {phrase} kaha tha"):
        assert not is_stop(heard), heard


@pytest.mark.parametrize("phrase", STOP_HINDI)
def test_k02_every_spoken_stop(phrase: str) -> None:
    for heard in (*dressed(phrase), f"arre {phrase}", f"HRS {phrase}", f"suno yaar {phrase}"):
        assert is_spoken_stop(heard), heard
    for heard in (f"gaana abhi tak {phrase}", f"{phrase} Spotify", *(f"{word} {phrase}" for word in NOT_BEFORE_A_STOP if word != phrase.split()[0]), f"abhi mat {phrase}", f"अभी मत {phrase}"):
        assert not is_spoken_stop(heard), heard


@pytest.mark.parametrize("word", NO + NO_HINDI)
def test_k02_every_no(word: str) -> None:
    for heard in (*dressed(word), f"haan {word}", f"{word}, haan", f"हाँ पर {word} अभी", f"theek hai {word} do", f"yes, {word}"):
        assert yes_or_no(heard) == "no", heard


@pytest.mark.parametrize("word", NO_FIRST)
def test_k02_a_no_only_in_front(word: str) -> None:
    for heard in (*dressed(word), f"{word} karo", f"{word}, haan"):
        assert yes_or_no(heard) == "no", heard
    for heard in (f"kar do {word}", f"haan {word}", f"dekho {word} kya hua"):
        assert yes_or_no(heard) == "unclear", heard


@pytest.mark.parametrize("phrase", YES_ENGLISH + YES_HINDI)
def test_k02_every_yes(phrase: str) -> None:
    for heard in (*dressed(phrase), f"haan, {phrase}", f"{phrase}, ok", f"{phrase} {phrase}"):
        assert yes_or_no(heard) == "yes" and not is_stop(heard), heard
    for heard in (f"{phrase}?", f"{phrase}...", f"{phrase}\u2026", f"{phrase}? haan", f"{phrase} aur Chrome bhi", f"usne {phrase} kaha", f"{phrase} lekin", f"{phrase} kya"):
        assert yes_or_no(heard) == "unclear", heard


def test_k02_all_of_the_english_yes_phrases_still_count() -> None:
    assert all(yes_or_no(phrase) == "yes" for phrase in YES)


@pytest.mark.parametrize("heard, meaning", [
    *[(t, "stop") for t in ("Ruko!", "ruk ja yaar", "bs", "bas kr", "band karo", "chup", "rehne de", "chodo", "cancel kr do", "Hey Jarvis, bas!", "रुको।", "बस कर।", "हे जार्विस, रुक जाओ।", "छोड़ो")],
    *[(t, "no") for t in ("nahi", "ni", "nhi ji", "mt kr", "theek hai, mat karo", "haan ruko", "haan, abhi nhi", "kyu nahi", "na", "na kro", "mana kar do", "नहीं।", "नही जी", "मत करो", "ना।",
                          "हाँ पर रुको")],
    *[(t, "yes") for t in ("haan", "Han", "haanji", "ji haan", "thik h", "ji theek hai", "theek hai, kar do", "ok kr de", "haan haan, karo", "haan yaar", "bilkul", "हाँ।", "हां जी", "जी हाँ, कर दीजिए",
                           "ठीक है", "यस।", "ज़रूर")],
    *[(t, "unclear") for t in ("haan?", "Yes?", "haan...", "haan par", "haan lekin", "haan bolo", "haan, Chrome bhi kholo", "kar do na", "band kar do", "kholo", "हाँ?", "हाँ लेकिन", "ठीक है?",
                               "ha", "haa", "haha", "ha ha ha", "ha ji", "hmm", "ji", "accha", "chalo", "हा हा हा", "हम्म", "हूँ", "जी", "अच्छा", "चलो")],
])
def test_k02_the_table(heard: str, meaning: str) -> None:
    assert is_stop(heard) is (meaning == "stop")
    if meaning != "stop":
        assert yes_or_no(heard) == meaning


@pytest.mark.parametrize("texts, meaning", [       # every spelling of the table "Usual | Also written", with _ for a blank
    ("haan han hann haann haanji hanji jihaan jihan", "yes"), ("theek_hai thik_hai thk_h teek_he thek_hai thik_he", "yes"),
    ("nahi nahin nhi nhin nai ni", "no"), ("na naa", "no"), ("mat mt", "no"), ("kar_do kr_do kardo krdo karde krde kr_de kar_dena kar_dijiye kr_dijie", "yes"),
    ("karo kro kijiye kar kr", "yes"), ("kar_lo kr_le kar_lena kr_lijiye", "yes"), ("ruko rko rukna rukiye", "stop"), ("ruk_jao ruk_ja ruk_jaiye", "stop"),
    ("rehne_do rahne_do rhne_de rehne_dijiye", "stop"), ("jaane_do jane_do jane_de", "stop"), ("chhodo chodo", "stop"), ("chhod_do chod_do chod_de chod_dena", "stop"),
    ("bas bs bus", "stop"), ("bilkul bilkool blkul", "yes"), ("zaroor zarur jarur jaroor", "yes"), ("ok okk", "yes"), ("haan_please haan_plz haan_pls", "yes"),
    ("हाँ हां हाँजी जीहाँ हांजी", "yes"), ("नहीं नही नहि", "no"), ("करो कीजिए कीजिये", "yes"), ("कर_दो कर_दे कर_देना कर_दीजिए कर_दीजिये", "yes"), ("कर_लो कर_ले कर_लेना कर_लीजिए", "yes"),
    ("रुक_जाओ रुक_जा रुक_जाइए", "stop"), ("रुको रूको रुकिए रुकिये रुकना", "stop"), ("यस येस", "yes"), ("बिल्कुल बिलकुल", "yes"), ("स्टॉप स्टाप स्टोप", "stop"),
    ("कैंसल कैंसिल केंसल कैन्सल", "stop"), ("छोड़ो छोडो", "stop"), ("ज़रूर जरूर", "yes"),
])
def test_k02_the_usual_forms(texts: str, meaning: str) -> None:
    for text in (each.replace("_", " ") for each in texts.split()):
        assert ("stop" if is_stop(text) else yes_or_no(text)) == meaning, text


def test_k02_marks_that_nobody_sees() -> None:
    """The same word can be stored in several ways (NFC, the dot below, joiners)."""
    for text in ("छो\u0921\u093cो", "छो\u095cो", "छो\u0921ो", "रु\u200cको", "रु\u200dको"):
        assert is_stop(text), [hex(ord(c)) for c in text]
    for text in ("हा\u0901", "हा\u0902", "\u091c\u093c\u0930\u0942\u0930", "\u095b\u0930\u0942\u0930", "ठी\u200dक है"):
        assert yes_or_no(text) == "yes", [hex(ord(c)) for c in text]


@pytest.mark.parametrize("text", ["ji", "जी", "ji ji", "please", "sir", "yaar", "भाई", "Hey Jarvis", "हे जार्विस", "जार्विस", "boss ji"])
def test_k02_politeness_alone_means_nothing(text: str) -> None:
    assert not is_stop(text) and yes_or_no(text) == "unclear"


@pytest.mark.parametrize("heard, left", [
    ("Arre Jarvis, gaana bajao", "gaana bajao"), ("हे जार्विस, क्रोम खोलो।", "क्रोम खोलो।"), ("जार्विस क्रोम खोलो", "क्रोम खोलो"), ("हेय जारविस, टाइम क्या हुआ है?", "टाइम क्या हुआ है?"),
    ("ओके जार्विश रुको", "रुको"), ("Hey Jarwis stop", "stop"), ("Jarvish, kitna hogya?", "kitna hogya?"), ("हाय जर्विस! नमस्ते", "नमस्ते"), ("अरे जार्वीस सुनो", "सुनो"), ("जाविस, हाँ", "हाँ"),
    ("Hey जार्विस, open Chrome", "open Chrome"), ("हे Jarvis, open Chrome", "open Chrome"), ("हे जार्विस। क्रोम खोलो।", "क्रोम खोलो।"), ("हे जार्विस हे जार्विस, रुको", "रुको"),
    ("हे जार्विस", ""), ("जार्विस!", ""),
    ("अरे यार", "अरे यार"), ("arre bhai suno", "arre bhai suno"), ("हे भगवान", "हे भगवान"), ("जार्विसन को बुलाओ", "जार्विसन को बुलाओ"), ("क्या तुम जार्विस हो?", "क्या तुम जार्विस हो?"),
])
def test_k02_its_name(heard: str, left: str) -> None:
    assert strip_wake_words(heard) == left


@pytest.mark.parametrize("heard, left", [
    ("Arre Jarvish, gaana bajao", "gaana bajao"), ("हे जार्विस, क्रोम खोलो।", "क्रोम खोलो।"), ("जार्विश क्रोम खोलो", "क्रोम खोलो"), ("हेलो जाविस, हाँ", "हाँ"), ("हे जोरस, रुको", "रुको"), ("हे जॉइस रुको", "रुको"),
    ("हे जार्विस, जीन्स ढूंढो", "जीन्स ढूंढो"), ("अरे यार क्रोम खोलो", "अरे यार क्रोम खोलो"), ("अभी जाओ", "अभी जाओ"),
])
def test_k02_after_the_name(heard: str, left: str) -> None:
    assert after_name(heard) == left
