"""Whose chat is meant by a name, and whether words stand in what the owner has said.

The owner says "Rahul" or "राहुल", their phone knows a "Raahul Sharma 😎", and what was spoken comes as text in either
script. So words are compared by their letters, by the number they stand for, and by their sound.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass
from itertools import groupby
from typing import TYPE_CHECKING, Generic, TypeVar

from jarvis.language import has_devanagari, words_of

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

T = TypeVar("T")

MOST_CLOSE = 5
CLOSE = 0.6
# Two words in different scripts have the same consonants, and nearly the same sound as a whole.
NEARLY = 0.5
LEAST_DIGITS = 8
# With its country, and said digit by digit
MOST_PARTS_OF_NUMBER = 15
# What the head of a chat says behind the name of whom it is with. Anything else there belongs to another name.
BEHIND_THE_NAME = re.compile(
    r"online|(typing|recording audio)(…|\.\.\.)|click here for contact info|last seen ("
    r"(today|yesterday|(mon|tues|wednes|thurs|fri|satur|sun)day|\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}) )?"
    r"at \d{1,2}[:.]\d{2}( ?[ap]\.?m\.?)?",
    re.IGNORECASE,
)
# Joiners, directions, and what makes a sign colourful. Nobody sees or says them, but they stand in many names.
UNSEEN = re.compile(r"[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufe00-\ufe0f\ufeff]")
NUMBER_LENGTH = 10

CONTRACTIONS = {
    "i'm": "i am", "im": "i am", "i'll": "i will", "i've": "i have", "ive": "i have", "i'd": "i would",
    "you're": "you are", "youre": "you are", "you'll": "you will", "you've": "you have", "we're": "we are",
    "we'll": "we will", "we've": "we have", "they're": "they are", "they'll": "they will", "he's": "he is",
    "he'll": "he will", "she's": "she is", "she'll": "she will", "it's": "it is", "it'll": "it will",
    "that's": "that is", "thats": "that is", "there's": "there is", "what's": "what is", "whats": "what is",
    "where's": "where is", "who's": "who is", "how's": "how is", "let's": "let us", "lets": "let us",
    "can't": "can not", "cant": "can not", "cannot": "can not", "won't": "will not", "wont": "will not",
    "don't": "do not", "dont": "do not", "didn't": "did not", "didnt": "did not", "doesn't": "does not",
    "doesnt": "does not", "isn't": "is not", "isnt": "is not", "aren't": "are not", "wasn't": "was not",
    "wasnt": "was not", "couldn't": "could not", "shouldn't": "should not", "wouldn't": "would not",
    "haven't": "have not", "havent": "have not", "hasn't": "has not", "gonna": "going to", "wanna": "want to",
    "o'clock": "oclock",
}  # fmt: skip
UNITS = {
    1: "one ek एक", 2: "two do दो", 3: "three teen तीन", 4: "four char chaar चार", 5: "five paanch panch पाँच पांच",
    6: "six chhe che chhah छह छः छे", 7: "seven saat सात", 8: "eight aath आठ", 9: "nine nau नौ",
}  # fmt: skip
OTHERS = {
    0: "zero shunya शून्य", 10: "ten das दस", 11: "eleven gyarah gyara ग्यारह", 12: "twelve barah bara बारह",
    13: "thirteen terah तेरह", 14: "fourteen chaudah चौदह", 15: "fifteen pandrah pandra पंद्रह पन्द्रह",
    16: "sixteen solah सोलह", 17: "seventeen satrah सत्रह", 18: "eighteen atharah अठारह", 19: "nineteen unnees उन्नीस",
    21: "ikkees इक्कीस", 22: "bais बाईस", 25: "pachees pachis पच्चीस", 35: "paintees पैंतीस", 45: "paintalis पैंतालीस",
    55: "pachpan पचपन", 100: "hundred sau सौ",
}  # fmt: skip
TENS = {
    20: "twenty bees bis बीस", 30: "thirty tees तीस", 40: "forty chalis chalees चालीस", 50: "fifty pachas पचास",
    60: "sixty saath साठ", 70: "seventy sattar सत्तर", 80: "eighty assi अस्सी", 90: "ninety nabbe नब्बे",
}  # fmt: skip
NUMBERS = {word: value for many in (UNITS, OTHERS, TENS) for value, words in many.items() for word in words.split()}

# Who has several names. The owner says one of them, and the phone may know another.
FAMILY = tuple(
    frozenset(names.split())
    for names in (
        "mom mum mummy mumma mommy maa ma mother ammi amma aai mataji माँ मां मम्मी मम्मा अम्मी अम्मा आई",
        "dad daddy papa pappa father abbu abba baba pitaji पापा डैडी डैड अब्बू बाबा",
        "bhai brother bro bhaiya bhaiyya भाई भैया",
        "didi sister sis behen behan दीदी बहन",
        "wife biwi patni पत्नी बीवी",
        "husband hubby pati पति",
        "son beta बेटा",
        "daughter beti बेटी",
    )
)
# "Rahul Papa" is somebody else than Rahul, but "Rahul Bhai" is Rahul.
SOMEBODY_ELSE = frozenset().union(*(FAMILY[place] for place in (0, 1, 4, 5, 6, 7)), {"parents", "family"})
# What people put behind a name, and what makes nobody else of it
FILLERS = frozenset(
    "new old jio airtel vi bsnl home whatsapp wa mobile phone number no personal ji jee dear my meri mera".split()
)

SIGNS = {
    "ा": "aa", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o",
    "ॅ": "e",
}  # fmt: skip
VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
    "ऑ": "o", "ऍ": "e",
}  # fmt: skip
CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n", "प": "p",
    "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v", "श": "sh", "ष": "sh",
    "स": "s", "ह": "h",
}  # fmt: skip
WITH_A_DOT = {"ज": "z", "फ": "f", "ड": "r", "ढ": "rh", "क": "k", "ख": "kh", "ग": "g"}
VIRAMA, DOT, NASALS = "्", "़", "ंँ"
# The same sound, spelled in several ways
SPELLINGS = (
    ("ksh", "ks"), ("chh", "ch"), ("ph", "f"), ("ck", "k"), ("sch", "sh"), ("ee", "i"), ("oo", "u"), ("ou", "au"),
    ("w", "v"), ("x", "ks"), ("q", "k"), ("y", "i"),
)  # fmt: skip


@dataclass(frozen=True)
class Pick(Generic[T]):
    """What fits a name: exactly one thing, several, or none, and then what comes close."""

    one: T | None = None
    several: tuple[T, ...] = ()
    close: tuple[T, ...] = ()


def pick(asked: str, things: Sequence[T], name_of: Callable[[T], str]) -> Pick[T]:
    """The thing that is meant by a name. A whole name goes before a part of one."""
    names = [(thing, name_of(thing)) for thing in things]
    wanted = tokens(asked)
    raw = _bare(asked)
    fits: tuple[Callable[[str], bool], ...] = (
        lambda name: _bare(name) == raw,
        lambda name: tokens(name) == wanted,
        lambda name: _is_run_as_a_whole(wanted, tokens(name)),
    )
    for fit in fits:
        if found := [thing for thing, name in names if fit(name)]:
            return Pick(one=found[0]) if len(found) == 1 else Pick(several=tuple(found))
    held = [(thing, name) for thing, name in names if wanted and _holds(tokens(name), wanted)]
    sure = [thing for thing, name in held if not _is_somebody_else(wanted, tokens(name))]
    if len(sure) == 1:
        return Pick(one=sure[0])
    if sure:
        return Pick(several=tuple(sure))
    return Pick(close=_closest(asked, names, [thing for thing, _ in held]))


def names_of_family(asked: str) -> tuple[str, ...]:
    """The other names for the same relative, or nothing for any other name."""
    words = tokens(asked)
    group = next((group for group in FAMILY if len(words) == 1 and words[0] in group), frozenset())
    return tuple(sorted(group - set(words), key=lambda name: (has_devanagari(name), len(name))))


def is_family(asked: str, name: str) -> bool:
    """Whether both are names for the same relative: "mom" and "Mummy 😍"."""
    one, other = tokens(asked), [word for word in tokens(name) if word not in FILLERS]
    return len(one) == len(other) == 1 and any(one[0] in group and other[0] in group for group in FAMILY)


def is_relative(name: str) -> bool:
    words = tokens(name)
    return len(words) == 1 and any(words[0] in group for group in FAMILY)


def in_latin(name: str) -> str:
    """A Hindi name as people write it in Latin letters: राहुल शर्मा is rahul sharma."""
    return " ".join(_transcribed(word).replace("aa", "a") if has_devanagari(word) else word for word in words_of(name))


# Whether words stand in others


def tokens(text: str) -> list[str]:
    """The words of a text, evened out: small letters, "I am" for "I'm", digits for numbers, "8 pm" for "8PM"."""
    text = UNSEEN.sub("", unicodedata.normalize("NFC", text)).lower().replace("’", "'").replace("‘", "'")
    # 7:30 and 1,000 are one number each, and p.m. is one word.
    text = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", text)
    text = re.sub(r"\b([ap])\.\s?m\b\.?", r"\1m", text)
    text = re.sub(r"(?<=\d)(?=[^\W\d_])|(?<=[^\W\d_])(?=\d)", " ", text)
    words: list[str] = []
    for word in words_of(text):
        word = word.strip("'")
        whole = CONTRACTIONS.get(word) or word.removesuffix("'s").replace("'", "")
        words += whole.split()
    return _with_digits(words)


def is_same_word(one: str, other: str) -> bool:
    """By letters, or by sound: Aakash and Akash, hoon and hun, राहुल and Rahul."""
    if one == other:
        return True
    if one.isdecimal() or other.isdecimal():
        return False
    is_mixed = has_devanagari(one) != has_devanagari(other)
    return any(_sounds_alike(way, other_way, is_mixed) for way in _ways(one) for other_way in _ways(other))


def is_run(part: Sequence[str], whole: Sequence[str]) -> bool:
    """Whether these words stand in the others, one behind the other and without a gap."""
    starts = range(len(whole) - len(part) + 1) if part else ()
    return any(all(map(is_same_word, part, whole[at : at + len(part)])) for at in starts)


def as_said(name: str, said: Sequence[str]) -> tuple[str, ...]:
    """The name as the owner themselves has said it, one part from each request that has one. () if a word is missing.

    "राहुल" for Rahul, "mummy" for Mom, and "Rahul" and "Sharma" from "Text Rahul" and "The Sharma one".
    """
    wanted, parts = tokens(name), []
    for request in said:
        words = words_of(request)
        if relative := next((word for word in words if is_family(word, name)), ""):
            return (relative,)
        # Words of the name that stand apart can belong to two people: "Rahul and Priya Sharma".
        belongs = [any(_is_in(one, wanted) for one in tokens(word)) for word in words]
        together = [list(group) for is_part, group in groupby(range(len(words)), belongs.__getitem__) if is_part]
        if together:
            parts.append(" ".join(words[place] for place in max(together, key=len)))
    return tuple(parts) if wanted and _holds(tokens(" ".join(parts)), wanted) else ()


def number_as_said(digits: str, said: Sequence[str]) -> tuple[str, ...]:
    """The words or groups of digits in which the owner has given a phone number. () if they haven't."""
    for words in map(words_of, said):
        for end in range(1, len(words) + 1):
            for start in range(end - 1, max(end - MOST_PARTS_OF_NUMBER, 0) - 1, -1):
                given = " ".join(words[start:end])
                if is_same_number(digits, digits_in(given).replace(" ", "")):
                    return (given,)
    return ()


