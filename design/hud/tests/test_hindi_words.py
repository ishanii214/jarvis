"""Hindi and Hinglish without an app: K3 to K5 of docs/FEATURE-2-HINDI.md, the lines of section 8 where they are made, and what K17 says about settings, secrets and voices.

What Jarvis then says and hears is in test_hindi_talk.py; K1 and K2 are in test_language.py."""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from bench import Bench, real_bench
from fake_elevenlabs import the_voices
from helpers import HINDI, PROGRAM, exact, put
from hindi_lines import BESIDE_A_CARD, COUNTDOWN, DONE, ENGLISH, LINES, LOOK_FIRST, NOT_HEARD, NUMBERS, ONE_MOMENT, ONLY_ENGLISH, PROBLEMS, YES_OR_NO, hindi, in_words, nfc, questions
from jarvis.brain.problems import problem
from jarvis.language import LastLanguage
from jarvis.lines import Line, reminder_line, say_line, spoken_reminder, when_due
from jarvis.safety.approvals import make_card
from jarvis.safety.levels import Level
from jarvis.safety.secrets import looks_secret
from jarvis.settings import Settings, load_settings
from jarvis.voice.choice import best_voices
from jarvis.voice.text import SpeechFeed, is_spoken_stop, is_stop, speakable, split_sentences, yes_or_no
from test_problems import SPEC_PROBLEMS
from test_tools import furnish, save_skill

DEVANAGARI_DIGITS = str.maketrans("0123456789", "०१२३४५६७८९")


# ---------------------------------------------------------------------------------------------------------------------
# K3: Jarvis never answers its own question
# ---------------------------------------------------------------------------------------------------------------------

def ends_of(line: str) -> list[str]:
    """The last word, the last two, the last three and all of it, the way a recogniser may write them down."""
    words = line.split()
    parts = [" ".join(words[-n:]) for n in (1, 2, 3)] + [line]
    return [form for part in parts for form in (part, part.rstrip("?।"), part.rstrip("?।") + "।", re.sub("[?।,]", "", part), part.replace("ँ", "ं"))]


@pytest.mark.parametrize("line", questions())
def test_k03_no_question_answers_itself(line: str) -> None:
    # What a folder, a skill, a page, a file or an app is called; a no does no harm
    may_say_no = any(name in line for name in ("नहीं फ़ोल्डर", "नहीं नाम", "नहीं कहीं", "नहीं से", "नहीं में", "stop"))
    for heard in ends_of(line):
        assert not is_stop(heard) and yes_or_no(heard) in (("unclear", "no") if may_say_no else ("unclear",)), heard


@pytest.mark.parametrize("line", questions())
def test_k03_not_even_roughly(line: str) -> None:
    """Microphones catch only part of it, and "खोलूँ" is one sound away from "खोलो"."""
    words = re.sub("[?।,]", "", line).split()
    for first, second in (("ूँ", "ो"), ("ूँ", "ू"), ("ूँ", "ें"), ("ऊँ", "ओ"), ("ऊँ", "ऊ"), ("गा", ""), ("गा", "गी"), ("े", "ो")):
        last = re.sub(f"{first}$", second, words[-1])
        for heard in (last, " ".join([*words[-2:-1], last]), " ".join([*words[-3:-1], last])):
            assert yes_or_no(heard) != "yes", heard


@pytest.mark.parametrize("line", [*BESIDE_A_CARD, *questions()])
def test_k03_nothing_that_is_said_beside_a_card_agrees(line: str) -> None:
    """Any number of words from its end, and any single part of it between two marks. A no or a stop would do no harm."""
    words = line.split()
    ends = [" ".join(words[-n:]) for n in range(1, len(words) + 1)]
    parts = [part.strip() for part in re.split("[।?]", line) if part.strip()]
    for heard in [*ends, *parts]:
        for form in (heard, re.sub("[?।,]", "", heard), nfc(heard), f"{heard} जी"):
            assert yes_or_no(form) != "yes", form


def test_k03_every_line_is_no_stop() -> None:
    """Otherwise Jarvis would stop itself."""
    for where, lines in LINES:
        for line in [re.sub(r"\{[^}]*\}", "2", line) for line in lines]:
            for heard in ends_of(line):
                assert not is_stop(heard) and not is_spoken_stop(heard), (where, heard)


# ---------------------------------------------------------------------------------------------------------------------
# K4: sentences
# ---------------------------------------------------------------------------------------------------------------------

SENTENCES = [
    ("हो गया। फ़ाइल Documents में है।", ["हो गया।", "फ़ाइल Documents में है।"]),
    ("हो गया।और?", ["हो गया।", "और?"]),
    ("डॉ. शर्मा आए हैं।", ["डॉ. शर्मा आए हैं।"]),
    ("Rs. 500 ka bill hai.", ["Rs. 500 ka bill hai."]),
    ("प्रो. मिश्रा और डॉ. वर्मा ने रु. 500 दिए। बस।", ["प्रो. मिश्रा और डॉ. वर्मा ने रु. 500 दिए।", "बस।"]),
    ("rs. 500 aur RS. 20 hue. Theek hai?", ["rs. 500 aur RS. 20 hue.", "Theek hai?"]),
    ("एक॥दो॥ तीन", ["एक॥", "दो॥", "तीन"]),
    ("उसने कहा, “हो गया।” फिर चला गया।", ["उसने कहा, “हो गया।”", "फिर चला गया।"]),
    ("(हो गया।)अब बताइए।", ["(हो गया।)", "अब बताइए।"]),
    ("क्या? हाँ! अच्छा… ठीक है।", ["क्या?", "हाँ!", "अच्छा…", "ठीक है।"]),
    ("बैटरी 82.5% है। अभी 3.5 घंटे चलेगी।", ["बैटरी 82.5% है।", "अभी 3.5 घंटे चलेगी।"]),
    ("Ho gaya hai. File Documents mein hai.", ["Ho gaya hai.", "File Documents mein hai."]),
    ("Ho gaya hai.", ["Ho gaya hai."]),
]


