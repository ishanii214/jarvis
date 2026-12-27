"""Whether the owner has asked for something in their own words. Then Jarvis does it and doesn't ask them once more.

Only what they have said or typed themselves counts. What a page, a file, a message or Claude says never does.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import pairwise

from jarvis.language import words_of
from jarvis.voice.text import NOT_WORDS, usual_words, yes_or_no

# A longer one is a request of its own, also after a question.
LONGEST_ANSWER = 8


@dataclass(frozen=True)
class Kind:
    """words: with one of these the owner asks for it. alone: it is enough that nothing by others is in the
    conversation, because then nobody else can have given Claude the idea. Where it isn't enough, a question such as
    "How do I delete a page?" is no order either."""

    words: str
    alone: bool = True


KINDS = {
    "open": Kind(
        "open, show, launch, start, run, play, view, see, look, watch, preview, bring up, pull up, "
        "kholo, khol, khol do, kholna, kholke, dikhao, dikha, dikha do, dikhana, chalao, chala, chala do, chalana, chalu, dekho, "
        "dekhna, dekhni, dekh, sunao, suna do, bajao, baja do, "
        "खोलो, खोल, खोल दो, खोलना, दिखाओ, दिखा, दिखा दो, दिखाना, चलाओ, चला, चला दो, चलाना, चालू, देखो, देखना, देखनी, देख, सुनाओ, "
        "सुना दो, बजाओ, बजा दो, ओपन"
    ),
    "read": Kind(
        "read, open, look, check, see, show, tell, find, search, summarise, summarize, summary, explain, compare, what, "
        "padho, padh, padh ke, padhna, dekho, dekh, dekh ke, batao, bata, bata do, dikhao, samjhao, dhundo, dhoondo, kya, "
        "पढ़ो, पढ़, पढ़कर, पढ़ना, देखो, देख, देखकर, बताओ, बता, बता दो, दिखाओ, समझाओ, ढूंढो, ढूँढो, क्या"
    ),
    "write": Kind(
        "write, make, create, build, generate, design, draft, change, edit, modify, replace, update, save, add, insert, append, "
        "put, fix, correct, improve, rewrite, translate, convert, note, note down, turn, redo, prepare, "
        "likho, likh, likh do, likhna, likh ke, banao, bana, bana do, banana, bana ke, badlo, badal, badal do, badalna, jodo, jod, "
        "jod do, dalo, daalo, daal do, dal do, theek karo, thik karo, sudharo, sudhar do, sahi karo, save karo, tayyar, taiyar, "
        "लिखो, लिख, लिख दो, लिखना, लिखकर, बनाओ, बना, बना दो, बनाना, बनाकर, बदलो, बदल, बदल दो, बदलना, जोड़ो, जोड़, जोड़ दो, डालो, "
        "डाल दो, ठीक करो, सुधारो, सुधार दो, सही करो, सेव, तैयार"
    ),
    "move": Kind(
        "move, rename, name, call it, sort, organise, organize, organised, organized, tidy, arrange, put, group, shift, transfer, "
        "clean up, separate, "
        "le jao, dalo, daalo, daal do, dal do, rakho, rakh, rakh do, jamao, jama do, sort karo, naam, shift karo, alag, "
        "saaf karo, saaf kar do, "
        "ले जाओ, डालो, डाल दो, रखो, रख, रख दो, जमाओ, जमा दो, नाम, अलग, मूव, रीनेम, शिफ्ट, साफ करो, साफ कर दो"
    ),
    "delete": Kind(
        "delete, remove, erase, trash it, trash them, trash this, trash that, trash the, trash these, trash those, trash all, "
        "to the bin, in the bin, to the recycle bin, in the recycle bin, get rid, throw away, throw out, throw it, throw them, "
        "clear out, clear the, clean out, wipe, "
        "hatao, hata, hata do, hatana, mitao, mita, mita do, mitana, udao, uda do, nikalo, nikal do, fek do, phek do, feko, "
        "हटाओ, हटा, हटा दो, हटाना, मिटाओ, मिटा, मिटा दो, मिटाना, उड़ाओ, उड़ा दो, निकालो, निकाल दो, फेंक दो, फेंको, डिलीट, रिमूव",
        alone=False,
    ),
    "shut_down": Kind(
        "shut down, shutdown, shut it down, shut the, switch off, switch it off, turn off, turn it off, power off, power down, "
        "off karo, off kar do, band karo, band kar do, band ho jao, "
        "शट डाउन, शटडाउन, बंद करो, बंद कर दो, ऑफ करो, ऑफ कर दो",
        alone=False,
    ),
    "restart": Kind(
        "restart, reboot, start again, start it again, phir se chalu, dobara chalu, fir se chalu, "
        "रीस्टार्ट, रिस्टार्ट, रीबूट, फिर से चालू, दोबारा चालू",
        alone=False,
    ),
    "sleep": Kind(
        "sleep, stand by, standby, hibernate, sula do, sulao, स्लीप, सुला दो, सुलाओ, स्टैंडबाय", alone=False
    ),
    "startup": Kind(
        "start with windows, starts with windows, open with windows, startup, start up with, autostart, auto start, "
        "start by yourself, start by itself, open by yourself, start automatically, open automatically, automatically start, "
        "automatically open, whenever i sign in, when i sign in, when i turn on, when windows starts, when the pc starts, "
        "when the computer starts, when the laptop starts, "
        "apne aap start, apne aap chalu, apne aap khul, windows ke saath, "
        "अपने आप स्टार्ट, अपने आप चालू, अपने आप खुल, विंडोज के साथ, विंडोज़ के साथ, स्टार्टअप",
        alone=False,
    ),
    "look": Kind(
        "screen, look, see, display, monitor, this error, what is this, what's this, "
        "dekho, dekh, dekh ke, dekhna, yeh kya, ye kya, स्क्रीन, देखो, देख, देखकर, देखना, यह क्या, ये क्या"
    ),
    "clipboard": Kind("clipboard, copied, copy, paste, kopi, क्लिपबोर्ड, कॉपी, पेस्ट"),
    "draft": Kind(
        "mail, email, e mail, gmail, message, whatsapp, whats app, draft, write, reply, compose, answer, text, send, "
        "likho, likh, likh do, bhejo, bhej, bhej do, bhejna, msg, jawab, "
        "मेल, ईमेल, जीमेल, मैसेज, संदेश, व्हाट्सएप, व्हाट्सऐप, लिखो, लिख, लिख दो, भेजो, भेज, भेज दो, भेजना, जवाब"
    ),
    "save": Kind(
        "save, edit, change, update, add, create, make, write, put, set, schedule, fill, enter, note, rename, mark, tick, "
        "likho, likh do, banao, bana do, badlo, badal do, jodo, jod do, dalo, daal do, dal do, bharo, bhar do, lagao, laga do, "
        "लिखो, लिख दो, बनाओ, बना दो, बदलो, बदल दो, जोड़ो, जोड़ दो, डालो, डाल दो, भरो, भर दो, लगाओ, लगा दो, सेव",
        alone=False,
    ),
    "press": Kind(
        "press, click, tap, hit, push, select, dabao, daba do, dabana, click karo, click kar do, "
        "दबाओ, दबा दो, दबाना, क्लिक, टैप",
        alone=False,
    ),
    # What the owner tells about themselves is worth keeping, too.
    "remember": Kind(
        "remember, memorise, memorize, note, note down, keep in mind, don't forget, save, call me, call yourself, i, i am, i'm, "
        "my, me, we, our, always, from now on, "
        "yaad, mera, meri, mere, main, mai, mujhe, hum, hamara, hamari, hamesha, ab se, "
        "याद, मेरा, मेरी, मेरे, मैं, मुझे, हम, हमारा, हमारी, हमेशा, अब से"
    ),
    # Nobody says these in a few words that could be listed.
    "address": Kind(""),
    "skill": Kind(""),
    "app": Kind(""),
    # For a message whose words and whose recipient the owner has said, too
    "send": Kind(
        "send, text, message, msg, tell, reply, write, let, ask, inform, forward, share, post, mail, email, whatsapp, ping, "
        "bhejo, bhej, bhej do, bhejna, bolo, bol do, batao, bata do, likho, likh do, kaho, keh do, puch, pucho, puch lo, "
        "भेजो, भेज, भेज दो, भेजना, मैसेज, बोलो, बोल दो, बताओ, बता दो, लिखो, लिख दो, कहो, कह दो, पूछो, पूछ लो, मेल, ईमेल",
        alone=False,
    ),
}
# How the names of apps and sites sound when they are written in Hindi
IN_HINDI = {
    "व्हाट्सएप": "whatsapp", "व्हाट्सऐप": "whatsapp", "व्हाट्सअप": "whatsapp", "वॉट्सऐप": "whatsapp", "वाट्सएप": "whatsapp",
    "यूट्यूब": "youtube", "गूगल": "google", "जीमेल": "gmail", "क्रोम": "chrome", "इंस्टाग्राम": "instagram", "फेसबुक": "facebook",
    "नोटपैड": "notepad", "कैलकुलेटर": "calculator", "सेटिंग्स": "settings", "सेटिंग": "settings", "कैलेंडर": "calendar",
    "अमेज़न": "amazon", "अमेज़ॉन": "amazon", "फ्लिपकार्ट": "flipkart", "ट्विटर": "twitter", "टेलीग्राम": "telegram", "वर्ड": "word",
    "एक्सेल": "excel", "आउटलुक": "outlook", "लिंक्डइन": "linkedin", "स्पॉटिफाई": "spotify", "मैप्स": "maps",
}  # fmt: skip

# What comes between two of these may be asked for, or forbidden, by itself.
BETWEEN_CLAUSES = re.compile(
    r"[.!?;:,\n।…]|\b(?:and|but|then|aur|phir|fir|lekin|magar)\b|(?:^|(?<=\s))(?:और|फिर|लेकिन|मगर)(?=\s|$)", re.IGNORECASE
)
VERBS = "do does did ca could wo would should must is are was were have has".split()
NEGATIONS = (
    NOT_WORDS
    | {"no", "without", "avoid", "cannot", "instead", "stop", "bina", "बिना", "बिन"}
    | {f"{verb}{end}" for verb in VERBS for end in ("n't", "nt")}
)
# At its beginning, or anywhere in it
QUESTION_STARTS = {
    "what", "which", "when", "where", "who", "whose", "is", "are", "was", "were", "did", "does", "has", "have", "had", "kya", "kab",
    "kahan", "kaun", "kaunsa", "kitne", "kitna", "क्या", "कब", "कहाँ", "कौन", "कौनसा", "कितने", "कितना",
}  # fmt: skip
QUESTION_WORDS = {"how", "why", "kaise", "kyun", "kyon", "kyu", "कैसे", "क्यों", "क्यूँ"}
# At the end they only ask for agreement, as in "khol do na".
TAGS = {"na", "ना", "न"}
# Any sign but those that stand between words, such as a smiley. It says something.
SPEAKING_SIGNS = re.compile(r"[^\w\s.,!?'\"’‘“”…:;()\-–—।/&%₹$€£+*#@\u0900-\u097f\u200c\u200d]")
# They are in many names and requests and say nothing about which one is meant.
SAYS_LITTLE = {
    "the", "a", "an", "of", "for", "in", "on", "to", "and", "my", "is", "it", "this", "that", "with", "new", "file", "folder",
    "app", "web", "www", "com", "net", "org", "page", "site", "website", "online", "home", "microsoft", "windows",
    "ka", "ki", "ke", "ko", "mein", "se", "ye", "yeh", "wo", "woh",
}  # fmt: skip


def is_ordered(kind: str, said: Sequence[str], is_alone: bool = False) -> bool:
    """said: the owner's request, and in front of it those whose questions it answers. An empty one stands for a request
    that is so long that it may be by somebody else. is_alone: nothing by others is in the conversation."""
    requests = _that_count(said)
    if is_alone and requests and KINDS[kind].alone:
        return True
    clauses = [clause for request in requests for clause in _clauses_of(request)]
    if not KINDS[kind].alone:
        clauses = [clause for clause in clauses if not _is_question(clause)]
    return any(f" {phrase} " in f" {' '.join(clause)} " for clause in clauses for phrase in _phrases_of(kind))


def is_named(thing: str, said: Sequence[str]) -> bool:
    """Whether every word that tells something in the name of this thing is in one request of the owner's."""
    wanted = _telling_words(thing)
    return bool(wanted) and any(wanted <= _telling_words(request) for request in _that_count(said))