def part_that_was_said(name: str, said: Sequence[str]) -> str:
    """The longest beginning of the name that the owner has said: "Rahul" of "Rahul Sharma"."""
    words = name.split()
    parts = (" ".join(words[:length]) for length in range(len(words), 0, -1))
    return next((part for part in parts if as_said(part, said)), "")


def digits_in(text: str) -> str:
    """All digits of a text, also those that were spoken as words. Runs of other words between them are a space."""
    pieces: list[str] = []
    for word in tokens_apart(text):
        if word.isdecimal():
            pieces.append(word)
        elif pieces and pieces[-1] != " ":
            pieces.append(" ")
    return "".join(pieces).strip()


def tokens_apart(text: str) -> list[str]:
    """Like tokens(), but a number that is said digit by digit stays that way."""
    words = words_of(re.sub(r"(?<=\d)[\s().-]+(?=\d)", "", unicodedata.normalize("NFC", text).lower()))
    return [str(NUMBERS[word]) if word in NUMBERS else "".join(map(_as_ascii, word)) for word in words]


def as_number(text: str) -> str:
    """The digits of a phone number with its country, or "" when it isn't one. Without a country it is an Indian one."""
    if re.search(r"[^\d\s()+.\-]", text) or not text.strip():
        return ""
    digits = "".join(_as_ascii(char) for char in text if char.isdecimal())
    if len(digits) < LEAST_DIGITS:
        return ""
    if "+" in text:
        return digits
    digits = digits.removeprefix("00").removeprefix("0")
    return f"91{digits}" if len(digits) == NUMBER_LENGTH and digits[0] in "6789" else digits


