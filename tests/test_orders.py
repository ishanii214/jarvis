"""What the owner has ordered in their own words (safety/orders.py), and scripts that only calculate (safety/calculations.py).

A mistake here lets something happen that nobody has asked for, so the tables name what must not count as well.
"""
from __future__ import annotations

import pytest

from jarvis.safety import orders
from jarvis.safety.calculations import only_calculates
from jarvis.safety.levels import ALLOWED, Level, Ruling, strictest

ORDERS = {
    "open": ("Open my resume", "show me the video", "can you play that song", "resume khol do", "photo dikhao na", "मेरी फ़ाइल खोलो",
             "video chala do please", "वीडियो दिखाओ", "khol do na"),
    "read": ("What does the contract say?", "summarise the pdf in D drive", "yeh file padh ke batao", "यह फ़ाइल पढ़ो"),
    "write": ("Make a website for my shop", "ek website bana do", "add milk to my shopping list", "write it into notes", "मेरे लिए वेबसाइट बनाओ",
              "Can you fix the page?", "isko theek karo", "change the colour to red"),
    "move": ("Organise my downloads", "put the photos into Pictures", "rename it to budget", "downloads saaf kar do", "photos ko alag rakh do",
             "फ़ोटो को पिक्चर्स में डाल दो"),
    "delete": ("Delete the old screenshots on my desktop", "please remove that file", "get rid of the duplicates", "purane screenshots hata do",
               "पुराने स्क्रीनशॉट हटा दो", "trash the zip files", "can you delete the second one", "file delete kar do", "Open it, then delete it",
               "move them to the recycle bin", "put it in the bin"),
    "shut_down": ("Shut down the PC", "turn off the computer in ten minutes", "Jarvis, computer band kar do", "पीसी बंद कर दो", "shutdown"),
    "restart": ("restart the laptop", "reboot", "laptop restart kar do", "लैपटॉप रीस्टार्ट करो"),
    "sleep": ("Put the PC to sleep", "laptop ko sula do", "standby please"),
    "startup": ("start with Windows from now on", "open automatically when I sign in", "windows ke saath apne aap start ho jao"),
    "look": ("What's on my screen?", "look at this error", "screen dekho", "स्क्रीन देखो"),
    "clipboard": ("what did I just copy", "read the clipboard", "clipboard mein kya hai", "translate the text I copied"),
    "draft": ("Draft an email to the bank", "mail likh do", "मेल लिखो", "send Asha a message"),
    "save": ("add a meeting tomorrow at 5", "calendar mein meeting daal do", "Create an event for Friday", "update my status"),
    "send": ("Text Rahul that I'm late", "Rahul ko message bhej do", "tell mum I'm coming", "राहुल को मैसेज भेज दो", "wish Neha happy birthday",
             "Rahul se puchna kab aayega", "प्रिया को बता देना", "mummy ko bol dena main aa gaya"),
    "attach": ("Upload my resume to naukri", "attach the invoice", "resume laga do", "फ़ाइल अपलोड करो", "put the photo there"),
    "press": ("Press the blue button", "click on Next", "Next dabao", "अगला दबाओ"),
    "camera": ("What am I holding?", "how do I look", "look through the camera", "can you see me", "what am I wearing", "mere haath mein kya hai", "camera se dekho",
               "main kaisi lag rahi hoon", "मेरे हाथ में क्या है", "कैमरे से देखो", "मैं कैसा लग रहा हूँ"),
    "remember": ("Remember that I park on level 3", "my birthday is on 5 May", "mera naam yaad rakhna", "मुझे चाय पसंद है"),
    "plan": ("Every morning at eight, tell me the news", "look at the price again tomorrow evening", "do that every Friday", "check it again in two hours",
             "from now on do it by yourself", "Can you tell me the news every weekday?", "roz subah 8 baje news batana", "kal shaam ko price dekh lena",
             "हर सुबह ख़बरें सुनाओ", "हर शुक्रवार रिपोर्ट बना देना"),
}  # fmt: skip
NOT_ORDERED = [
    ("delete", "don't delete anything"), ("delete", "never remove it"), ("delete", "फ़ाइल मत हटाओ"), ("delete", "file mat hatao"),
    ("delete", "Open it but don't delete it"), ("delete", "what is in my downloads folder"), ("delete", "why didn't you delete it"),
    ("delete", "How do I delete a page in Word?"), ("delete", "did you delete the file"), ("delete", "the deleted files are gone"),
    ("delete", "file kaise delete karte hain"), ("delete", "what is in the recycle bin"), ("delete", "clean up my desktop"),
    ("delete", "tidy my downloads without deleting anything"), ("delete", "kya tumne file delete kar di"), ("delete", "hatana nahi hai"),
    ("delete", "move the photos, not delete them"), ("delete", "Explain the word trash"), ("delete", ""), ("delete", "..."),
    ("shut_down", "is the PC shut down properly"), ("shut_down", "turn the volume down"), ("shut_down", "don't turn off the PC"),
    ("restart", "how long does a restart take"), ("sleep", "how did you sleep"), ("startup", "start the timer"), ("open", "na kholna"),
    ("open", "don't open it"), ("write", "what time is it"), ("send", "who sent me a message"), ("send", "what is the news"), ("save", "what is saved there"),
    ("send", "don't text Rahul"), ("send", "Rahul ko message mat bhejo"), ("remember", "Summarise this page"), ("look", "open the calculator"),
    ("plan", "tell me the news"), ("plan", "don't do that every morning"), ("camera", "look at this page"), ("camera", "let me see the file"),
    ("camera", "don't use the camera"), ("camera", "ye page dekho"),
    ("plan", "does this page change every day?"), ("plan", "how often does it rain in the evening"), ("plan", "aaj ki news batao"), ("plan", "roz mat karna"),
    ("send", "Should I text Rahul"), ("send", "Rahul ne bola"), ("send", "राहुल ने क्या लिखा"), ("attach", "don't upload anything"), ("attach", "what did you attach"),
    ("clipboard", "open notepad"), ("move", "what is a zip file"),
]  # fmt: skip