@pytest.mark.parametrize("text, expected", SENTENCES)
def test_k04_sentences(text: str, expected: list[str]) -> None:
    assert split_sentences(text, final=True) == (expected, "")
    for size in (1, 2, 3, 7, 1000):                         # however the reply arrives, it is cut in the same places
        said: list[str] = []
        feed = SpeechFeed(lambda words, *_: said.append(words))
        feed.start_request()
        feed.begin()
        for first in range(0, len(text), size):
            feed.add(text[first:first + size])
        feed.end()
        assert said == [speakable(sentence) for sentence in expected], size


def test_k04_a_sentence_is_said_as_soon_as_it_is_over() -> None:
    said: list[str] = []
    feed = SpeechFeed(lambda words, *_: said.append(words))
    feed.start_request()
    feed.begin()
    feed.add("फ़ाइल मिल गई।")
    feed.add(" अ")
    assert said == [speakable("फ़ाइल मिल गई।")]
    feed.add("ब खोल रहा हूँ")
    assert len(said) == 1
    feed.end()
    assert said[1] == "अब खोल रहा हूँ"


def words_for(line: str) -> str:
    """The numbers of a line of section 8 as words."""
    return nfc(re.sub(r"\d+", lambda number: "सौ" if number[0] == "100" else in_words(int(number[0])), line))


@pytest.mark.parametrize("line", [*[line for _, lines in LINES for line in lines if not re.search(r"\d:\d", line)], *PROBLEMS.values()])
def test_k04_nothing_but_numbers_changes(line: str) -> None:
    for number in (1, 2, 40, 99, 100):
        text = re.sub(r"\{(?:n|m)\}", str(number), line)
        text = re.sub(r"\{[^}]*\}", "Documents", text)
        assert speakable(text) == words_for(text)
        assert re.search(r"\d", speakable(text)) is None


@pytest.mark.parametrize("text, spoken", [
    ("**हो गया।** फ़ाइल `Documents` में है।", "हो गया। फ़ाइल Documents में है।"),
    ("ठीक है ✔️", "ठीक है"), ("👍 हो गया।", "हो गया।"), ("[यह लिंक](https://example.com/a?b=1) देखिए।", "यह लिंक देखिए।"),
    ("ज़्यादा जानकारी https://www.example.com/hi/page पर है।", "ज़्यादा जानकारी www.example.com पर है।"),
    ("*बहुत* अच्छा, _सच में_।", "बहुत अच्छा, सच में।"), ("राम॥", "राम॥"), ("क़िताब, फ़ोन, बड़ा, ढूँढ़ना, अं, अः, ऋण, श्री, क्ष, त्र, ज्ञ", "क़िताब, फ़ोन, बड़ा, ढूँढ़ना, अं, अः, ऋण, श्री, क्ष, त्र, ज्ञ"),
])
def test_k04_what_the_voice_gets(text: str, spoken: str) -> None:
    """No vowel sign, nasal or dot may get lost, and nothing that only the eye needs may be read out."""
    assert speakable(text) == nfc(spoken)


# ---------------------------------------------------------------------------------------------------------------------
# K5: numbers
# ---------------------------------------------------------------------------------------------------------------------

def table_of_numbers() -> list[tuple[str, str]]:
    lines = HINDI.split("| In the reply | For the voice |", 1)[1].splitlines()[2:]
    rows = lines[:next(i for i, line in enumerate(lines) if not line.startswith("|"))]
    return [(cells[0], cells[1]) for cells in ([cell.strip().strip("`") for cell in line.split("|")[1:-1]] for line in rows)]


def in_a_sentence(number: str, words: str) -> None:
    """In both scripts, and with both kinds of digits."""
    for digits in (number, number.translate(DEVANAGARI_DIGITS)):
        for frame in ("यहाँ {} लोग हैं।", "Yahan {} log hain.", "{} लोग हैं।", "कुल ({}) हैं।", "अब {}, और नहीं।", "क्या यह {}?"):
            assert speakable(frame.format(digits)) == nfc(frame.format(words)), (frame, digits)


@pytest.mark.parametrize("text, spoken", table_of_numbers())
def test_k05_the_table(text: str, spoken: str) -> None:
    assert speakable(text) == nfc(spoken)
    if "MP3" not in text:
        assert speakable(text.translate(DEVANAGARI_DIGITS)) == nfc(spoken)


def test_k05_0_to_99() -> None:
    assert len(NUMBERS) == len(set(NUMBERS)) == 100
    for number, words in enumerate(NUMBERS):
        in_a_sentence(str(number), words)


@pytest.mark.parametrize("number, words", [
    ("100", "सौ"), ("101", "एक सौ एक"), ("110", "एक सौ दस"), ("200", "दो सौ"), ("999", "नौ सौ निन्यानवे"), ("1,000", "एक हज़ार"), ("1,001", "एक हज़ार एक"), ("1,099", "एक हज़ार निन्यानवे"),
    ("1,100", "ग्यारह सौ"), ("1,101", "ग्यारह सौ एक"), ("1,999", "उन्नीस सौ निन्यानवे"), ("2,000", "दो हज़ार"), ("2,100", "दो हज़ार एक सौ"), ("99,999", "निन्यानवे हज़ार नौ सौ निन्यानवे"),
    ("1,00,000", "एक लाख"), ("1,00,001", "एक लाख एक"), ("10,00,000", "दस लाख"), ("1,00,00,000", "एक करोड़"), ("12,34,56,789", "बारह करोड़ चौंतीस लाख छप्पन हज़ार सात सौ नवासी"),
    ("99,99,99,999", "निन्यानवे करोड़ निन्यानवे लाख निन्यानवे हज़ार नौ सौ निन्यानवे"), ("1,00,00,00,000", "सौ करोड़"),
])
def test_k05_large_numbers(number: str, words: str) -> None:
    in_a_sentence(number, words)
    plain = number.replace(",", "")
    if len(plain) < 10:                                     # longer ones without commas are read digit by digit
        in_a_sentence(plain, words)


