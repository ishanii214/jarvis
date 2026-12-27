"""Numbers as Hindi words, because nobody can say how a voice reads digits in the middle of a Hindi sentence."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

# 0 to 99, ten in a line. Hindi has a word of its own for each of them.
HINDI_NUMBERS = """\
शून्य एक दो तीन चार पाँच छह सात आठ नौ
दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस
बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस
तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस
चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास
पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ
साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर
सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी
अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी
नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे
"""
WORDS = HINDI_NUMBERS.split()
UNITS = ((10_000_000, "करोड़"), (100_000, "लाख"), (1_000, "हज़ार"), (100, "सौ"))
HALVES = {0: "आधा", 1: "डेढ़", 2: "ढाई"}
PARTS_OF_DAY = ((20, "रात"), (16, "शाम"), (12, "दोपहर"), (4, "सुबह"), (0, "रात"))
CURRENCIES = {"$": "डॉलर", "€": "यूरो", "£": "पाउंड"}
SIGNS = (("%", "प्रतिशत"), (r"°(?:\s?C\b)?", "डिग्री"))
AMOUNT_NEXT = r"(?=\s*[-−–]?(?:[\d₹$€£]|Rs|रु))"
SIGNS_BETWEEN = (
    ("×", "गुणा"), ("÷", "भाग"), (f"={AMOUNT_NEXT}", "बराबर"), ("≈", "लगभग"), (f"−{AMOUNT_NEXT}", "माइनस")
)
LEAST_DIGIT_BY_DIGIT = 10
LEAST_OF_A_CODE = 4

# \w leaves out the vowel signs, so all that Hindi words are made of is written out.
HINDI = r"\u0900-\u0963\u0970-\u097f"
LETTER = re.compile(rf"[^\W\d_]|[{HINDI}]")
NO_LETTER_BEFORE = rf"(?<![^\W\d_])(?<![{HINDI}])"
NO_LETTER_AFTER = rf"(?![^\W\d_]|[{HINDI}])"

# From its first digit to its last. One that touches a Latin letter is part of a name, such as MP3 or 4K, and stays.
START = r"(?<![A-Za-z\d])(?<!\d[.,])"
END = r"(?![A-Za-z\d]|[.,]\d)"
ANY_NUMBER = r"\d+(?:[.,]\d+)*"
NUMBER = re.compile(START + ANY_NUMBER + END)
ONE_NUMBER = re.compile(r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}|\d+)(?:\.\d+)?")
IN_GROUPS = re.compile(rf"{START}\d{{3,}}(?:[ -]\d{{3,}})*{END}")
# A PIN of the bank, a code from a message, and the postal code.
CODE = re.compile(
    rf"({NO_LETTER_BEFORE}(?:OTP|PIN|code|pincode|ओटीपी|पिन|कोड|पिनकोड){NO_LETTER_AFTER}\s*:?\s*"
    rf"(?:(?:hai|है){NO_LETTER_AFTER}\s*:?\s*)?)({IN_GROUPS.pattern})",
    re.IGNORECASE,
)
MONEY = rf"(?:₹|\$|€|£|{NO_LETTER_BEFORE}(?:Rs|रु)\.?)"
MONEY_BEFORE = re.compile(rf"{MONEY}\s*\Z")
MINUS = re.compile(rf"{NO_LETTER_BEFORE}(?<!\d)[-–](?=(?:{MONEY}\s*|{START}){ANY_NUMBER}{END})")
TIME = re.compile(
    rf"{START}(?<!:)([01]?\d|2[0-3]):([0-5]\d)(?![\d:])"
    rf"(?:\s?([ap])(?:m\b|\.m\.))?(?:\s?(?:baje|बजे){NO_LETTER_AFTER})?(?![A-Za-z])",
    re.IGNORECASE,
)
# With hundreds of thousands and the like, the currency comes last: ₹2 lakh is "two lakh rupees".
AMOUNT = re.compile(
    rf"({MONEY})\s*({ANY_NUMBER}){END}"
    rf"(?:\s?(lakhs?|crores?|million|billion|लाख|करोड़?|हज़?ार){NO_LETTER_AFTER})?",
    re.IGNORECASE,
)


def in_hindi_words(sentence: str) -> str:
    """Writes the numbers in a Hindi sentence as words. It may be in either script, and English words stay."""
    text = unicodedata.normalize("NFC", sentence)
    text = re.sub(r"\d", lambda digit: str(int(digit[0])), text)
    text = _replace(TIME, _time, text)
    text = _replace(CODE, _code, text)
    text = _replace(IN_GROUPS, _digit_by_digit, text)
    for sign, word in SIGNS_BETWEEN:
        text = re.sub(rf"\s*{sign}\s*", f" {word} ", text)
    # While the signs of the currencies are still there
    text = MINUS.sub("माइनस ", text)
    text = _replace(AMOUNT, _amount, text)
    for sign, word in SIGNS:
        text = re.sub(rf"\s*{sign}(?!\w)", f" {word}", text)
        text = re.sub(rf"\s*{sign}", f" {word} ", text)
    return _replace(NUMBER, lambda match: _number(match[0]), text)


def _replace(pattern: re.Pattern[str], in_words: Callable[[re.Match[str]], str], text: str) -> str:
    """Keeps the new words apart from a word that touches the number, as in कुल₹500. But 10वीं is one word."""

    def words_for(match: re.Match[str]) -> str:
        before, after = text[: match.start()][-1:], text[match.end() :][:1]
        ends = " " if LETTER.match(after) and after != "व" else ""
        return (" " if LETTER.match(before) else "") + in_words(match) + ends

    return pattern.sub(words_for, text)


def _time(match: re.Match[str]) -> str:
    hour, minute, half = int(match[1]), int(match[2]), (match[3] or "").lower()
    if half:
        hour = hour % 12 + (12 if half == "p" else 0)
    is_said_plainly = not half and 1 <= hour <= 12
    part = "" if is_said_plainly else next(name for start, name in PARTS_OF_DAY if hour >= start) + " "
    return part + _by_the_clock((hour - 1) % 12 + 1, minute)


def _by_the_clock(hour: int, minute: int) -> str:
    """Quarters and halves have words of their own, and a quarter to six is named after the six."""
    if minute == 0:
        return f"{WORDS[hour]} बजे"
    if minute == 15:
        return f"सवा {WORDS[hour]} बजे"
    if minute == 30:
        return f"{_and_a_half(hour)} बजे"
    if minute == 45:
        return f"पौने {WORDS[hour % 12 + 1]} बजे"
    return f"{WORDS[hour]} बजकर {WORDS[minute]} मिनट"


def _code(match: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", match[2])
    return match[1] + _digits(digits) if len(digits) >= LEAST_OF_A_CODE else match[0]


def _digit_by_digit(match: re.Match[str]) -> str:
    """Phone and account numbers, which are long. An amount can be as long and isn't one."""
    digits = re.sub(r"\D", "", match[0])
    is_amount = MONEY_BEFORE.search(match.string, 0, match.start())
    return match[0] if is_amount or len(digits) < LEAST_DIGIT_BY_DIGIT else _digits(digits)