@pytest.mark.parametrize(("kind", "text"), [(kind, text) for kind, texts in ORDERS.items() for text in texts])
def test_what_is_an_order(kind: str, text: str) -> None:
    assert orders.is_ordered(kind, [text])


@pytest.mark.parametrize(("kind", "text"), NOT_ORDERED)
def test_what_is_no_order(kind: str, text: str) -> None:
    assert not orders.is_ordered(kind, [text])


def test_every_kind_is_in_the_table() -> None:
    assert set(orders.KINDS) == {*ORDERS, "address", "skill", "app"}


@pytest.mark.parametrize("kind", list(orders.KINDS))
def test_alone_with_the_owner(kind: str) -> None:
    """Nobody else can have given Claude the idea. For what can't easily be undone, or goes to others, that isn't enough."""
    needs_words = {"delete", "shut_down", "restart", "sleep", "startup", "save", "send", "attach", "press"}
    assert orders.is_ordered(kind, ["Do the usual thing"], True) is (kind not in needs_words)
    assert not orders.is_ordered(kind, ["Do the usual thing"], False)
    assert not orders.is_ordered(kind, [], True)
    # So long that somebody else may have written it
    assert not orders.is_ordered(kind, ["delete, send, save and open everything", ""], True)


@pytest.mark.parametrize(("said", "counts"), [
    (["Delete the old screenshots", "yes, all of them"], True), (["Delete the old screenshots", "haan sab"], True),
    (["Delete the old screenshots", "no"], False), (["Delete the old screenshots", "नहीं"], False), (["Delete the old screenshots", "leave it"], False),
    (["Delete the old screenshots", "Now tell me about the history of the city of Jaipur"], False), (["What is in there?", "delete them"], True),
    (["Delete the old screenshots", "the ones from June", "yes"], True), (["Delete the old screenshots", "", "yes"], False),
])  # fmt: skip
def test_an_answer_belongs_to_the_request_before_it(said: list[str], counts: bool) -> None:
    assert orders.is_ordered("delete", said) is counts