def test_k05_commas_of_other_countries() -> None:
    in_a_sentence("1,234,567", "बारह लाख चौंतीस हज़ार पाँच सौ सड़सठ")


def by_the_clock(hour: int, minute: int, half: str = "") -> str:
    """Section 7, rule 1, written down a second time."""
    day = hour if not half else hour % 12 + (12 if half == "pm" else 0)
    part = next(name for start, name in ((20, "रात"), (16, "शाम"), (12, "दोपहर"), (4, "सुबह"), (0, "रात")) if day >= start) + " " if half or not 1 <= day <= 12 else ""
    name = day % 12 or 12
    if minute == 45:
        return f"{part}पौने {in_words(name % 12 + 1)} बजे"
    said = {0: f"{in_words(name)} बजे", 15: f"सवा {in_words(name)} बजे", 30: {1: "डेढ़ बजे", 2: "ढाई बजे"}.get(name, f"साढ़े {in_words(name)} बजे")}
    return part + said.get(minute, f"{in_words(name)} बजकर {in_words(minute)} मिनट")


def test_k05_the_second_writing_agrees_with_the_document() -> None:
    assert by_the_clock(9, 5) == "नौ बजकर पाँच मिनट" and by_the_clock(9, 30) == "साढ़े नौ बजे" and by_the_clock(12, 0, "am") == "रात बारह बजे" and by_the_clock(12, 0, "pm") == "दोपहर बारह बजे"
    assert by_the_clock(16, 30) == "शाम साढ़े चार बजे" and by_the_clock(5, 45, "pm") == "शाम पौने छह बजे" and by_the_clock(0, 45) == "रात पौने एक बजे"


@pytest.mark.parametrize("hour", range(24))
def test_k05_every_hour(hour: int) -> None:
    for minute in (0, 1, 5, 15, 29, 30, 45, 59):
        words = by_the_clock(hour, minute)
        for form in {f"{hour}:{minute:02}", f"{hour:02}:{minute:02}"}:
            in_a_sentence(form, words)
            for behind in (" बजे", " baje", " Baje"):
                in_a_sentence(form + behind, words)
        if 1 <= hour <= 12:
            for half in ("am", "pm"):
                words = by_the_clock(hour, minute, half)
                for behind in (f" {half}", f" {half.upper()}", half.upper(), f" {half.upper()} बजे"):
                    in_a_sentence(f"{hour}:{minute:02}{behind}", words)