def is_same_number(one: str, other: str) -> bool:
    return len(one) >= LEAST_DIGITS and one[-NUMBER_LENGTH:] == other[-NUMBER_LENGTH:]


def sound(word: str) -> str:
    """How a word sounds, as far as spelling tells. An "a" inside of it isn't always written, so it is left out."""
    said = _transcribed(word) if has_devanagari(word) else word
    for spelled, simple in SPELLINGS:
        said = said.replace(spelled, simple)
    said = re.sub(r"c(?=[eiy])", "s", said)
    said = re.sub(r"c(?!h)", "k", said)
    said = re.sub(r"(.)\1+", r"\1", said)
    return said[:1] + said[1:-1].replace("a", "") + said[-1:] if len(said) > 2 else said


def _is_in(word: str, others: Sequence[str]) -> bool:
    return any(is_same_word(word, other) for other in others)


def _ways(word: str) -> tuple[str, ...]:
    """मैं is written "main" and "mai", नहीं "nahin" and "nahi"."""
    is_open_end = has_devanagari(word) and word[-1] in NASALS and len(word) > 1
    return (word, word[:-1]) if is_open_end else (word,)


def _sounds_alike(one: str, other: str, is_mixed: bool) -> bool:
    first, second = sound(one), sound(other)
    if first == second:
        return True
    # An English word in Hindi letters: "minute" and मिनट have only their consonants in common.
    bare = _consonants(one)
    is_near = is_mixed and bare and bare == _consonants(other)
    return bool(is_near) and difflib.SequenceMatcher(None, first, second).ratio() >= NEARLY