def _amount(match: re.Match[str]) -> str:
    sign, number, scale = match.groups()
    if scale:
        return f"{_number(number)} {scale} {CURRENCIES.get(sign, 'रुपये')}"
    if sign in CURRENCIES:
        return f"{_number(number)} {CURRENCIES[sign]}"
    rupees, _, paise = number.partition(".")
    if len(paise) != 2:
        return _counted(number, "रुपया", "रुपये")
    parts = []
    if rupees.strip("0") or paise == "00":
        parts.append(_counted(rupees, "रुपया", "रुपये"))
    if paise != "00":
        parts.append(_counted(paise.lstrip("0"), "पैसा", "पैसे"))
    return " ".join(parts)


def _counted(number: str, one: str, many: str) -> str:
    return f"{_number(number)} {one if number == '1' else many}"


def _number(text: str) -> str:
    if not ONE_NUMBER.fullmatch(text):
        # Several with marks between them, such as 1,2,3 or 24.12.2026.
        return re.sub(r"\d+", lambda part: _number(part[0]), text)
    whole, _, decimals = text.replace(",", "").partition(".")
    if not decimals:
        return _digits(whole) if whole.startswith("0") else _whole(int(whole))
    if decimals == "5" and int(whole) < 100:
        return _and_a_half(int(whole))
    return f"{_whole(int(whole))} दशमलव {_digits(decimals)}"


def _whole(number: int) -> str:
    if number == 100:
        return "सौ"
    words = []
    # 1,250 is "twelve hundred fifty".
    for size, name in UNITS[-1:] if 1_100 <= number < 2_000 else UNITS:
        count, number = divmod(number, size)
        if count:
            words += [_whole(count), name]
    if number or not words:
        words.append(WORDS[number])
    return " ".join(words)


def _and_a_half(number: int) -> str:
    return HALVES.get(number, f"साढ़े {WORDS[number]}")


def _digits(digits: str) -> str:
    return " ".join(WORDS[int(digit)] for digit in digits)