@pytest.mark.parametrize("text, spoken", [
    # times next to other things
    ("मीटिंग 9:30-10:30 बजे है।", "मीटिंग साढ़े नौ बजे-साढ़े दस बजे है।"), ("दुकान 10:00 से 18:00 तक खुली है।", "दुकान दस बजे से शाम छह बजे तक खुली है।"),
    ("3 दिसंबर 19:30 बजे का रिमाइंडर था।", "तीन दिसंबर शाम साढ़े सात बजे का रिमाइंडर था।"), ("Alarm 6:00 AM par hai, bus 6:40 par, theek hai?", "Alarm सुबह छह बजे par hai, bus छह बजकर चालीस मिनट par, theek hai?"),
    # rule 2: long numbers, and those that begin with 0
    ("9876543210 पर call करें।", "नौ आठ सात छह पाँच चार तीन दो एक शून्य पर call करें।"), ("98765-43210 पर call करें।", "नौ आठ सात छह पाँच चार तीन दो एक शून्य पर call करें।"),
    ("1800 123 4567 पर call करें।", "एक आठ शून्य शून्य एक दो तीन चार पाँच छह सात पर call करें।"), ("STD code 022 है।", "STD code शून्य दो दो है।"), ("कमरा 007 है।", "कमरा शून्य शून्य सात है।"),
    ("Account 123456789012 hai.", "Account एक दो तीन चार पाँच छह सात आठ नौ शून्य एक दो hai."),
    # rule 3: money
    ("₹1 है।", "एक रुपया है।"), ("₹2 है।", "दो रुपये है।"), ("₹ 500 है।", "पाँच सौ रुपये है।"), ("Rs 500 ka hai.", "पाँच सौ रुपये ka hai."), ("Rs.500 ka hai.", "पाँच सौ रुपये ka hai."),
    ("रु 500 और रु. 20 हैं।", "पाँच सौ रुपये और बीस रुपये हैं।"), ("₹500.00 है।", "पाँच सौ रुपये है।"), ("₹1.00 है।", "एक रुपया है।"), ("₹0.50 है।", "पचास पैसे है।"), ("₹2.01 है।", "दो रुपये एक पैसा है।"),
    ("₹1,00,000 है।", "एक लाख रुपये है।"), ("₹2 lakh hai.", "दो lakh रुपये hai."), ("₹2.5 crore का है।", "ढाई crore रुपये का है।"), ("₹3 हज़ार है।", "तीन हज़ार रुपये है।"),
    ("$20 का है।", "बीस डॉलर का है।"), ("€20 का है।", "बीस यूरो का है।"), ("£1,249.50 का है।", "बारह सौ उनचास दशमलव पाँच शून्य पाउंड का है।"), ("$1.5 million का है।", "डेढ़ million डॉलर का है।"),
    ("$99.99 का है।", "निन्यानवे दशमलव नौ नौ डॉलर का है।"), ("₹500, ₹600 और ₹700 हैं।", "पाँच सौ रुपये, छह सौ रुपये और सात सौ रुपये हैं।"),
    # rule 4: signs
    ("100% हो गया।", "सौ प्रतिशत हो गया।"), ("82 % है।", "बयासी प्रतिशत है।"), ("25°C है।", "पच्चीस डिग्री है।"), ("25° है।", "पच्चीस डिग्री है।"), ("−5° है।", "माइनस पाँच डिग्री है।"),
    ("तापमान -12.5°C था।", "तापमान माइनस साढ़े बारह डिग्री था।"), ("COVID-19 का टीका है।", "COVID-उन्नीस का टीका है।"), ("10-12 लोग हैं।", "दस-बारह लोग हैं।"),
    ("स्क्रीन 1920×1080 की है।", "स्क्रीन उन्नीस सौ बीस गुणा एक हज़ार अस्सी की है।"), ("5 × 3 = 15 होता है।", "पाँच गुणा तीन बराबर पंद्रह होता है।"), ("10÷4=2.5 है।", "दस भाग चार बराबर ढाई है।"),
    ("2 ≈ 2.1 माना है।", "दो लगभग दो दशमलव एक माना है।"), ("5×3=15 hota hai, theek hai?", "पाँच गुणा तीन बराबर पंद्रह hota hai, theek hai?"), ("3×-2 = -6 है।", "तीन गुणा माइनस दो बराबर माइनस छह है।"),
    ("₹50 × 3 = ₹150 है।", "पचास रुपये गुणा तीन बराबर एक सौ पचास रुपये है।"),
    # rule 5: halves and other decimals, and what is no single number
    ("0.5 किलो है।", "आधा किलो है।"), ("1.5 घंटे हैं।", "डेढ़ घंटे हैं।"), ("2.5 घंटे हैं।", "ढाई घंटे हैं।"), ("3.5 घंटे हैं।", "साढ़े तीन घंटे हैं।"), ("99.5 है।", "साढ़े निन्यानवे है।"),
    ("100.5 है।", "सौ दशमलव पाँच है।"), ("3.14 है।", "तीन दशमलव एक चार है।"), ("0.05 है।", "शून्य दशमलव शून्य पाँच है।"), ("1,2,3 सब हैं।", "एक,दो,तीन सब हैं।"),
    ("192.168.1.1 पता है।", "एक सौ बानवे.एक सौ अड़सठ.एक.एक पता है।"),
    # a number that touches a Latin letter stays
    ("MP3, 4K, A4, H2O और 10GB वाला है।", "MP3, 4K, A4, H2O और 10GB वाला है।"), ("Version v1.2.0 aa gaya hai.", "Version v1.2.0 aa gaya hai."),
    ("Windows 11 और iPhone 15 है।", "Windows ग्यारह और iPhone पंद्रह है।"),
])
def test_k05_in_other_company(text: str, spoken: str) -> None:
    assert speakable(text) == nfc(spoken)


@pytest.mark.parametrize(("text", "spoken"), [
    # a star between two digits is a sign, anywhere else it is markdown
    ("5*3=15 होता है।", "पाँच गुणा तीन बराबर पंद्रह होता है।"), ("5 * 3 = 15 hota hai, theek hai?", "पाँच गुणा तीन बराबर पंद्रह hota hai, theek hai?"),
    ("**2*3*4 = 24** है।", "दो गुणा तीन गुणा चार बराबर चौबीस है।"), ("*5* और *3* हैं।", "पाँच और तीन हैं।"), ("**5** और **3** हैं।", "पाँच और तीन हैं।"),
    ("* 5 सेब हैं।", "पाँच सेब हैं।"), ("1* दूध है।", "एक दूध है।"), ("5* 2 कमरे हैं।", "पाँच दो कमरे हैं।"),
    # what people write behind an amount
    ("कीमत Rs. 500/- है।", "कीमत पाँच सौ रुपये है।"), ("₹1,250/- लगेंगे।", "बारह सौ पचास रुपये लगेंगे।"), ("500/- रुपये हैं।", "पाँच सौ रुपये हैं।"),
    ("Rs.500/-, Rs.600/- aur Rs.700/- hai.", "पाँच सौ रुपये, छह सौ रुपये aur सात सौ रुपये hai."), ("24/7 खुला है।", "चौबीस/सात खुला है।"),
    # an amount is no phone number, however long it is
    ("यह ₹1000000000 का है।", "यह सौ करोड़ रुपये का है।"), ("Rs 10000000000 ka hai.", "एक हज़ार करोड़ रुपये ka hai."), ("$10000000000 का है।", "एक हज़ार करोड़ डॉलर का है।"),
    # codes
    ("आपका OTP 482913 है।", "आपका OTP चार आठ दो नौ एक तीन है।"), ("OTP: 482913 है।", "OTP: चार आठ दो नौ एक तीन है।"), ("Aapka OTP hai 4821.", "Aapka OTP hai चार आठ दो एक."),
    ("ओटीपी 482913 है।", "ओटीपी चार आठ दो नौ एक तीन है।"), ("Aapka PIN 4821 hai.", "Aapka PIN चार आठ दो एक hai."), ("मेरा पिन 1100 है।", "मेरा पिन एक एक शून्य शून्य है।"),
    ("पिन कोड 110001 है।", "पिन कोड एक एक शून्य शून्य शून्य एक है।"), ("पिनकोड 110001 है।", "पिनकोड एक एक शून्य शून्य शून्य एक है।"), ("PIN code 110001 hai.", "PIN code एक एक शून्य शून्य शून्य एक hai."),
    ("कोड है 482 913।", "कोड है चार आठ दो नौ एक तीन।"), ("कोड 482-913 है।", "कोड चार आठ दो नौ एक तीन है।"),
    ("कोड 10 मिनट तक चलेगा।", "कोड दस मिनट तक चलेगा।"), ("OTP 3 बार भेजा है।", "OTP तीन बार भेजा है।"), ("इस कोड से ₹1500 बचेंगे।", "इस कोड से पंद्रह सौ रुपये बचेंगे।"),
])
def test_k05_stars_amounts_and_codes(text: str, spoken: str) -> None:
    assert speakable(text) == nfc(spoken)


