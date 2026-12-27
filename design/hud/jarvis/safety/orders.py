"""Whether the owner has asked for something in their own words. Then Jarvis does it and doesn't ask them once more.

Only what they have said or typed themselves counts. What a page, a file, a message or Claude says never does.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import pairwise

from jarvis.language import DEVANAGARI, words_of
from jarvis.voice.text import NOT_WORDS, usual_words, yes_or_no

# A longer one is a request of its own, also after a question.
LONGEST_ANSWER = 8


@dataclass(frozen=True)
class Kind:
    """words: with one of these the owner asks for it. alone: it is enough that nothing by others is in the
    conversation, because then nobody else can have given Claude the idea. Where it isn't enough, a question such as
    "How do I delete a page?" is no order either. by_asking: False says the same of one where it is enough."""

    words: str
    alone: bool = True
    by_asking: bool = True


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
    # Looking and seeing aren't enough: in "look at this page" nobody means the camera.
    "camera": Kind(
        "camera, webcam, web cam, selfie, photo of me, picture of me, look at me, see me, holding, hold up, my hand, "
        "my face, my hair, wearing, how do i look, do i look, in front of you, in front of the pc, in front of the laptop, "
        "kaimra, haath mein, haath me, hath me, mujhe dekho, mujhe dekh, pehna, pehni, pehne, kaisa lag raha, "
        "kaisi lag rahi, kaisa dikh raha, kaisi dikh rahi, "
        "कैमरा, कैमरे, वेबकैम, सेल्फ़ी, सेल्फी, हाथ में, मुझे देखो, मुझे देख, पहना, पहनी, पहने, कैसा लग रहा, कैसी लग रही, "
        "कैसा दिख रहा, कैसी दिख रही"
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
    # Handing a file over to a site
    "attach": Kind(
        "attach, upload, submit, send, add, put, give, share, hand, post, apply, "
        "lagao, laga do, dalo, daalo, dal do, daal do, bhejo, bhej, bhej do, bhejna, jama karo, jama kar do, chadha do, "
        "अटैच, अपलोड, सबमिट, लगाओ, लगा दो, डालो, डाल दो, भेजो, भेज, भेज दो, भेजना, जमा, चढ़ा दो",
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
    "plan": Kind(
        # Without today, day and week: they are in every other question, too.
        "plan, schedule, automatically, by yourself, by itself, later, every, each, daily, weekly, monthly, yearly, "
        "weekdays, weekends, mornings, evenings, tomorrow, tonight, o'clock, pm, noon, midnight, in the morning, "
        "this afternoon, this evening, in the evening, at night, minute, minutes, hour, hours, "
        "monday, tuesday, wednesday, thursday, friday, saturday, sunday, mondays, tuesdays, wednesdays, thursdays, fridays, "
        "saturdays, sundays, "
        "roz, rozana, har, kal, subah, dopahar, shaam, sham, raat, baje, minat, ghante, ghanta, baad, apne aap, khud, "
        "somvar, mangalvar, budhvar, guruvar, shukravar, shanivar, ravivar, "
        "रोज़, रोज, रोज़ाना, रोजाना, हर, कल, सुबह, दोपहर, शाम, रात, बजे, मिनट, घंटे, घंटा, बाद, अपने आप, ख़ुद, खुद, प्लान, शेड्यूल, "
        "सोमवार, मंगलवार, बुधवार, गुरुवार, शुक्रवार, शनिवार, रविवार",
        by_asking=False,
    ),
    # Nobody says these in a few words that could be listed.
    "address": Kind(""),
    "skill": Kind(""),
    "app": Kind(""),
    # For a message whose words and whose recipient the owner has said, too
    "send": Kind(
        "send, text, message, msg, tell, reply, write, let, ask, inform, forward, share, post, mail, email, whatsapp, ping, "
        "say, wish, respond, answer, convey, remind, notify, invite, dm, "
        "bhejo, bhej, bhej do, bhejna, bolo, bol, bolna, batao, bata, batana, bta, btao, likho, likh, likhna, kaho, keh, kehna, "
        "puch, pucho, puchna, poocho, jawab, sandesh, "
        "भेजो, भेज, भेजना, मैसेज, संदेश, टेक्स्ट, बोलो, बोल, बोलना, बताओ, बता, बताना, लिखो, लिख, लिखना, कहो, कह, कहना, पूछो, पूछ, "
        "पूछना, जवाब, रिप्लाई, फॉरवर्ड, शेयर, व्हाट्सएप, व्हाट्सऐप, मेल, ईमेल",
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
    "what", "which", "when", "where", "who", "whose", "is", "are", "was", "were", "did", "does", "has", "have", "had", "should", "shall",
    "kya", "kab", "kahan", "kaun", "kaunsa", "kitne", "kitna", "क्या", "कब", "कहां", "कौन", "कौनसा", "कितने", "कितना",
}  # fmt: skip
QUESTION_WORDS = {"how", "why", "kaise", "kyun", "kyon", "kyu", "कैसे", "क्यों", "क्यूं"}
# At the end they only ask for agreement, as in "khol do na".
TAGS = {"na", "ना", "न"}
# Any sign but those that stand between words, such as a smiley. It says something.
SPEAKING_SIGNS = re.compile(r"[^\w\s.,!?'\"’‘“”…:;()\-–—।/&%₹$€£+*#@\u0900-\u097f\u200c\u200d]")
# Stands in a request where a text was taken out of it.
GAP = "ǂ"
LETTER = rf"(?:\w|{DEVANAGARI.pattern})"
# Right in front of a text, or behind it, they show that more belongs to it: "I'll come" isn't all of "tell her maybe I'll
# come", nor of "tell her I'll come if I can".
UNSURE = {"maybe", "perhaps", "probably", "possibly", "hopefully", "might", "shayad", "शायद"}
GOES_ON = UNSURE | {
    "if", "unless", "but", "only", "except", "until", "till", "when", "because", "or", "agar", "lekin", "magar", "jab", "kyunki",
    "warna", "varna", "ya", "अगर", "लेकिन", "मगर", "जब", "क्योंकि", "वरना", "या",
}  # fmt: skip
# They are in many names and requests and say nothing about which one is meant.
SAYS_LITTLE = {
    "the", "a", "an", "of", "for", "in", "on", "to", "and", "my", "is", "it", "this", "that", "with", "new", "file", "folder",
    "app", "web", "www", "com", "net", "org", "page", "site", "website", "online", "home", "microsoft", "windows",
    "ka", "ki", "ke", "ko", "mein", "se", "ye", "yeh", "wo", "woh",
}  # fmt: skip

# Handing on a file that was fetched from a chat: "send it back to her". In English the person comes behind the verb, in
# Hindi in front of it.
HANDS_ON = {"send", "resend", "forward", "share"}
HANDS_ON_HINDI = {"bhejo", "bhej", "bhejna", "bhejdo", "भेजो", "भेज", "भेजना", "भेजें"}
# "Priya ne video bhej diya hai" only tells what she has done.
IS_DONE = {"diya", "di", "diye", "raha", "rahi", "rahe", "chuka", "chuki", "दिया", "दी", "दिए", "रहा", "रही", "रहे", "चुका", "चुकी"}
WHOSE = {"ne", "ka", "ki", "ke", "ने", "का", "की", "के"}
BACK = {"back", "wapas", "vapas", "wapis", "वापस", "वापिस"}
TO_THEM = {
    ("to", "her"), ("to", "him"), ("to", "them"), ("send", "her"), ("send", "him"), ("usko", "bhej"), ("unko", "bhej"),
    ("use", "bhej"), ("unhe", "bhej"), ("उसको", "भेज"), ("उसे", "भेज"), ("उनको", "भेज"), ("उन्हें", "भेज"),
}  # fmt: skip
POINTS_AT_FILE = {
    "it", "this", "that", "edited", "file", "ye", "yeh", "ise", "isko", "isse", "use", "usko", "edit", "यह", "ये", "इसे", "इसको", "उसे", "फाइल", "फ़ाइल",
}  # fmt: skip
FILE_KINDS = {
    "video": {"video", "clip", "reel", "वीडियो", "विडियो", "क्लिप"},
    "photo": {"photo", "picture", "pic", "image", "foto", "tasveer", "फोटो", "फ़ोटो", "तस्वीर"},
    "document": {"document", "pdf", "doc", "डॉक्यूमेंट", "पीडीएफ"},
    "voice message": {"voice", "audio", "recording", "वॉइस", "ऑडियो"},
}
# With one of these, something is to be written, and the file isn't what is sent.
IS_WRITTEN = {"message", "msg", "text", "reply", "sms", "मैसेज", "संदेश", "रिप्लाई"}
FILLS = {"to", "on", "whatsapp", "please", "ko", "do", "dena", "karo", "pe", "par", "को", "दो", "देना", "करो", "पर"}


def is_ordered(kind: str, said: Sequence[str], is_alone: bool = False) -> bool:
    """said: the owner's request, and in front of it those whose questions it answers. An empty one stands for a request
    that is so long that it may be by somebody else. is_alone: nothing by others is in the conversation."""
    requests = that_count(said)
    if is_alone and requests and KINDS[kind].alone:
        return True
    return _has_order(kind, requests)


def is_dictated(texts: Sequence[str], names: Sequence[str], said: Sequence[str]) -> bool:
    """Whether the owner has ordered just these texts to be sent, word for word. names: whom they go to, and the files
    that go along.

    What a text says is no part of the order: "Tell mum I'm not coming" is one, "Don't tell mum I'm coming" is none, and
    "Tell mum that Asha is late" names nobody but mum.
    """
    requests = that_count([_with_gaps(request, texts) for request in said])
    theirs = [
        {word for clause in _clauses_of(request, with_questions=False) for word in _all_words(clause)}
        for request in requests
    ]
    return (
        all(is_in_their_words(text, said) for text in texts)
        and all((wanted := _telling_words(name)) and any(wanted <= words for words in theirs) for name in names)
        and all(map(_is_whole, requests))
        and _has_order("send", requests)
    )


def is_handed_on(kind: str, texts: Sequence[str], names: Sequence[str], is_sender: bool, said: Sequence[str]) -> bool:
    """Whether the owner has ordered that a file which was fetched from a chat goes to this person. Nobody says the name
    of such a file, which is made of a name and a time, but "send it back to her".

    kind: what the file is. texts: what is written under it. names: how they have called the one who gets it.
    is_sender: whether that is the one it came from, so that "back" means them.
    """
    requests = that_count([_with_gaps(request, texts) for request in said])
    return (
        all(is_in_their_words(text, said) for text in texts)
        and all(map(_is_whole, requests))
        and any(
            _hands_on(_words(clause), kind, names, is_sender)
            for request in requests
            for clause in _clauses_of(request, with_questions=False)
        )
    )


def _hands_on(words: list[str], kind: str, names: Sequence[str], is_sender: bool) -> bool:
    """Whether this clause says that the file is sent, and to them."""
    if not IS_WRITTEN.isdisjoint(words):
        return False
    others = set().union(*(called for one, called in FILE_KINDS.items() if one != kind))
    points = POINTS_AT_FILE | BACK | FILE_KINDS[kind]
    if not others.isdisjoint(words) and FILE_KINDS[kind].isdisjoint(words):
        return False
    for at, word in enumerate(words):
        if word in HANDS_ON:
            beside = words[at + 1 :]
        elif word in HANDS_ON_HINDI and (at + 1 == len(words) or words[at + 1] not in IS_DONE):
            beside = words[:at]
        else:
            continue
        called = [name for name in map(_telling_words, names) if name and _stand_as_receiver(name, beside)]
        is_back = is_sender and (not BACK.isdisjoint(words) or not TO_THEM.isdisjoint(pairwise(words)))
        if not called and not (is_back and not _is_somebody_else(words, beside)):
            continue
        left = set(words) - {word} - FILLS - set().union(*called)
        if not points.isdisjoint(words) or not left:
            return True
    return False


def _stand_as_receiver(name: set[str], words: list[str]) -> bool:
    """In "Priya ne jo video bheja" and "Priya ka video" she is the one it came from."""
    places = [at for at, word in enumerate(words) if word in name]
    receives = {words[at] for at in places if at + 1 == len(words) or words[at + 1] not in WHOSE}
    return name <= receives


def _is_somebody_else(words: list[str], beside: list[str]) -> bool:
    """Whether "back" is said, but a person is named: "send it back to Rahul"."""
    if any(one == "ko" or one == "को" for one in beside):
        return beside[[one in ("ko", "को") for one in beside].index(True) - 1] not in {"us", "un", "उस", "उन"}
    behind = [beside[at + 1] for at, one in enumerate(beside[:-1]) if one == "to"]
    return any(one not in {"her", "him", "them"} for one in behind)


def is_named(thing: str, said: Sequence[str]) -> bool:
    """Whether every word that tells something in the name of this thing is in one request of the owner's."""
    wanted = _telling_words(thing)
    return bool(wanted) and any(wanted <= _telling_words(request) for request in that_count(said))