def is_mentioned(names: Iterable[str], said: Sequence[str]) -> bool:
    """Whether the owner has called an app or a site by one of these names, which can be written in one word or in two."""
    theirs: set[str] = set()
    for request in _that_count(said):
        words = [IN_HINDI.get(word, word) for word in _words(request)]
        theirs |= {*words, *map("".join, pairwise(words))}
    return any("".join(telling) in theirs for name in names if (telling := _in_order(name)))


def is_in_their_words(text: str, said: Sequence[str]) -> bool:
    """Whether the owner has said this text word for word, or typed it. A smiley that they didn't is one word too many."""
    words = " ".join(_words(text))
    return bool(words) and any(
        f" {words} " in f" {' '.join(_words(request))} " and not SPEAKING_SIGNS.search(text.translate(_without(request)))
        for request in _that_count(said)
    )


def has_only_their_words(texts: Iterable[str], said: Sequence[str]) -> bool:
    """Whether there is nothing in these texts that the owner hasn't said, in whatever order."""
    theirs = {word for request in _that_count(said) for word in _words(request)}
    return bool(theirs) and all(word in theirs or word in SAYS_LITTLE for text in texts for word in _words(text))


def _without(request: str) -> dict[int, None]:
    return dict.fromkeys(map(ord, request))