@pytest.mark.parametrize(("text", "spoken"), [
    ("5*3=15", "5 times 3 equals 15"), ("It is 5 * 3 = 15.", "It is 5 times 3 equals 15."), ("**5 * 3 = 15**", "5 times 3 equals 15"), ("It costs Rs. 500/-.", "It costs Rs. 500."), ("₹500/- only.", "500 rupees only."),
    ("1* Milk", "1 Milk"), ("* 5 apples", "5 apples"), ("*5* and *3*", "5 and 3"), ("It is open 24/7.", "It is open 24/7."), ("A 4* 5-room hotel.", "A 4 5-room hotel."),
])
def test_k05_stars_and_amounts_in_english(text: str, spoken: str) -> None:
    assert speakable(text) == spoken


@pytest.mark.parametrize("sign", ["^", "**", "~", "<", ">", "|", "#", "_", "\\", "·", "→"])
@pytest.mark.parametrize("sentence", ["It is 2{}8 here.", "यह 2{}8 है।"])
def test_k05_two_numbers_never_become_one(sentence: str, sign: str) -> None:
    """A sign that the voice leaves out leaves a space: 2^8 isn't 28."""
    assert speakable(sentence.format(sign)) not in (sentence.format(""), nfc("यह अट्ठाईस है।"))


@pytest.mark.parametrize("text, spoken", [
    ("खर्च -₹500 का है।", "खर्च माइनस पाँच सौ रुपये का है।"), ("Balance -$20 hai.", "Balance माइनस बीस डॉलर hai."), ("घाटा −₹1.5 लाख है।", "घाटा माइनस डेढ़ लाख रुपये है।"),
])
def test_k05_less_than_nothing(text: str, spoken: str) -> None:
    """A debt must not be read out as money that is there."""
    assert speakable(text) == nfc(spoken)


@pytest.mark.parametrize("text", ["सिर्फ़₹500 दिए।", "कुल₹1,250 है।", "US$50 का है।", "कुल$20 हैं।"])
def test_k05_words_stay_apart(text: str) -> None:
    """Without a blank in front of the sign, the number words must not grow together with the word before them."""
    before = re.match(r"[^₹$]+", nfc(text))
    assert before and speakable(text).split()[0] == before[0]


@pytest.mark.parametrize("text", [
    "Your battery is at 82%.", "The bill is US$1,250.", "Call 98765 43210 now.", "It starts at 16:30.", "The word नमस्ते has 6 letters, I think.", "It is -2°C outside today.", "Room 007 is free.",
])
def test_k05_english_sentences_keep_their_digits(text: str) -> None:
    assert speakable(text) == text


def test_k05_pounds_and_euros_in_english_stay_as_they_were() -> None:
    assert speakable("That costs £1,249.50 or €20 today.") == "That costs 1249.50 pounds or 20 euros today."


# ---------------------------------------------------------------------------------------------------------------------
# Section 8: the lines where they are made (K15 says them)
# ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def real(tmp_path: Path) -> Any:
    bench = real_bench(tmp_path)
    yield bench
    bench.power.cancel()