def is_mentioned(names: Iterable[str], said: Sequence[str]) -> bool:
    """Whether the owner has called an app or a site by one of these names, which can be written in one word or in two."""
    theirs: set[str] = set()
    for request in that_count(said):
        words = [IN_HINDI.get(word, word) for word in _words(request)]
        theirs |= {*words, *map("".join, pairwise(words))}
    return any("".join(telling) in theirs for name in names if (telling := _in_order(name)))


def is_in_their_words(text: str, said: Sequence[str]) -> bool:
    """Whether the owner has said this text word for word, or typed it. A smiley that they didn't is one word too many."""
    return any(_holds(request, text) for request in that_count(said))


def has_only_their_words(texts: Iterable[str], said: Sequence[str]) -> bool:
    """Whether there is nothing in these texts that the owner hasn't said, in whatever order."""
    theirs = {word for request in that_count(said) for word in _words(request)}
    return bool(theirs) and all(word in theirs or word in SAYS_LITTLE for text in texts for word in _words(text))


def _without(request: str) -> dict[int, None]:
    return dict.fromkeys(map(ord, request))


def that_count(said: Sequence[str]) -> list[str]:
    """The last request, and the ones before it as long as the later one is a short answer and no "no". The last one
    comes first."""
    counting: list[str] = []
    for request in reversed(said):
        if not request or (counting and yes_or_no(counting[-1]) == "no"):
            break
        counting.append(request)
        if len(_words(request)) > LONGEST_ANSWER:
            break
    return counting


