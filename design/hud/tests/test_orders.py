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
    "send": ("Text Rahul that I'm late", "Rahul ko message bhej do", "tell mum I'm coming", "राहुल को मैसेज भेज दो"),
    "press": ("Press the blue button", "click on Next", "Next dabao", "अगला दबाओ"),
    "remember": ("Remember that I park on level 3", "my birthday is on 5 May", "mera naam yaad rakhna", "मुझे चाय पसंद है"),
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
    needs_words = {"delete", "shut_down", "restart", "sleep", "startup", "save", "send", "press"}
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
