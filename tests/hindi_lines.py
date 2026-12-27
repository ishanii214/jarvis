"""What docs/FEATURE-2-HINDI.md says word for word: the Hindi lines of section 8 and the number words of section 7, for the tests of group K."""
from __future__ import annotations

import re
import unicodedata

from helpers import HINDI, exact

NUMBERS = exact("HINDI_NUMBERS", HINDI).split()
SECTION_8 = HINDI.split("\n## 8. ", 1)[1].split("\n## 9. ", 1)[0]


def _rows(header: str) -> list[list[str]]:
    lines = SECTION_8.split(header, 1)[1].splitlines()[2:]
    rows = []
    for line in lines:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.split("|")[1:-1]])
    return rows


def _quoted(cell: str) -> list[str]:
    return re.findall(r"`([^`]+)`", cell)


# What stands in the first column, and the Hindi lines behind it, in their order
LINES: list[tuple[str, list[str]]] = [(where, _quoted(hindi)) for where, hindi in _rows("| Where, English in SPEC | Hindi |")]
PROBLEMS: dict[str, str] = {code.strip("`"): _quoted(hindi)[0]
                            for row in _rows("| Code | Hindi | Code | Hindi |") for code, hindi in (row[:2], row[2:]) if code}


def hindi(where: str, number: int = 0, **values: object) -> str:
    """The line with this number of the one row whose first cell begins with, or has in it, these words. Its gaps, such as {folder name}, are filled by `folder_name`."""
    [found] = [lines for first, lines in LINES if where in first]
    line = found[number]
    for name, value in values.items():
        gap = "{" + name.replace("_", " ") + "}"
        assert gap in line, f"{line} has no {gap}"
        line = line.replace(gap, str(value))
    assert "{" not in line, line
    return line


NOT_HEARD = hindi("I didn't catch that.\"")
PC_STAYS_ON = hindi("so the PC stays on")
YES_OR_NO = hindi("was that a yes or a no")
ONLY_ENGLISH = hindi("I only understand spoken English")
NEEDS_CLICK = hindi("That one needs a click")
LOOK_AND_CLICK = hindi("check something on screen")
ONE_MOMENT, DONE = hindi("One moment", 0), hindi("One moment", 1)
COUNTDOWN = {action: hindi("in thirty seconds", number) for number, action in enumerate(("shut_down", "restart", "sleep"))}
ENGLISH = {NOT_HEARD: "Sorry, I didn't catch that.", PC_STAYS_ON: "I didn't catch that, so the PC stays on.", YES_OR_NO: "Sorry, was that a yes or a no?",
           ONLY_ENGLISH: "I only understand spoken English right now.", NEEDS_CLICK: "That one needs a click.",
           LOOK_AND_CLICK: "I need you to check something on screen and click.", ONE_MOMENT: "One moment.", DONE: "Done.",
           COUNTDOWN["shut_down"]: "Shutting down in thirty seconds.", COUNTDOWN["restart"]: "Restarting in thirty seconds.",
           COUNTDOWN["sleep"]: "Going to sleep in thirty seconds."}


def nfc(text: str) -> str:
    """The form in which speakable() gives a text on. The document may write a letter with a dot in another one."""
    return unicodedata.normalize("NFC", text)


def in_words(number: int) -> str:
    """0 to 99, as the list of section 7 has it."""
    return NUMBERS[number]


# What else can be heard while a card is open. Its microphone may catch the end of each.
BESIDE_A_CARD = [LOOK_AND_CLICK, NEEDS_CLICK, YES_OR_NO, ONLY_ENGLISH]


def questions() -> list[str]:
    """Every question on a card, with its gaps filled in several ways, and the line for yes or no."""
    names = ("Documents", "नहीं", "Haan", "ठीक है", "ok", "फ़ोटो 2026", "stop")
    found = [YES_OR_NO]
    first = next(n for n, (where, _) in enumerate(LINES) if where.startswith("`open_website`"))
    for _, lines in LINES[first:]:
        for line in lines:
            for n in (2, 40, 100):
                for name in names if "name" in line else names[:1]:
                    found.append(re.sub(r"\{(\w)\}", str(n), re.sub(r"\{(?:folder name|name with spaces)\}", name, line)))
    return list(dict.fromkeys(found))