CARDS: list[tuple[str, dict[str, Any], str]] = [
    ("open_website", {"url": "http://192.168.1.1/"}, hindi("`open_website`")),
    *[("open_website", {"url": url}, hindi("an email or WhatsApp draft")) for url in ("https://wa.me/?text=x", "https://mail.google.com/mail/?view=cm&to=a@b.com")],
    ("read_file", {"path": "{elsewhere}"}, hindi("`read_file`", 0)), ("read_file", {"path": r"Documents\My Passwords.txt"}, hindi("`read_file`", 1)),
    ("write_file", {"path": "{new}", "text": "x"}, hindi("`write_file`, new", 0)), ("write_file", {"path": "{elsewhere}", "text": "x", "mode": "append"}, hindi("`write_file`, new", 1)),
    ("write_file", {"path": r"Documents\notes.txt", "text": "x", "mode": "replace"}, hindi("`write_file`, new", 2)),
    ("write_file", {"path": r"Documents\new.html", "text": "x"}, hindi("`write_file`, a web page", 0)), ("write_file", {"path": r"Documents\new.css", "text": "x"}, hindi("`write_file`, a web page", 0)),
    ("write_file", {"path": "{page}", "text": "x", "mode": "append"}, hindi("`write_file`, a web page", 1)), ("write_file", {"path": "{page}", "text": "x", "mode": "replace"}, hindi("`write_file`, new", 2)),
    ("move_files", {"moves": [{"paths": [r"Documents\notes.txt", r"Documents\b.txt"], "folder": "Pictures"}]}, hindi("`move_files`", 0, n=2, folder_name="Pictures")),
    ("move_files", {"moves": [{"paths": [r"Documents\notes.txt"], "folder": r"Documents\नया घर"}]}, hindi("`move_files`", 1, folder_name="नया घर")),
    ("move_files", {"moves": [{"paths": [r"Documents\notes.txt", r"Documents\b.txt"], "folder": "Pictures"}, {"paths": [r"Documents\old"], "folder": "Music"}]},
     hindi("`move_files`", 2, n=3, m=2)),
    ("rename_files", {"renames": [{"path": r"Documents\notes.txt", "new_name": "c.txt"}]}, hindi("`rename_files`", 0)),
    ("rename_files", {"renames": [{"path": r"Documents\old", "new_name": "older"}]}, hindi("`rename_files`", 1)),
    ("rename_files", {"renames": [{"path": r"Documents\notes.txt", "new_name": "c.txt"}, {"path": r"Documents\old", "new_name": "older"}]}, hindi("`rename_files`", 2, n=2)),
    ("delete_files", {"paths": [r"Documents\notes.txt", r"Documents\b.txt"]}, hindi("`delete_files`", 0, n=2)), ("delete_files", {"paths": [r"Documents\notes.txt"]}, hindi("`delete_files`", 1)),
    *[("power", {"action": action} | now, hindi("`power`: shut down", n)) for n, action in enumerate(("shut_down", "restart", "sleep")) for now in ({}, {"minutes": 0})],
    *[("power", {"action": action, "minutes": 90}, hindi("`power` in", n, n=90)) for n, action in enumerate(("shut_down", "restart", "sleep"))],
    ("power", {"action": "sleep", "minutes": 1}, hindi("`power` in", 2, n=1)),
    ("start_with_windows", {"on": True}, hindi("`start_with_windows`")), ("look_at_screen", {}, hindi("`look_at_screen`", 0)), ("read_clipboard", {}, hindi("`look_at_screen`", 1)),
    ("run_skill", {"name": "count_words", "inputs": [{"name": "text", "value": "one two"}]}, hindi("`run_skill`", name_with_spaces="count words")),
    # These are asked about every time.
    ("run_powershell", {"script": "x", "purpose": "x"}, hindi("`run_powershell`")), ("run_python", {"code": "import os", "purpose": "x"}, hindi("`run_powershell`")),
    ("open_file", {"path": r"Downloads\setup.exe"}, hindi("`open_file`", 1, file_name="setup.exe")), ("open_file", {"path": "{page}"}, hindi("`open_file`", 0, file_name="page.html")),
    ("write_file", {"path": r"Documents\run2.bat", "text": "x"}, hindi("`write_file`, what can run")),
    ("rename_files", {"renames": [{"path": r"Documents\notes.txt", "new_name": "c.bat"}]}, hindi("`rename_files`", 3)),
    ("delete_files", {"paths": [r"Documents\old"]}, hindi("`delete_files`", 2, folder_name="old")),
    ("remember", {"fact": "The code of the door is on the back."}, hindi("`remember`")),
]


@pytest.mark.parametrize("tool, args, line", CARDS, ids=[f"{n}-{row[0]}" for n, row in enumerate(CARDS)])
def test_k15_every_card_has_its_hindi_question(real: Bench, tmp_path: Path, tool: str, args: dict[str, Any], line: str) -> None:
    furnish(real)
    save_skill(real)
    places = {"{elsewhere}": str(put(tmp_path / "work" / "plan.txt", "Hello")), "{new}": str(tmp_path / "work" / "new.txt"), "{page}": str(put(real.paths.documents / "page.html", "<p>"))}
    args = {name: places.get(value, value) if isinstance(value, str) else value for name, value in args.items()}
    card = real.card(tool, **args)
    assert card is not None and (card.level, card.spoken_hindi) == (Level.ASK, line)
    # The English line has no Hindi but the names of the owner's own things.
    assert card.spoken.endswith("?") and all(part.isascii() or part in line for part in card.spoken.split())


def test_k15_a_card_without_a_question_of_its_own() -> None:
    """The owner is asked to look first, so that no card is silent."""
    card = make_card(tool="x", level=Level.ASK, title="?", rows=(), yes="Yes")
    assert (card.spoken_hindi, card.spoken) == (LOOK_FIRST, ENGLISH[LOOK_FIRST])


@pytest.mark.parametrize("code", SPEC_PROBLEMS)
def test_k15_every_problem(code: str) -> None:
    line, shown = problem(code, "claude-opus-5-6").spoken, SPEC_PROBLEMS[code].text
    assert line.hi == PROBLEMS[code]
    assert shown.startswith(line.en) and line.en.endswith(".") and len(split_sentences(line.en, final=True)[0]) == 1


def test_k15_the_document_has_them_all() -> None:
    assert set(PROBLEMS) == set(SPEC_PROBLEMS) and len(LINES) == 29


@pytest.mark.parametrize("line, english", ENGLISH.items())
def test_k15_both_languages_go_to_the_voice(line: str, english: str) -> None:
    """With Hindi comes what the built-in voice says instead."""
    for language, expected in (("hi", (nfc(line), english)), ("en", (english,))):
        said: list[tuple[str, ...]] = []
        say_line(Line(english, line), language, lambda *texts: said.append(texts))
        assert said == [expected]


def test_k15_which_language() -> None:
    last = LastLanguage("both")
    assert last.now == "en"
    for typed, now in (("ok", "en"), ("kya haal hai", "hi"), ("ok", "hi"), ("42", "hi"), ("", "hi"), ("open chrome", "hi"), ("net slow h", "hi"), ("what is the time in Delhi", "en"), ("haan", "hi"),
                       ("Tell me more about it", "en"), ("आवाज़ कम करो", "hi"), ("yes", "hi"), ("The word नमस्ते means hello.", "en")):
        last.follow(typed)
        assert last.now == now, typed
    always = LastLanguage("hi")
    always.follow("Tell me more about it, please")
    assert always.now == "hi"


# Reminders

NOW = datetime(2026, 12, 25, 21, 0)
DUE = {timedelta(hours=1, minutes=30): ("19:30", "19:30"), timedelta(days=1, hours=1, minutes=30): ("yesterday at 19:30", "कल 19:30"),
       timedelta(days=4, hours=1, minutes=30): ("Monday at 19:30", "सोमवार 19:30"), timedelta(days=22, hours=1, minutes=30): ("3 December at 19:30", "3 दिसंबर 19:30")}