def _consonants(word: str) -> str:
    """The least that two spellings of a word have in common, also of an English one written in Hindi letters."""
    said = sound(word)
    said = re.sub(r"(?<=[bcdgjkpt])h", "", said) if not said.startswith(("ch", "sh")) else said
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiou]", "", said))


def _transcribed(word: str) -> str:
    said: list[str] = []
    chars = list(unicodedata.normalize("NFD", word))
    for place, char in enumerate(chars):
        after = chars[place + 1] if place + 1 < len(chars) else ""
        if char in CONSONANTS:
            said.append(WITH_A_DOT.get(char, CONSONANTS[char]) if after == DOT else CONSONANTS[char])
            rest = chars[place + 2 :] if after == DOT else chars[place + 1 :]
            # The "a" of a consonant isn't heard at the end of a word.
            if rest and rest[0] not in SIGNS and rest[0] != VIRAMA:
                said.append("a")
        elif char in SIGNS or char in VOWELS:
            said.append(SIGNS.get(char) or VOWELS[char])
        elif char in NASALS:
            said.append("n")
        elif char not in (VIRAMA, DOT):
            said.append(_as_ascii(char))
    return "".join(said)


def _with_digits(words: list[str]) -> list[str]:
    """Puts digits for the words of numbers. "twenty five" is one number, and so is "do" in Hindi, which stays apart."""
    done: list[str] = []
    is_tens = False
    for word in words:
        value = NUMBERS.get(word)
        if value is None:
            done.append("".join(map(_as_ascii, word)))
            is_tens = False
        elif is_tens and value in UNITS:
            done[-1] = str(int(done[-1]) + value)
            is_tens = False
        else:
            done.append(str(value))
            is_tens = value in TENS
    return done


def _as_ascii(char: str) -> str:
    return str(unicodedata.decimal(char)) if char.isdecimal() else char


def _bare(name: str) -> str:
    """Without emojis and small differences, but with every other sign."""
    seen = UNSEEN.sub("", unicodedata.normalize("NFC", name))
    kept = "".join(char for char in seen if unicodedata.category(char) not in ("So", "Sk", "Me", "Cf", "Co"))
    return " ".join(kept.lower().split()) or name.strip()


def _is_run_as_a_whole(one: list[str], other: list[str]) -> bool:
    return len(one) == len(other) and is_run(one, other)


def _holds(name: list[str], wanted: list[str]) -> bool:
    return all(_is_in(word, name) for word in wanted)


def _is_somebody_else(wanted: list[str], name: list[str]) -> bool:
    """Whether the rest of the name makes another person of it."""
    rest = [word for word in name if not _is_in(word, wanted)]
    if len(wanted) == 1 and any(wanted[0] in group for group in FAMILY):
        return any(word not in FILLERS and not word.isdecimal() for word in rest)
    return any(word in SOMEBODY_ELSE for word in rest)


def _closest(asked: str, names: list[tuple[T, str]], first: list[T]) -> tuple[T, ...]:
    """Things whose name may be meant. Nothing is done with them before the owner has said so."""
    wanted = in_latin(asked).lower()

    def likeness(name: str) -> float:
        whole = in_latin(name).lower()
        parts = [whole, *whole.split()]
        return max(difflib.SequenceMatcher(None, wanted, part).ratio() for part in parts)

    rated = [(likeness(name), thing) for thing, name in names]
    ranked = sorted(rated, key=lambda one: one[0], reverse=True)
    close = first + [thing for ratio, thing in ranked if ratio >= CLOSE and thing not in first]
    return tuple(close[:MOST_CLOSE])