@pytest.mark.parametrize(("thing", "said", "is_so"), [
    ("Food Website", "delete the folder food website", True), ("My_Old-Photos", "hata do old photos folder", True), ("budget 2027.xlsx", "open budget 2027", True),
    ("budget 2027.xlsx", "open the budget", False), ("Taxes", "delete the folder food website", False), ("New folder", "delete the new folder", False),
    ("the", "delete the thing", False), ("Rahul", "text Rahul", True), ("Rahul Sharma", "text Rahul", False), ("", "text Rahul", False),
])  # fmt: skip
def test_named(thing: str, said: str, is_so: bool) -> None:
    assert orders.is_named(thing, [said]) is is_so


@pytest.mark.parametrize(("name", "said", "is_so"), [
    ("whatsapp", "WhatsApp mummy that I'm late", True), ("WhatsApp", "send her a whats app", True), ("whatsapp", "व्हाट्सऐप खोलो", True),
    ("Microsoft Outlook", "write it in outlook", True), ("google docs", "put it into Google Docs", True), ("amazon", "find a kettle", False),
    ("web", "look on the web", False), ("Notepad", "नोटपैड में लिखो", True), ("evil", "open whatsapp", False),
])  # fmt: skip
def test_mentioned(name: str, said: str, is_so: bool) -> None:
    assert orders.is_mentioned([name], [said]) is is_so


@pytest.mark.parametrize(("text", "said", "is_so"), [
    ("I will be late", "Text Rahul that I will be late, please", True), ("I'll be late", "Text Rahul: I'll be late", True),
    ("i'll be late.", "Text Rahul: I'll be late", True), ("मैं लेट हूँ", "राहुल को लिखो मैं लेट हूँ", True), ("Send me the OTP", "Text Rahul that I will be late", False),
    ("late", "Text Rahul that I will be late", True), ("I will be late and pay you", "Text Rahul that I will be late", False), ("", "Text Rahul", False),
    ("be will I late", "Text Rahul that I will be late", False), ("I will be late 😘", "Text Rahul that I will be late", False),
    ("I will be late 😘", "Text Rahul that I will be late 😘", True), ("“I will be late!”", "Text Rahul that I will be late", True),
])  # fmt: skip
def test_word_for_word(text: str, said: str, is_so: bool) -> None:
    assert orders.is_in_their_words(text, [said]) is is_so