def _has_order(kind: str, requests: Sequence[str]) -> bool:
    with_questions = KINDS[kind].alone and KINDS[kind].by_asking
    clauses = [clause for request in requests for clause in _clauses_of(request, with_questions)]
    return any(f" {phrase} " in f" {' '.join(_words(clause))} " for clause in clauses for phrase in _phrases_of(kind))


def _holds(request: str, text: str) -> bool:
    if SPEAKING_SIGNS.search(text.translate(_without(request))):
        return False
    if words := _all_words(text):
        return f" {' '.join(words)} " in f" {' '.join(_all_words(request))} "
    # Such as a smiley alone
    return bool(text.strip()) and text.strip() in request


def _with_gaps(request: str, texts: Sequence[str]) -> str:
    """The request without these texts, as far as they stand in it letter by letter."""
    request = _evened(request)
    for text in texts:
        words = [re.escape(bare) for word in words_of(_evened(text)) if (bare := word.strip("'"))]
        if words:
            there = rf"(?<!{LETTER}){rf'(?:(?!{LETTER}).)+'.join(words)}(?!{LETTER})"
            request = re.sub(there, f" {GAP} ", request, count=1, flags=re.IGNORECASE | re.DOTALL)
    return request


def _is_whole(request: str) -> bool:
    """Whether nothing that stands beside a gap belongs to the text that was there."""
    words = ["", *_words(request), ""]
    beside = zip(words, words[1:], words[2:], strict=False)
    return not any(word == GAP and (before in UNSURE or behind in GOES_ON) for before, word, behind in beside)