@pytest.mark.parametrize("ago", DUE)
def test_k16_when_it_was_due(ago: timedelta) -> None:
    assert when_due(NOW - ago, NOW) == Line(*DUE[ago])


def test_k16_every_day_and_month() -> None:
    days = "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split()
    for n in range(2, 7):
        due = NOW - timedelta(days=n)
        assert when_due(due, NOW).hi == f"{days[due.weekday()]} 21:00" and when_due(due, NOW).en == f"{due:%A} at 21:00"
    months = "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
    for n, month in enumerate(months, 1):
        assert when_due(datetime(2025, n, 7, 8, 5), NOW) == Line(f"7 {datetime(2025, n, 7):%B} at 08:05", f"7 {month} 08:05")
    assert when_due(datetime(2026, 12, 24, 23, 59), datetime(2026, 12, 25, 0, 10)) == Line("yesterday at 23:59", "कल 23:59")
    assert when_due(datetime(2026, 12, 18, 21, 0), NOW).hi == "18 दिसंबर 21:00"                                          # a week ago has the same weekday


LATE = Line("yesterday at 19:30", "कल 19:30")
REMINDERS = [       # text; what the window shows; what the voice says in Hindi; what the built-in voice says
    ("दूध लाना है", "A reminder: दूध लाना है।", "याद दिला दूँ: दूध लाना है।", "You have a reminder. It's on the screen."),
    ("doodh lana hai", "A reminder: doodh lana hai.", "याद दिला दूँ: doodh lana hai।", "You have a reminder. It's on the screen."),
    ("call the bank", "A reminder: call the bank.", "याद दिला दूँ: call the bank।", "A reminder: call the bank."),
    ("दूध ले आओ!", "A reminder: दूध ले आओ!", "याद दिला दूँ: दूध ले आओ!", "You have a reminder. It's on the screen."),
    ("दवा ली क्या?", "A reminder: दवा ली क्या?", "याद दिला दूँ: दवा ली क्या?", "You have a reminder. It's on the screen."),
    ("दवा लेनी है।", "A reminder: दवा लेनी है।", "याद दिला दूँ: दवा लेनी है।", "You have a reminder. It's on the screen."),
    ("buy {n} eggs {text}", "A reminder: buy {n} eggs {text}.", "याद दिला दूँ: buy {n} eggs {text}।", "A reminder: buy {n} eggs {text}."),
]


@pytest.mark.parametrize("text, shown, spoken, built_in", REMINDERS, ids=range(len(REMINDERS)))
def test_k16_a_reminder(text: str, shown: str, spoken: str, built_in: str) -> None:
    assert reminder_line(text).en == shown and spoken_reminder(text) == Line(built_in, spoken)
    late = reminder_line(text, LATE)
    assert late.en == shown.replace("A reminder:", "While I was away you had a reminder for yesterday at 19:30:")
    of_late = spoken_reminder(text, LATE)
    assert of_late.hi == spoken.replace("याद दिला दूँ:", "इस बीच कल 19:30 बजे का एक रिमाइंडर था:")
    assert of_late.en == ("While I was away you had a reminder. It's on the screen." if "It's on the screen" in built_in else late.en)


def test_k16_a_late_reminder_is_read_with_words() -> None:
    line = spoken_reminder("दूध लाना है", when_due(datetime(2026, 12, 3, 19, 30), NOW))
    assert speakable(line.hi) == nfc("इस बीच तीन दिसंबर शाम साढ़े सात बजे का एक रिमाइंडर था: दूध लाना है।")


# ---------------------------------------------------------------------------------------------------------------------
# K17 without its pictures: settings, secrets, voices, fonts
# ---------------------------------------------------------------------------------------------------------------------