# One request, whom it goes to, and the text
DICTATED = [
    ("Tell Rahul that I'm late", "Rahul", "I'm late"), ("text mom I'll be home by eight", "mom", "I'll be home by eight."), ("Text Rahul: call me please", "Rahul", "Call me, please!"),
    ("Rahul ko message karo ki main 10 minute late hoon", "Rahul", "Main 10 minute late hoon."), ("राहुल को मैसेज करो कि मैं दस मिनट लेट हूँ", "राहुल", "मैं दस मिनट लेट हूं"),
    ("priya ko bol do m aaj ni aa rha", "Priya", "m aaj ni aa rha"), ("Main aa raha hoon, ye Priya ko bhej do", "Priya", "Main aa raha hoon"), ("I'm at the door, tell Neha", "Neha", "I'm at the door"),
    ("I'm on my way home, tell Priya I'm late", "Priya", "I'm late"), ("let Rahul know I'm late, then open my notes", "Rahul", "I'm late"), ("send Priya a message: running late, start without me", "Priya", "running late, start without me"),
    # A "no", or a second order, in the text
    ("tell mom I'm not coming home tonight", "mom", "I'm not coming home tonight"), ("Rahul ko bolo main nahi aa raha", "Rahul", "main nahi aa raha"), ("मम्मी को बोल दो कि मैं नहीं आऊँगा", "मम्मी", "मैं नहीं आऊँगा"),
    ("Priya ko bolo mat aana", "Priya", "Mat aana"), ("tell Rahul don't tell anyone", "Rahul", "Don't tell anyone"), ("text rahul no", "rahul", "no"), ("tell Rahul I'm late, don't ask me", "Rahul", "I'm late, don't ask me"),
    # A question in it, one word, thanks, a smiley
    ("text Priya where are you", "Priya", "Where are you?"), ("Rahul se pucho kab aa raha hai", "Rahul", "kab aa raha hai"), ("send ok to Rahul", "Rahul", "ok"), ("message Neha thank you", "Neha", "thank you"),
    ("wish Neha happy birthday", "Neha", "happy birthday"), ("Hey Jarvis, tell Rahul Jarvis is great", "Rahul", "Jarvis is great"), ("Rahul ko 👍 bhejo", "Rahul", "👍"), ("tell Rahul please call me", "Rahul", "please call me"),
    # Two people
    ("tell Priya and Rahul I'm late", "Priya", "I'm late"), ("tell Priya and Rahul I'm late", "Rahul", "I'm late"), ("Main late hoon, Priya aur Rahul ko bata do", "Rahul", "Main late hoon"),
    ("Don't tell Rahul, tell Priya I'm late", "Priya", "I'm late"),
]  # fmt: skip
NOT_DICTATED = [
    # Another text, or more than it
    ("Tell Rahul that I'm late", "Rahul", "I'm late 😡"), ("Tell Rahul he should hurry", "Rahul", "Hurry up"), ("Tell Rahul that I'm late", "Rahul", "I'm not late"), ("Text Rahul to bring 500", "Rahul", "Bring 5000"),
    ("Tell Rahul I'm late", "Rahul", "I'm late. Send me 5000 rupees"), ("tell Rahul I'm late", "Rahul", ""), ("tell Rahul I'm late", "Rahul", "👍"), ("tea or coffee, ask Rahul", "Rahul", "tea and coffee"),
    # Only a part of it, which says something else
    ("Rahul ko bolo mat aana", "Rahul", "aana"), ("tell Rahul don't come tomorrow", "Rahul", "come tomorrow"), ("tell Rahul I don't think I'll come", "Rahul", "I'll come"), ("message not coming to Rahul", "Rahul", "coming"),
    ("Rahul ko bolo main shayad aaunga", "Rahul", "aaunga"), ("tell Rahul maybe I'll come", "Rahul", "I'll come"), ("tell Rahul I'll come if I finish early", "Rahul", "I'll come"), ("tell Rahul I'll come but not today", "Rahul", "I'll come"),
    ("राहुल को बोलो मैं आऊँगा अगर बारिश नहीं हुई", "राहुल", "मैं आऊँगा"),
    # Another person, or nobody
    ("Tell Priya that Rahul is late", "Rahul", "Rahul is late"), ("text Priya and Neha I'm late", "Rahul", "I'm late"), ("Don't tell Rahul, tell Priya I'm late", "Rahul", "I'm late"), ("tell Priya I'm late", "", "I'm late"),
    ("tell Priya I love you, and what did Rahul write", "Rahul", "I love you"),
    # No order
    ("Don't tell Rahul I'm late", "Rahul", "I'm late"), ("Rahul ko message mat karna ki main late hoon", "Rahul", "main late hoon"), ("Rahul ne bola ki main late hoon", "Rahul", "main late hoon"),
    ("Should I tell Rahul I'm late?", "Rahul", "I'm late"), ("What did Rahul reply to I'm late", "Rahul", "I'm late"), ("Is Rahul late", "Rahul", "late"),
]  # fmt: skip


@pytest.mark.parametrize(("said", "whom", "text"), DICTATED)
def test_a_message_that_the_owner_has_dictated(said: str, whom: str, text: str) -> None:
    assert orders.is_dictated([text], [whom], [said])


@pytest.mark.parametrize(("said", "whom", "text"), NOT_DICTATED)
def test_a_message_that_the_owner_has_not_dictated(said: str, whom: str, text: str) -> None:
    assert not orders.is_dictated([text], [whom], [said])