def _clauses_of(request: str, with_questions: bool) -> list[str]:
    """The parts that don't say what is not to be done."""
    clauses = [(clause, words) for clause in BETWEEN_CLAUSES.split(request) if (words := _words(clause))]
    return [
        clause
        for clause, words in clauses
        if NEGATIONS.isdisjoint(words)
        and TAGS.isdisjoint(words[:-1])
        and (with_questions or not _is_question(words))
    ]


def _is_question(clause: list[str]) -> bool:
    return clause[0] in QUESTION_STARTS or not QUESTION_WORDS.isdisjoint(clause)


def _words(text: str) -> list[str]:
    return usual_words(text) if words_of(text) else []


def _all_words(text: str) -> list[str]:
    """Also a "please" or "thanks" at the end, and without quotation marks around them."""
    return [word.strip("'") for word in _words(f"{GAP} {text} {GAP}")[1:-1]]


def _evened(text: str) -> str:
    """With signs that can be written in several ways, or left out, all the same."""
    text = re.sub("[\u093c\u200c\u200d]", "", unicodedata.normalize("NFC", text))
    return text.replace("ँ", "ं").replace("’", "'")


def _telling_words(text: str) -> set[str]:
    return set(_in_order(text))


def _in_order(text: str) -> list[str]:
    """The words that tell something, without the ending of a file, which nobody says."""
    return [word for word in _words(re.sub(r"\.\w{1,5}$", "", text.strip())) if word not in SAYS_LITTLE]


@cache
def _phrases_of(kind: str) -> frozenset[str]:
    return frozenset(" ".join(_words(phrase)) for phrase in KINDS[kind].words.split(",")) - {""}