def test_k17_the_setting(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    settings, notices = load_settings(file)
    assert settings == Settings() and settings.language == "auto" and notices == [] and json.loads(file.read_text(encoding="utf-8"))["language"] == "auto"
    for language in ("auto", "both", "en", "hi", "pa", "ko"):
        file.write_text(json.dumps({"language": language}))
        assert load_settings(file) == (Settings(language=language), [])
    for wrong in ("xx", "EN", "", None, ["hi"], {}, True, 1, "hi,en"):
        file.write_text(json.dumps({"language": wrong}))
        settings, [(_, text)] = load_settings(file)
        assert settings.language == "auto" and text == "In data\\settings.json, language isn't valid. Jarvis uses auto instead.", wrong
        assert json.loads(file.read_text()) == {"language": wrong}, "the file stays as it is"


SECRET = [
    "wifi ka password hunter2 hai", "Wifi ka password hunter2 h", "mera otp 482193 hai", "OTP: 482193", "otp is 482193", "Mera ATM ka pin 4821 hai", "My pin 4821 hai", "मेरा पासवर्ड hunter2 है",
    "पासवर्ड: hunter2", "wifi का पासवर्ड hunter2 है।", "मेरा पिन 4821 है", "ओटीपी 482193 है", "ओटीपी = 482193", "password हंटर2 है", "naya api key abc123 hai", "bank ka passcode 11 22 33 hai", "PASSWORD HUNTER2 HAI",
    "router ka password bahut lamba wala hunter2 hai",
    "Maine naya password rakha hai hunter2", "password badal diya hai ab hunter2", "मैंने पासवर्ड रखा है hunter2", "password badal ke mumbai kar diya hai", "OTP aa gaya hai, 482193",
]
FINE = [
    "password change karna hai", "OTP nahi aa raha hai", "password kya hai",
    "Password manager Bitwarden hai", "password manager ka naam Bitwarden hai", "Uses Bitwarden as a password manager", "Kaam ki files Documents mein hai", "उनका बैंक HDFC है", "Doodh subah 7 baje aata hai",
    "पिनकोड नहीं पता", "Pinky meri behen hai", "The opinion is that it hai", "हैदराबाद में रहते हैं", "Chai pasand hai, coffee nahi", "Birthday 3 December ko hai", "Phone number 98765 43210 hai", "घर का नंबर 022 2345 6789 है",
]


@pytest.mark.parametrize("text", SECRET)
def test_k17_secret(text: str) -> None:
    assert looks_secret(text) is True


@pytest.mark.parametrize("text", FINE)
def test_k17_fine(text: str) -> None:
    assert looks_secret(text) is False


CHRISTMAS, NEW_YEAR = date(2026, 12, 24), date(2027, 1, 1)


def voices_on(day: date, **languages: Any) -> list[dict[str, Any]]:
    """The table of FEATURE-1, 5. languages: what stands in `verified_languages` of the voice with this name."""
    voices = the_voices(datetime(day.year, day.month, day.day, 12).timestamp())
    for voice in voices:
        name = voice["name"].split(" - ")[0]
        if name in languages:
            voice["verified_languages"] = languages[name]
    return voices


SPEAKS_HINDI = [{"language": "en", "model_id": "eleven_v3", "accent": "american", "locale": "en-US"}, {"language": "hi", "model_id": "eleven_flash_v2_5", "accent": "standard", "locale": "hi-IN"}]


def test_k17_voices_that_speak_hindi() -> None:
    before = {day: best_voices(voices_on(day), day, True) for day in (CHRISTMAS, NEW_YEAR)}
    assert [voice.name for voice in before[CHRISTMAS]] == ["Arthur", "Colin", "Dev", "Edgar", "Frank", "Grace", "Mum"]
    now = best_voices(voices_on(CHRISTMAS, Frank=SPEAKS_HINDI), CHRISTMAS, True)
    assert [voice.name for voice in now] == ["Arthur", "Colin", "Dev", "Edgar", "Frank", "Grace", "Mum"], "the same places"
    later = best_voices(voices_on(NEW_YEAR, Frank=SPEAKS_HINDI), NEW_YEAR, True)
    assert [voice.name for voice in later] == ["Arthur", "Edgar", "Colin", "Frank", "Dev", "Grace", "Mum"]
    about = {voice.name: voice.about for voice in later}
    assert about["Frank"] == "male, american, Hindi" and about["Dev"] == "male, american, calm"
    [frank] = [voice.about for voice in now if voice.name == "Frank"]
    assert sorted(frank.split(", ")) == sorted(["male", "american", "Hindi", "may stop on 31 December"])
    # A British voice still comes first, whatever the others speak.
    assert best_voices(voices_on(NEW_YEAR, Dev=SPEAKS_HINDI, Grace=SPEAKS_HINDI), NEW_YEAR, True)[0].name == "Arthur"


def test_k17_with_english_only_nobody_asks_for_hindi() -> None:
    for day in (CHRISTMAS, NEW_YEAR):
        plain, with_hindi = voices_on(day), voices_on(day, Frank=SPEAKS_HINDI, Dev=SPEAKS_HINDI)
        assert best_voices(with_hindi, day) == best_voices(plain, day) == best_voices(with_hindi, day, False)


@pytest.mark.parametrize("odd", [None, "hi", 5, {}, {"language": "hi"}, [], [None], ["hi"], [5], [{"language": None}], [{"language": ["hi"]}], [{"language": "hin"}], [{"language": "Hindi"}], [{"locale": "hi-IN"}]],
                         ids=str)
def test_k17_odd_languages_are_a_no(odd: Any) -> None:
    found = best_voices(voices_on(NEW_YEAR, Frank=odd), NEW_YEAR, True)
    assert [voice.name for voice in found] == ["Arthur", "Edgar", "Colin", "Dev", "Frank", "Grace", "Mum"] and all("Hindi" not in voice.about for voice in found)


def test_k17_fonts() -> None:
    """In every list of names, the font for Hindi stands before the last, general one."""
    css = (PROGRAM / "jarvis" / "ui" / "page.css").read_text(encoding="utf-8")
    lists = re.findall(r"[^:;{}]*,\s*(?:sans-serif|serif|monospace|system-ui)\s*(?=[;}])", css)
    assert len(lists) == 4, lists
    for names in lists:
        *_, hindi_font, general = [name.strip() for name in names.split(",")]
        assert hindi_font == '"Nirmala UI"' and '"' not in general, names


def test_k17_the_version() -> None:
    import jarvis
    assert jarvis.__version__ == "2.0.0"


def test_section_12_the_readme() -> None:
    readme = (PROGRAM / "README.md").read_text(encoding="utf-8")
    block = HINDI.split("```markdown\n", 1)[1].split("\n```", 1)[0]
    assert readme.count(block) == 1 and readme.count("## Hindi and Hinglish") == 1
    assert "What Jarvis listens for: `auto` is any language, `both` is Hindi and English, `en` only English." in readme
    headings = re.findall(r"^## (.+)$", readme, re.M)
    assert "ElevenLabs" in headings[headings.index("Hindi and Hinglish") - 1]


def test_section_7_the_list_is_the_one_of_the_document() -> None:
    from jarvis.voice.numbers import WORDS
    assert list(WORDS) == exact("HINDI_NUMBERS", HINDI).split()


def test_section_8_the_lines_agree_with_each_other() -> None:
    """The names used in these tests are lines of the document."""
    known = {line for _, lines in LINES for line in lines}
    assert {NOT_HEARD, YES_OR_NO, ONLY_ENGLISH, ONE_MOMENT, DONE, *COUNTDOWN.values()} <= known