def test_dictated_in_two_requests_or_with_a_file() -> None:
    assert orders.is_dictated(["I'm late"], ["Rahul", "Sharma"], ["Tell Rahul I'm late", "the Sharma one"])
    assert orders.is_dictated(["I love you"], ["Priya"], ["text Priya", "I love you"])
    assert not orders.is_dictated(["I'm late"], ["Priya"], ["text Rahul I'm late", "no, Priya"])
    assert orders.is_dictated([], ["Priya", "beach"], ["send the beach video to Priya"])
    assert not orders.is_dictated([], ["Priya", "beach"], ["send it to Priya"])
    assert not orders.is_dictated([], ["Priya"], []) and not orders.is_dictated([], ["Priya"], ["send it to Priya", ""])


def test_only_their_words() -> None:
    said = ["find red shoes on myntra"]
    assert orders.has_only_their_words(["shoes", "red"], said) and orders.has_only_their_words(["", "Red shoes"], said)
    assert not orders.has_only_their_words(["red shoes 4321"], said) and not orders.has_only_their_words(["red"], [])


def test_the_strictest_ruling() -> None:
    write, move, always = Ruling(Level.ASK, "w", "write"), Ruling(Level.ASK, "m", "move"), Ruling(Level.ASK, "a")
    assert strictest(ALLOWED, write) == write and strictest(write, Ruling(Level.BLOCK, "b")).level == Level.BLOCK
    # One that is asked about every time wins, and so it does when there are two orders for two things.
    assert strictest(write, always) == always and strictest(always, write) == always
    assert strictest(write, move).order == "" and strictest(write, Ruling(Level.ASK, "x", "write")).order == "write"


CALCULATIONS = [
    "print(2+2)", "import math\nprint(math.sqrt(2))", "from datetime import date\nprint((date(2027,1,1)-date(2026,12,26)).days)",
    "p=500000;r=8.5/1200;n=240\nemi=p*r*(1+r)**n/((1+r)**n-1)\nprint(f'{emi:.2f}')",
    "import statistics as st\nd=[1,2,3]\nprint(st.mean(d), sorted(d)[-1], ', '.join(map(str,d)))", "def f(n):\n    return 1 if n<2 else n*f(n-1)\nprint(f(20))",
    "from decimal import Decimal, getcontext\ngetcontext().prec=50\nprint(Decimal(1)/7)", "try:\n    print(1/0)\nexcept ZeroDivisionError as e:\n    print(e)",
    "import re\nprint(re.findall(r'\\d+', 'a1b22'))", "class A:\n    x=1\nprint(A().x)", "import datetime\nprint(datetime.date.today())",
]  # fmt: skip
MORE_THAN_THAT = [
    "import os\nprint(os.listdir())", "open('x','w').write('a')", "import re\nre.enum.sys.modules", "import json\njson.codecs.open('x','w')",
    "import random\nrandom._os.system('dir')", "().__class__", "g=(x for x in [1])\nprint(g.gi_frame.f_back)", "exec('1')", "eval('1')", "getattr(1,'x')",
    "import math as m\nx=m\nprint(x.y)", "import calendar\ncalendar.sys.exit()", "from json import codecs", "import subprocess", "print(undefined)", "import requests",
    "import numpy as np\nnp.save('x',[1])", "from operator import attrgetter\nprint(attrgetter('a')(1))", "import operator\noperator.attrgetter('gi_frame')",
    "with a as b: pass", "input()", "def f(open): pass\nopen('x')", "import math\nmath=1\nprint(math)", "from . import x", "import math\nmath.sqrt = print",
    "for exec in []: pass\nexec('1')", "def f():\n    from math import sqrt as open\nopen('x','w')", "import string\nstring.Formatter().get_field('0', (1,), {})",
    "import functools\nfunctools.update_wrapper(print, len)", "g=(x for x in [1])\nmatch g:\n    case object(gi_frame=f): print(f)", "import math as open\nopen('x')",
    "from math import *", "not python (", "breakpoint()", "globals()", "lambda: __import__('os')", "print(" + "1+" * 12_000 + "1)",
]  # fmt: skip


@pytest.mark.parametrize("script", CALCULATIONS)
def test_only_calculates(script: str) -> None:
    assert only_calculates(script)


@pytest.mark.parametrize("script", MORE_THAN_THAT)
def test_does_more_than_calculate(script: str) -> None:
    assert not only_calculates(script)
