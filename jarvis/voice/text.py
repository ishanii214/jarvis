"""Words: which part of a reply is read aloud and how, and what a few spoken or typed words mean."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from difflib import SequenceMatcher
from functools import cache
from itertools import groupby, islice
from typing import Literal

from jarvis.language import (
    LastLanguage,
    has_devanagari,
    is_foreign,
    language_now,
    language_of,
    language_to_say,
    words_of,
)
from jarvis.lines import Line, say_line
from jarvis.tongues import TONGUES
from jarvis.voice.numbers import in_hindi_words

LONGEST_SPOKEN = 6000
LONGEST_NOTE = 200
# The voice works on all sounds of a sentence at once, and needs 0.75 MB of memory for each.
MOST_SOUNDS = 200
# With less than this in front of it, a comma isn't worth a pause.
LEAST_SOUNDS = 60
BREATH = re.compile(r"[;:,–](?= )|(?<= )-(?= )|—")
QUIET_MARKS = set(" .,;:!?'\"()-…–—’“”।॥")
# A Greek letter by itself is a sign, as in "10 kΩ", and the voice knows its name.
GREEK_SIGN = re.compile("(?<![\u0370-\u03ff\u1f00-\u1fff])[\u0370-\u03ff](?![\u0370-\u03ff\u1f00-\u1fff])")

ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "st", "prof", "no", "vs", "etc", "approx", "e.g", "i.e"}
ABBREVIATIONS |= {"rs", "डॉ", "प्रो", "रु"}
# The full stops of Hindi, Chinese and Japanese need no space behind them.
SENTENCE_END = re.compile(r"""(?:[.!?…؟۔]+["'”’»)\]]*(?=\s|$)|[।॥。！？]+["'”’»」』）)\]]*)""")
# An empty line, or a line that starts a list, a heading, a quote, a table or a code block.
PARAGRAPH_END = re.compile(
    r"^[ \t]*(?:\n|[-*+•][ \t]|\d{1,3}[.)][ \t]|#{1,6}[ \t]|>|\||```|~~~)",
    re.MULTILINE,
)

SPOKEN_MARKS = set(" .,;:!?'\"()%&+-/°$₹@…–—’“”।॥¿¡«»‘。、！？，；：「」『』（）・،؛؟۔״׳־")
# Sindhi writes "and" and "in" with a sign.
SIGNS_THAT_ARE_WORDS = set("\u06fd\u06fe")
# Between letters they choose the form of a letter, or keep two words of one apart.
JOINERS = set("\u200c\u200d")
# They choose between the forms of a sign, and have no sound.
FORM_MARKS = range(0xFE00, 0xFE10)
CURRENCIES = {"£": ("pound", "pounds"), "€": ("euro", "euros"), "₹": ("rupee", "rupees"), "$": ("dollar", "dollars")}
AMOUNT = re.compile(
    r"(?<!\w)([£€₹$])\s?(\d+(?:,\d+)*(?:\.\d+)?)(\s(?:thousand|lakh|crore|million|billion|trillion)\b)?"
)
# What the voice leaves out, or reads as something else: "−5" as "5", "1920×1080" as one number, "10–15" as "ten fifteen".
SIGNS = (
    (re.compile(r"=(?=\s*[-−]?[\d£€₹$])"), " equals "),
    (re.compile(r"(?<=\d)–(?=[\d£€₹$])"), " to "),
    (re.compile(r"−|(?<!\w)–(?=\d)"), " minus "),
    (re.compile("×"), " times "),
    (re.compile("÷"), " divided by "),
    (re.compile("≈"), " about "),
)
# Between two digits a star is a sign. Anywhere else it is markdown.
TIMES = re.compile(r"(?<=\d)(\s?)\\?\*\1(?=\d)")
MARKDOWN = r"(?:\*\*|__|~~|`|\*)"
# In India "500/-" says that nothing comes after the rupees.
NOTHING_MORE = re.compile(r"(?<=[\w\u093c])/[-–](?!\w)")
BETWEEN_DIGITS = re.compile(r"(?<=\d)[^\w\s]+(?=\d)")
SIGNS_WITH_WORDS = set("=×÷≈−£€")
# The voice takes 12,50,000 for two numbers.
INDIAN_NUMBER = re.compile(r"\b\d{1,2}(?:,\d\d)+,\d{3}\b")


class SpeechFeed:
    """Takes a reply while it streams and passes on the sentences that are read aloud.

    That is the first paragraph of each stretch of text. A new stretch starts after every tool call.
    """

    def __init__(self, say: Callable[..., None], language: LastLanguage | None = None) -> None:
        self._say = say
        self._language = language
        self._is_foreign = False
        self.said_something = False
        # For a request while nobody is there who could hear it.
        self.is_silent = False
        self._text = ""
        self._done = 0
        self._open = False

    def start_request(self) -> None:
        self.drop()
        self._is_foreign = self.said_something = False

    def begin(self) -> None:
        self._text, self._done, self._open = "", 0, not self.is_silent

    def add(self, text: str) -> None:
        if self._open:
            self._text += text
            self._pass_on(stretch_is_over=False)

    def end(self) -> None:
        """Says what is left of the stretch."""
        if self._open:
            self._pass_on(stretch_is_over=True)
        self._open = False

    def drop(self) -> None:
        """Forgets what hasn't been said."""
        self._text, self._done, self._open = "", 0, False

    def say_line(self, line: Line, language: str = "") -> None:
        """For what Jarvis says by itself. It is in the language that the owner used last, if there is no other."""
        if self.is_silent:
            return
        self.said_something = True
        say_line(line, language or language_now(self._language), self._say)

    def say(self, text: str) -> None:
        """For an English text."""
        words = speakable(text)
        if words and not self.is_silent:
            self.said_something = True
            self._say(words)

    def note(self, text: str) -> None:
        """Says the first sentence of a progress note."""
        sentences, _ = split_sentences(text, final=True)
        if sentences:
            first = sentences[0]
            self._read_out(first if len(first) <= LONGEST_NOTE else first[:LONGEST_NOTE].rsplit(" ", 1)[0])

    def _pass_on(self, stretch_is_over: bool) -> None:
        spoken, is_over = _spoken_part(self._text)
        sentences, rest = split_sentences(spoken[self._done :], final=is_over or stretch_is_over)
        self._done = len(spoken) - len(rest)
        self._open = not is_over
        for sentence in sentences:
            self._read_out(sentence)

    def _read_out(self, sentence: str) -> None:
        """Says a sentence of Claude's. The built-in voice knows only English and stays silent from the first other one
        on, because half an answer would be worse than none. It is all on the screen."""
        now = language_now(self._language)
        words = speakable(sentence, now)
        self._is_foreign = self._is_foreign or language_to_say(words, now) not in ("en", None)
        if not self._is_foreign:
            self.say(sentence)
        elif words and not self.is_silent:
            self.said_something = True
            self._say(words, "")


def split_sentences(text: str, final: bool) -> tuple[list[str], str]:
    """Returns the complete sentences and the rest. final: no more text comes, so the rest is a sentence too."""
    sentences, start = [], 0
    for end in _sentence_ends(text, final):
        sentences.append(text[start:end].strip())
        start = end
    rest = text[start:]
    if final and rest.strip():
        return [*sentences, rest.strip()], ""
    return sentences, "" if final else rest


def pieces(text: str) -> list[str]:
    """Cuts a sentence that is too long for the voice, best where a speaker would take a breath."""
    found = []
    while text:
        end = _end_of_piece(text)
        found.append(text[:end].strip())
        text = text[end:].strip()
    return found


def _end_of_piece(text: str) -> int:
    sounds = breath = word = 0
    for at, char in enumerate(text):
        sounds += _sounds_of(char)
        if sounds > MOST_SOUNDS:
            return breath or word or at
        if char == " ":
            word = at
        elif sounds >= LEAST_SOUNDS and BREATH.match(text, at):
            breath = at + 1
    return len(text)


def _sounds_of(char: str) -> int:
    """Roughly. Digits and signs are read out as words, and capitals often one by one."""
    if char in QUIET_MARKS or "a" <= char <= "z" or has_devanagari(char):
        return 1
    return 5 if "A" <= char <= "Z" else 10


def in_english(text: str) -> str:
    """What the built-in voice can say of a text. Of other alphabets it would read out the names of the letters."""
    words = " ".join(word for word in text.split() if not any(map(is_foreign, GREEK_SIGN.sub("", word))))
    return words if any(char.isalnum() for char in words) else ""


def speakable(sentence: str, now: str = "") -> str:
    """Turns markdown and signs into something that sounds right. now: the language until here."""
    text = unicodedata.normalize("NFC", sentence)
    text = re.sub(r"!?\[([^\]]*)\]\([^)\s]*(?:\s[^)]*)?\)", r"\1", text)
    text = re.sub(r"(?:https?://|(?=www\.))([^\s/?#<>()]+)[^\s<>()]*?(?=[.,;:!?]*(?:[\s<>()]|$))", r"\1", text)
    text = TIMES.sub(r"\1×\1", text)
    text = re.sub(rf"(?<=\d){MARKDOWN}+(?=\d)", " ", text)
    text = re.sub(MARKDOWN, "", text)
    text = re.sub(r"(?<!\w)_(\S.*?)_(?!\w)", r"\1", text)
    text = NOTHING_MORE.sub("", text)
    text = BETWEEN_DIGITS.sub(_apart, text)
    language = language_to_say(text, now)
    if language == "hi":
        text = in_hindi_words(text)
    elif language in ("en", None):
        text = _in_english_words(text)
    text = re.sub(r"[_\\\s]", " ", text)
    text = "".join(filter(_is_spoken, text))
    text = re.sub(r" {2,}", " ", text).strip()
    return text if any(char.isalnum() for char in text) else ""


def _apart(signs: re.Match[str]) -> str:
    """Two numbers stay two where the sign between them is left out: 2^8 isn't 28."""
    return "".join(sign if _is_spoken(sign) or sign in SIGNS_WITH_WORDS else " " for sign in signs[0])


def _is_spoken(char: str) -> bool:
    """Whether it counts for the voice. Hindi writes most of its vowels as marks on other letters."""
    is_mark = unicodedata.category(char) in ("Mn", "Mc") and ord(char) not in FORM_MARKS
    return char.isalnum() or char in SPOKEN_MARKS | SIGNS_THAT_ARE_WORDS | JOINERS or is_mark


def _spoken_part(stretch: str) -> tuple[str, bool]:
    """The part of a stretch that is read aloud, and whether the stretch has got past it."""
    visible = re.search(r"\S", stretch)
    if not visible:
        return stretch, False
    end = PARAGRAPH_END.search(stretch, stretch.rfind("\n", 0, visible.start()) + 1)
    paragraph = stretch[: end.start()] if end else stretch
    if len(paragraph) > LONGEST_SPOKEN:
        ends = [place for place in _sentence_ends(paragraph, final=False) if place <= LONGEST_SPOKEN]
        return paragraph[: ends[-1]] if ends else "", True
    return paragraph, end is not None


def _sentence_ends(text: str, final: bool) -> list[int]:
    ends = []
    for match in SENTENCE_END.finditer(text):
        following = text[match.end() :].lstrip()
        if not following and not final:
            break
        if following[:1].islower() or _is_abbreviation(text, match):
            continue
        ends.append(match.end())
    return ends


def _is_abbreviation(text: str, match: re.Match[str]) -> bool:
    if match[0][0] != ".":
        return False
    word = text[: match.start()].split()[-1:] or [""]
    word = word[0].lstrip("(\"'“‘")
    return word.lower() in ABBREVIATIONS or re.fullmatch("[A-Z]", word) is not None


def _in_english_words(text: str) -> str:
    """Writes signs and amounts as words."""
    for sign, words in SIGNS:
        text = sign.sub(words, text)
    text = AMOUNT.sub(_amount_in_words, text)
    return INDIAN_NUMBER.sub(lambda match: match[0].replace(",", ""), text)


def _amount_in_words(match: re.Match[str]) -> str:
    number = match[2].replace(",", "")
    one, many = CURRENCIES[match[1]]
    return f"{number}{match[3] or ''} {one if number == '1' and not match[3] else many}"


# What a few words mean, whether they are typed or spoken

# Its own name, as people write it and as a speech recogniser does.
NAMES = ("jarvis", "jarvish", "jarwis", "जार्विस", "जारविस", "जर्विस", "जार्वीस", "जाविस", "जार्विश")
# In other alphabets, with the greeting that may stand in front. Some of them put no space behind it.
OTHER_NAMES = re.compile(
    r"^\W*(?:(?:ਹੇ|হে|હે|ஹே|హే|ಹೇ|ഹേ|ହେ|ہے|هي|يا|헤이|ヘイ|ねえ|嘿|эй|привет|γεια|היי|เฮ้)[\s,،、，]*)?"
    r"(?:ਜਾਰਵਿਸ|ਜਾਰਵਿਸ਼|জার্ভিস|জারভিস|জাৰ্ভিছ|જાર્વિસ|જારવિસ|ஜார்விஸ்|ஜாார்விஸ்|జార్విస్|ಜಾರ್ವಿಸ್|ജാർവിസ്|ଜାର୍ଭିସ|"
    r"جاروس|جارویس|جارفيس|자비스|ジャービス|ジャーヴィス|贾维斯|賈維斯|джарвис|джарвіс|τζάρβις|ג׳רוויס|ג'רוויס|ג'ארוויס|"
    r"จาร์วิส)[\s.,;:!?،؛؟۔、，。！？…–—-]*",
    re.IGNORECASE,
)
WAKE_WORDS = re.compile(
    r"^\W*(?:(?:hey|hi|ok|okay|arre|हे|हेय|हाय|अरे|ओके)[\s,]+(?:travis|jervis|javis|{names})|{names})"
    r"(?![\w\u0900-\u0963]|['’]\w)[\s.,;:!?…।–—-]*".replace("{names}", "|".join(NAMES)),
    re.IGNORECASE,
)
# In a recording that began with the name it is one of the first words, however it is spelled.
NAME_IS_WITHIN = 5
LIKE_THE_NAME = 0.6
SURELY_THE_NAME = 0.8


def _plain(text: str) -> list[str]:
    """The words of a text, in which signs that can be written in several ways, or left out, are all the same."""
    text = re.sub("[\u093c\u200c\u200d]", "", unicodedata.normalize("NFC", text))
    return words_of(text.replace("ँ", "ं"))


def _phrases(text: str) -> set[str]:
    return {" ".join(_plain(phrase)) for phrase in text.split(",")}


# Below, the usual spelling comes first and the others after it. A command to a friend and a polite one become the same.
# "Canceled that" is what Whisper sometimes hears.
SPELLINGS = """
    haan: han hann haann haanji hanji jihaan jihan
    theek: thik thk teek thek
    hai: h he
    nahi: nahin nhi nhin nai ni
    na: naa
    mat: mt
    kar: kr
    karo: kro kijiye
    kar do: kardo krdo karde krde
    do: de dena dijiye dijie
    lo: le lena lijiye
    jao: ja jaiye
    ruko: rko rukna rukiye
    rehne: rahne rhne
    jaane: jane
    chhodo: chodo
    chhod: chod
    bas: bs bus
    bilkul: bilkool blkul
    zaroor: zarur jarur jaroor
    ok: okk
    please: plz pls
    cancel: canceled cancelled canceling cancelling
    हाँ: हाँजी जीहाँ
    नहीं: नही नहि
    करो: कीजिए कीजिये
    दो: दे देना दीजिए दीजिये
    लो: ले लेना लीजिए
    जाओ: जा जाइए
    रुको: रूको रुकिए रुकिये रुकना
    यस: येस
    बिल्कुल: बिलकुल
    स्टॉप: स्टाप स्टोप
    कैंसल: कैंसिल केंसल कैन्सल
"""
USUAL = {
    other: " ".join(_plain(usual))
    for usual, others in (line.split(":") for line in SPELLINGS.strip().splitlines())
    for other in _plain(others)
}
POLITE_ENDS = [
    _plain(end)
    for end in "please,jarvis,boss,thanks,thank you,sir,bhai,yaar,सर,भाई,यार,बॉस,प्लीज़,जार्विस".split(",")
]
# In front of these may stand what to stop, as in "gaana band karo". Nobody says that with "ruko" or "bas".
STOPS_A_THING = _phrases(
    "band karo, stop karo, stop kar do, cancel karo, cancel kar do, chhodo, chhod do, rehne do, jaane do, "
    "बंद करो, स्टॉप करो, कैंसल करो, कैंसल कर दो, छोड़ो, छोड़ दो, रहने दो, जाने दो"
)
STOP_PHRASES = STOPS_A_THING | _phrases(
    "stop, stop it, stop that, stop talking, stop now, please stop, cancel, cancel that, cancel it, never mind, "
    "nevermind, forget it, quiet, be quiet, shut up, enough, that's enough, "
    "ruk, ruko, ruk jao, bas, bas karo, chup, chup raho, chup karo, chup ho jao, "
    "रुक, रुको, रुक जाओ, बस, बस करो, चुप, चुप रहो, चुप करो, चुप हो जाओ, स्टॉप, कैंसल"
)
NO_WORDS = _phrases(
    "no, nope, nah, not, don't, dont, stop, cancel, never, wait, leave, "
    "nahi, mat, mana, ruk, ruko, roko, rehne, chhodo, chhod, "
    "नहीं, मत, मना, रुक, रुको, रोको, रहने, छोड़ो, छोड़, नो, नॉट, डोंट, वेट, स्टॉप, कैंसल"
)
# In front of a stop phrase they turn it into its opposite.
NOT_WORDS = _phrases("not, don't, dont, never, nahi, mat, नहीं, मत")
MOST_BEFORE_STOP = 2
# At the end they are just a tag, as in "kar do na".
NO_AT_FIRST = _phrases("na, ना, न")
ENGLISH_YES = _phrases("yes, yeah, yep, yup, sure, ok, okay, go ahead, do it, go on, please do, approved")
YES_PHRASES = ENGLISH_YES | _phrases(
    "haan, theek hai, bilkul, zaroor, karo, kar do, kar lo, "
    "हाँ, ठीक है, बिल्कुल, ज़रूर, करो, कर दो, कर लो, यस, ओके"
)


def strip_wake_words(text: str) -> str:
    """Removes "Hey Jarvis" and the like from the beginning, as often as it is there."""
    while (rest := OTHER_NAMES.sub("", WAKE_WORDS.sub("", text))) != text:
        text = rest
    return text


def after_name(text: str) -> str:
    """For a recording that began with the name. Whisper spells it as it likes: Jardis, JRS, Hejavas."""
    for word in islice(re.finditer(r"\S+", text), NAME_IS_WITHIN):
        if _is_like_the_name("".join(_plain(word[0].lower()))):
            return strip_wake_words(text[word.end() :].lstrip(" .,;:!?…।–—-"))
    return strip_wake_words(text)


def _is_like_the_name(word: str) -> bool:
    return (
        word in NAMES
        or word[:1] + word[-1:] in ("js", "जस")
        or SequenceMatcher(None, word, "jarvis").ratio() > LIKE_THE_NAME
    )


def place_of_name(text: str) -> Literal["called", "mentioned", ""]:
    """Whether somebody talks to Jarvis or about it. Here the recording may hold anything, so the name has to be spelled
    nearly right: "Travis" and "service" are other words."""
    words = _plain(text.lower())
    for at, word in enumerate(words):
        if word in NAMES or SequenceMatcher(None, word, "jarvis").ratio() > SURELY_THE_NAME:
            return "called" if not at or _is_made_of(words[:at], GREETINGS) else "mentioned"
    return ""


def is_stop(text: str, now: str = "") -> bool:
    """now: the language that the owner used last. Its words count too."""
    return " ".join(_normal(text)) in STOP_PHRASES or any(
        _bare_words(text) in _answers_in(language)[2] for language in _may_be_in(text, now)
    )


def _may_be_in(text: str, now: str) -> set[str | None]:
    """A word or two may look like another language than the one until here, as "tabii ki" looks like Hindi."""
    return {language_to_say(text, now), now}


# These write no spaces between words, or put more behind a word of refusal.
WITHOUT_SPACES = {"ja", "zh", "th", "ko"}


@cache
def _answers_in(language: str | None) -> tuple[set[str], set[str], set[str]]:
    """How people say yes, no and stop in another language than English and Hindi."""
    tongue = TONGUES.get(language)
    if not tongue or not tongue.yes:
        return set(), set(), set()
    return _phrases(tongue.yes), _phrases(tongue.no), _phrases(tongue.stop)


def _bare_words(text: str) -> str:
    return " ".join(_plain(strip_wake_words(text).lower().replace("’", "'")))


def _yes_or_no_in(language: str | None, text: str) -> Literal["yes", "no", "unclear"]:
    yes, no, _ = _answers_in(language)
    words = _bare_words(text)
    if language in WITHOUT_SPACES:
        is_no = any(word in words for word in no)
    else:
        is_no = any(f" {word} " in f" {words} " for word in no)
    return "no" if is_no else "yes" if words in yes else "unclear"


def is_spoken_stop(words: str) -> bool:
    """A stop phrase, also with one or two words in front, which are mostly what Whisper has made of the name."""
    parts = _split_at_stop(words)
    return parts is not None and NOT_WORDS.isdisjoint(parts[0])


def names_what_to_stop(words: str) -> bool:
    """In Hindi the verb comes last, so what stands in front of the stop phrase may say what to stop, as in "gaana band
    karo". In front of "ruko" it is mostly the misheard name."""
    before, phrase = _split_at_stop(words) or ([], [])
    if not before or any(map(_is_like_the_name, before)):
        return False
    return _is_made_of(_normal(" ".join(phrase)), STOPS_A_THING)


def is_short_refusal(text: str) -> bool:
    """A no or a stop, and hardly anything else."""
    return is_stop(text) or (len(_plain(text)) <= LONGEST_REFUSAL and yes_or_no(text) == "no")


def is_dont_stop(words: str) -> bool:
    parts = _split_at_stop(words)
    return parts is not None and not NOT_WORDS.isdisjoint(parts[0])


def _split_at_stop(text: str) -> tuple[list[str], list[str]] | None:
    """The words in front of the stop phrase, and the phrase. None if the text doesn't end with one, or if there is more
    in front of it."""
    words = [USUAL.get(word, word) for word in _plain(strip_wake_words(text).lower().replace("’", "'"))]
    counts = range(MOST_BEFORE_STOP + 1)
    return next(((words[:count], words[count:]) for count in counts if is_stop(" ".join(words[count:]))), None)


def yes_or_no(text: str, now: str = "") -> Literal["yes", "no", "unclear"]:
    """Any word of refusal makes it a no. Only what says nothing but yes is a yes, and never a question.

    now: the language that the owner used last. Its words count too.
    """
    others = {_yes_or_no_in(language, text) for language in _may_be_in(text, now)}
    if "no" in others:
        return "no"
    words = _normal(text)
    is_yes = "yes" in others
    # "na klar" is a German yes as a whole, whatever "na" is in Hindi.
    if not is_yes and not (NO_WORDS.isdisjoint(words) and NO_AT_FIRST.isdisjoint(words[:1])):
        return "no"
    is_meant = not re.search(r"\?|\.\.\.|…|？|؟", text)
    return "yes" if is_meant and (is_yes or _is_made_of(words, YES_PHRASES)) else "unclear"


# In front of the name they are part of the call.
GREETINGS = _phrases(
    "hey, hi, hello, ok, okay, yo, oh, so, and, now, well, alright, all right, right, yes, yeah, no, please, sorry, "
    "thanks, thank you, listen, wake up, come on, good morning, good afternoon, good evening, good night, "
    "are, arre, aray, array, haan, acha, accha, achha, suno, sun, sunna, oye, oi, yaar, bhai, namaste, shukriya"
)

# Said after a request, they change nothing about it.
AFTERWORDS = _phrases(
    "please, thanks, thank you, thank you so much, ok, okay, now, quickly, fast, sir, jarvis, hey jarvis, right, um, uh, "
    "hmm, mm, ah, oh, ji, haan, bas, jaldi, jaldi se, abhi, theek hai, thik hai, shukriya, dhanyavaad, yaar, bhai, "
    "प्लीज़, प्लीज, जी, हाँ, हां, बस, जल्दी, जल्दी से, अभी, ठीक है, शुक्रिया, धन्यवाद, थैंक यू, यार, भाई, जार्विस, हम्म, ओके"
)
# At the end of what was said they mean that more is to come. The recogniser's own marks say the same.
MORE_TO_COME = _phrases(
    "a, an, the, to, of, for, and, or, but, with, in, on, at, from, by, my, your, his, her, their, our, is, are, was, "
    "about, as, if, because, so, then, than, into, um, uh, er, hmm, saying, named, called, "
    "aur, ya, ki, ke, ka, ko, se, mein, mai, par, pe, toh, matlab, agar, jab, kyunki, lekin, mera, mere, meri, "
    "और, या, कि, की, के, का, को, से, में, पर, तो, मतलब, अगर, जब, क्योंकि, लेकिन, मेरा, मेरे, मेरी"
)
# By themselves they don't say what is wanted.
ONLY_A_BEGINNING = _phrases(
    "open, search, find, send, write, create, make, build, set, tell, show, remind, turn, switch, add, put, give, message, "
    "text, call, close, start, can you, could you, i want, i want you, i need, please, tell me, show me, remind me"
)
# So many words a refusal has at most that counts although the recogniser wasn't certain of it
LONGEST_REFUSAL = 4
UNFINISHED_MARK = re.compile(r"(?:,|;|:|-|–|—|…|\.\.\.)\s*$")


def adds_nothing(words: str) -> bool:
    """Whether this, said right after a request, leaves it as it was."""
    said = _plain(words.lower().replace("’", "'"))
    return not said or _is_made_of(said, AFTERWORDS)


def sounds_finished(words: str) -> bool:
    """Whether this may be all that the owner wants to say. words: without the name in front."""
    if UNFINISHED_MARK.search(words):
        return False
    said = _plain(words.lower().replace("’", "'"))
    if not said or re.search(r"\?\s*$", words):
        return True
    return said[-1] not in MORE_TO_COME and " ".join(said) not in ONLY_A_BEGINNING


def is_hindi(text: str) -> bool:
    """Whether these are Hindi words. A short yes, such as "Han.", isn't in the list that language_of() goes by."""
    return language_of(text) == "hi" or (yes_or_no(text) == "yes" and not _is_made_of(_normal(text), ENGLISH_YES))


def usual_words(text: str) -> list[str]:
    """The words in their usual spelling, without the name in front and without politeness at the end."""
    return _normal(text)


def _normal(text: str) -> list[str]:
    """The words in their usual spelling, without politeness and without repeated ones."""
    words = _plain(strip_wake_words(text).lower().replace("’", "'"))
    words = " ".join(USUAL.get(word, word) for word in words).split()
    words = [word for word in words if word not in ("ji", "जी")] or words[:1]
    while end := next((end for end in POLITE_ENDS if len(words) > len(end) and words[-len(end) :] == end), None):
        del words[-len(end) :]
    if words:
        words[-1] = {"kar": "karo", "कर": "करो"}.get(words[-1], words[-1])
    return [word for word, _ in groupby(words)]


def _is_made_of(words: list[str], phrases: set[str]) -> bool:
    """Whether one phrase after the other makes up all of the words."""
    done = {0}
    for end in range(1, len(words) + 1):
        if any(" ".join(words[start:end]) in phrases for start in done):
            done.add(end)
    return bool(words) and len(words) in done