def _that_count(said: Sequence[str]) -> list[str]:
    """The last request, and the ones before it as long as the later one is a short answer and no "no"."""
    counting: list[str] = []
    for request in reversed(said):
        if not request or (counting and yes_or_no(counting[-1]) == "no"):
            break
        counting.append(request)
        if len(_words(request)) > LONGEST_ANSWER:
            break
    return counting


def _clauses_of(request: str) -> list[list[str]]:
    """The words of each part that doesn't say what is not to be done."""
    clauses = [words for clause in BETWEEN_CLAUSES.split(request) if (words := _words(clause))]
    return [words for words in clauses if NEGATIONS.isdisjoint(words) and TAGS.isdisjoint(words[:-1])]


def _is_question(clause: list[str]) -> bool:
    return clause[0] in QUESTION_STARTS or not QUESTION_WORDS.isdisjoint(clause)


def _words(text: str) -> list[str]:
    return usual_words(text) if words_of(text) else []


def _telling_words(text: str) -> set[str]:
    return set(_in_order(text))


def _in_order(text: str) -> list[str]:
    """The words that tell something, without the ending of a file, which nobody says."""
    return [word for word in _words(re.sub(r"\.\w{1,5}$", "", text.strip())) if word not in SAYS_LITTLE]


@cache
def _phrases_of(kind: str) -> frozenset[str]:
    return frozenset(" ".join(_words(phrase)) for phrase in KINDS[kind].words.split(",")) - {""}
