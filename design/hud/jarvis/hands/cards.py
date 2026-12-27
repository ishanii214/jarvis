"""What Jarvis asks the owner before it does something in another app, and what it tells Claude when that fails."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from jarvis.hands.link import A_PART, CURSOR, UNKNOWN, bare
from jarvis.hands.rules import BROWSERS, RESULTS, SETTERS, is_search_field, says_it_is_saved, site_of
from jarvis.hands.view import HOLDS_VALUE, PRIVATE, readable_title, rows_of
from jarvis.lines import ENDS, USE_APP, Line
from jarvis.safety.approvals import Block, make_card
from jarvis.safety.levels import Level
from jarvis.voice.text import yes_or_no

if TYPE_CHECKING:
    from collections.abc import Iterable

    from jarvis.hands.link import AppWindow, Expected, StepFailed, View
    from jarvis.hands.view import Row
    from jarvis.safety.approvals import Card
    from jarvis.safety.levels import Ruling

# Why a task has ended, by HandProblem.kind.
PROBLEMS = {
    "ended": "Jarvis's part for other apps has stopped. The details are in its log.",
    "not started": (
        "Jarvis's part for other apps didn't start in time, probably because the PC is busy. Nothing was done. The "
        "owner can ask again in a moment."
    ),
    "silent": "{app} isn't answering, so Jarvis stopped.",
    "closed": "The window of {app} closed at that moment, so Jarvis couldn't use it.",
    "dark": "The screen is off, so Jarvis can't see the page in {app}. The owner can switch it on and ask again.",
    "no page": (
        "Windows doesn't show what is on the page in {app}. The owner can click into the page once and ask again."
    ),
    "empty": "{app} doesn't tell Windows what is in its window, so Jarvis can't use it.",
    "in use": "The owner is using {app}, so Jarvis stopped.",
    "locked": "The PC was locked, so Jarvis stopped.",
}
# Why a step wasn't taken, by StepFailed.kind.
FAILURES = {
    "gone": "Line {n} isn't there any more.",
    "greyed out": "Line {n} is greyed out.",
    "unable": "Line {n} can't be used that way.",
    "changed": "Not done: line {n} has changed. Look again.",
    "own": "Jarvis doesn't operate its own window.",
    "no number": "Line {n} is a slider. Give a number as the option.",
    "no option": "Line {n} has no entry with that name. It has these:",
    "one line": "Line {n} takes one line, without line breaks.",
    "a part": (
        "Line {n} holds more text than it tells, and all of it would be replaced. Use add, or finish and say that this "
        "is for the owner."
    ),
    "no cursor": "The cursor didn't get into line {n}, so nothing was typed.",
    "card open": "The owner has a question on the screen, so nothing was done.",
    "covered": "Line {n} is covered by something else, which has to go first:",
    "wants a file": "Line {n} asks for a file. Use attach with its number.",
    "no file": "Line {n} takes no file.",
}
WINDOW_CHANGED = "Not done: the window has changed. Look again."
CHANGED_AFTER_YES = (
    "The owner had agreed to what was there before. If the step is still right, take it again, and the owner will be "
    "asked again."
)
# Why typing has ended early, by Done.hindrance.
HINDRANCES = {
    "owner": "the owner used the keyboard or the mouse",
    "window": "another window came to the front",
    "cursor": "the cursor left the field",
    "refused": "Windows didn't take the keys",
}

WHAT_HAPPENS = (
    "Jarvis reads what is in this window, and that is sent to Anthropic. It presses buttons and fills in fields there. "
    "You can watch, and stop it at any time."
)
ON_A_SITE = "Some sites get a text as soon as it is typed, before anything is sent."
ASKS_AGAIN = (
    "Right before it deletes, installs or agrees to anything, and before it sends or saves something that you haven't "
    "said yourself."
)

ONE_TEXT = Line(
    "In {app}, {what}: {text} Shall I press {name} for you?",
    "{app} में, {what}: {text} {name} दबाऊँ?",
)
NO_TEXT = Line(
    "In {app}, {what}. Shall I press {name} for you?",
    "{app} में, {what}। {name} दबाऊँ?",
)
ON_SCREEN = Line(
    "Everything is filled in and on your screen. Shall I press {name} for you?",
    "सब भर दिया है, स्क्रीन पर देख लीजिए। {name} दबाऊँ?",
)
# For what isn't sent or saved, such as a delete
LOOK = Line(
    "The details are on your screen. Shall I press {name} for you?",
    "पूरी बात स्क्रीन पर है। {name} दबाऊँ?",
)
WRITE = Line(
    "The text for {app} is on your screen. Shall I put it in?",
    "{app} के लिए टेक्स्ट स्क्रीन पर है। डाल दूँ?",
)
# Instead of a name that sounds like an answer, such as "Yes" or "Leave group".
THE_BUTTON = Line("the button", "बटन")
LONGEST_SPOKEN = 200

LINES_BEFORE, LINES_AFTER = 12, 5
# In a dialog. There the name of a button can say who will see something.
DIALOG_BEFORE, DIALOG_AFTER = 60, 20
LONGEST_NAME = 150
NAMELESS = "(no name)"
TELLING_STATES = {"selected", "ticked", "not ticked", A_PART}
# What the slider of a song or a voice message says.
PLAYED = re.compile(r"\d:\d\d")
# On a page the button for a file is called after the one that was chosen, such as "Your photo: beach.jpg".
FILE_CHOSEN = re.compile(r": (?:[^:]+\.\w{1,5}|\d+ (?:files|(?:फ\u093c?|\u095e)ाइलें))$")


@dataclass(frozen=True)
class Words:
    """A step in words: in a report, on the strip, as a question, and on the button for yes.

    name: what is pressed, for the voice.
    """

    short: str
    doing: str
    question: str = ""
    yes: str = ""
    name: str = ""


WORDS = {
    "press": Words("press {it}", "pressing {it}", "Press {it} in {app}?", "Yes, press it"),
    "switch on": Words("switch on {it}", "switching on {it}", "Switch on {it} in {app}?", "Yes, switch it"),
    "switch off": Words("switch off {it}", "switching off {it}", "Switch off {it} in {app}?", "Yes, switch it"),
    "choose": Words(
        'choose "{more}" for {it}', 'choosing "{more}"', 'Choose "{more}" for {it} in {app}?', "Yes, choose it"
    ),
    "key": Words("press {more} in {it}", "pressing {more}", "Press {more} in {it} in {app}?", "Yes, press it"),
    "fill": Words("fill in {it}", "filling in {it}", "Replace the text of {it} in {app}?", "Yes, replace it"),
    "write": Words("fill in {it}", "filling in {it}", "Write this into {it} in {app}?", "Yes, write it"),
    "add": Words("add text to {it}", "filling in {it}", "Add this to {it} in {app}?", "Yes, add it"),
}


def step_in_words(kind: str, app: str, row: Row | None, more: str = "") -> Words:
    """row: the line of the control, or None for the page. more: the option or the key."""
    words = WORDS[kind]
    given = {"it": _called(row) if row else "the page", "app": app, "more": _shortened(more)}
    return Words(
        short=words.short.format(**given),
        doing=words.doing.format(**given),
        question=words.question.format(**given),
        yes=words.yes,
        name=more or (row.name if row else ""),
    )


def why_not(failed: StepFailed) -> str:
    """Why a step wasn't taken, for Claude."""
    if failed.kind in ("changed", "gone") and not failed.number:
        return WINDOW_CHANGED
    return FAILURES[failed.kind].format(n=failed.number)


def app_name(window: AppWindow, address: str) -> str:
    """How texts name the app: a page by its site."""
    site = site_of(address).removeprefix("www.")
    program = window.description or window.program
    if not site:
        return program
    return site if window.program in BROWSERS else f"{program} ({site})"


def app_card(view: View, app: str, task: str, asked: str) -> Card:
    """The first question for each app and each site. asked: the name that the app was asked for by."""
    question = USE_APP.filled(app=spoken_name(asked, view))
    return make_card(
        tool="use_app",
        level=Level.ASK,
        title=f"Let Jarvis use {app}?",
        rows=[
            ("Window", _window_of(view)),
            ("What happens", f"{WHAT_HAPPENS} {ON_A_SITE}" if site_of(view.address) else WHAT_HAPPENS),
            ("It asks again", ASKS_AGAIN),
            ("How long", "Until Jarvis closes."),
        ],
        blocks=[Block("The task, as Jarvis put it", "text", task)],
        yes="Yes, let Jarvis use it",
        spoken=question.en,
        spoken_hindi=question.hi,
    )


@dataclass(frozen=True)
class Going:
    """What goes out with a step: the names it goes to, its texts, and whether there is anything else to it."""

    whom: list[str]
    texts: list[str]
    has_more: bool


def step_card(
    view: View, words: Words, ruling: Ruling, number: int, shows: list[int], asked: str, earlier: list[str]
) -> tuple[Card, Expected, Going]:
    """The question before a step, what has to be the same when the owner has said yes, and what goes out with it.

    Everything on the card is read from the window. Claude only picks the lines in shows. asked: the name that the app
    was asked for by. earlier: what Jarvis has filled in on pages before this one.
    """
    rows = rows_of(view)
    lines = {row.number: row for row in rows}
    dialog = lines[number].control.dialog if number else 0
    texts = [
        row for row in rows if row.control.kind == "field" and row.value and not is_search_field(row.control)
    ]
    asks = _asks(rows, dialog, texts) if dialog else []
    is_delete = ruling.reason == RESULTS["delete"].reason
    goes_out = ruling.reason in {RESULTS["send"].reason, RESULTS["save"].reason}
    chosen = [row for row in rows if row.number not in (number, *shows) and _is_chosen(row, dialog, is_delete)]
    has_own = any(row.control.dialog == dialog for row in (*texts, *chosen))
    # A dialog with answers of its own is a form of its own. One that only asks is about the form behind it.
    beside = {row.number for row in (*texts, *chosen) if has_own and row.control.dialog != dialog}
    about = [view.title if other == 0 else _in_short(lines[other]) for other in shows]
    # A field says nothing about whom its text goes to, and the title often only what the app is called.
    telling = [_shortened(lines[other].name) for other in shows if other and lines[other].control.kind != "field"]
    whom = ", ".join(name for name in telling if name) or (readable_title(view.title) if 0 in shows else "")

    table = _where(view, number)
    is_elsewhere = len(table) > 1
    if names := [row.name for row in asks if row.name and not says_it_is_saved(row.name)]:
        table.append(("The window asks", "\n".join(names)))
    if about:
        table.append(("It is about", "\n".join(about)))
    own = [row for row in texts if row.number not in beside]
    blocks = [Block(_labelled(row.name or "A field without a name", row), "text", row.value) for row in own]
    lists = {
        "What is chosen": [_as_answer(row, lines) for row in chosen if row.number not in beside],
        "Elsewhere in the window": [_as_answer(row, lines) for row in (*texts, *chosen) if row.number in beside],
        "Filled in before, and no longer in the window": earlier,
    }
    blocks += [Block(label, "text", "\n".join(answers)) for label, answers in lists.items() if answers]
    has_more = (
        is_elsewhere
        or bool(earlier)
        or any(row.control.kind != "slider" for row in chosen)
        or any(A_PART in row.control.states for row in texts)
    )
    question = _question(view, asked, words.name, whom, texts, has_more, goes_out)
    card = make_card(
        tool="use_app",
        level=ruling.level,
        title=words.question,
        rows=[*table, ("Why you're asked", ruling.reason)],
        blocks=[*blocks, Block("Around it in the window", "text", _around(rows, number, dialog, texts))],
        yes=words.yes,
        spoken=question.en,
        spoken_hindi=question.hi,
    )
    named = [lines[other].name for other in shows if other and lines[other].control.kind != "field"]
    going = Going([name for name in named if name], [row.value for row in texts], has_more or bool(asks))
    return card, expected_of(view, [number, *shows, *(row.number for row in (*asks, *texts, *chosen))]), going


def text_card(
    view: View, words: Words, ruling: Ruling, number: int, text: str, asked: str
) -> tuple[Card, Expected]:
    """The question before a longer text goes that isn't Jarvis's own, or before one that a site keeps at once."""
    row = next(row for row in rows_of(view) if row.number == number)
    before = [Block(_labelled("The text that is there now", row), "text", row.value)] if row.value else []
    question = WRITE.filled(app=spoken_name(asked, view))
    card = make_card(
        tool="use_app",
        level=ruling.level,
        title=words.question,
        rows=[*_where(view, number), ("Why you're asked", ruling.reason)],
        blocks=[*before, Block("The new text", "text", text)],
        yes=words.yes,
        spoken=question.en,
        spoken_hindi=question.hi,
    )
    return card, expected_of(view, [number])


def answers_in(lines: dict[int, Row], numbers: Iterable[int]) -> dict[int, str]:
    """What these fields, boxes and ticks hold now, for the card on a later page. An empty text for nothing."""
    there = [lines[number] for number in numbers if number in lines]
    return {row.number: _as_answer(row, lines) if row.value or row.control.is_on else "" for row in there}


def expected_of(view: View, numbers: list[int]) -> Expected:
    """The window and these controls exactly as they are now."""
    wanted = set(numbers)
    states = {control.number: control.state for control in view.controls if control.number in wanted}
    return {0: (view.title, view.address, True), **states}


def spoken_name(asked: str, view: View) -> str:
    """What the owner calls it: for a page the word in its title that they said, or else the name of the site."""
    site = site_of(view.address)
    if not site:
        return app_name(view.window, view.address)
    words = [re.escape(word) for word in re.findall(r"\w+", asked)]
    if words and (found := re.search(r"[\W_]+".join(words), view.title, re.IGNORECASE)):
        return found[0]
    labels = site.split(".")
    return max(labels[:-1] or labels, key=len)


def _question(
    view: View, asked: str, name: str, whom: str, texts: list[Row], has_more: bool, goes_out: bool
) -> Line:
    """Whom it goes to and what it says, if that is short enough to listen to. Otherwise the owner has to look.

    The microphone may still catch the end of the question. Nothing there may sound like the owner's answer.
    goes_out: whether the texts are what this is about. Of anything else the name of the button tells what it does.
    """
    is_named = yes_or_no(name) == "unclear"
    pressed = name if is_named else THE_BUTTON
    given = {"app": spoken_name(asked, view), "what": whom, "name": pressed}
    text = " ".join(texts[0].value.split()) if texts else ""
    is_short = len(whom) <= LONGEST_NAME and len(text) <= LONGEST_SPOKEN
    is_told = goes_out or is_named
    is_plain = len(texts) < 2 and PRIVATE not in whom and text not in (PRIVATE, UNKNOWN)
    if not (whom and is_short and is_told and is_plain) or has_more:
        return (ON_SCREEN if goes_out else LOOK).filled(name=pressed)
    if not texts or not goes_out:
        return NO_TEXT.filled(**given)
    return ONE_TEXT.filled(**given, text=Line(text, text) if text.endswith(ENDS) else Line(f"{text}.", f"{text}।"))


def _labelled(label: str, field: Row) -> str:
    return f"{label} ({A_PART})" if A_PART in field.control.states else label


def _where(view: View, number: int) -> list[tuple[str, str]]:
    """The window, and for a control on a page inside the page that comes from another site also that site.

    The owner has agreed to the page around it, not to that one. number: 0 for the line with the cursor.
    """
    rows = [("Window", _window_of(view))]
    lines = (one for one in view.controls if (one.number == number if number else CURSOR in one.states))
    site = next((site_of(one.address) for one in lines), "")
    return rows if site in ("", site_of(view.address)) else [*rows, ("In a part from", site)]


def _window_of(view: View) -> str:
    """Behind the ? an address can hold anything."""
    return f"{view.title} ({view.address.partition('?')[0]})" if site_of(view.address) else view.title


def _asks(rows: list[Row], dialog: int, texts: list[Row]) -> list[Row]:
    """A dialog, and what it says besides its title. What repeats a text or says that it is saved changes by itself."""
    known = {_as_named(row.name) for row in rows if row.number == dialog} | {_as_named(row.value) for row in texts}
    said = [
        row
        for row in _outside_fields(rows)
        if row.control.dialog == dialog and row.control.kind in ("text", "heading") and _as_named(row.name) not in known
    ]
    return [row for row in rows if row.number == dialog] + [row for row in said if not says_it_is_saved(row.name)]


def _is_chosen(row: Row, dialog: int, is_delete: bool) -> bool:
    """Whether it is an answer that goes along with what is pressed, or an entry that this is done to."""
    control = row.control
    if control.kind == "slider":
        return bool(row.value) and not PLAYED.search(row.value)
    if control.kind == "box":
        return bool(row.value) and not is_search_field(control)
    if control.kind == "button" and FILE_CHOSEN.search(row.name):
        return True
    # Elsewhere the open chat is selected too, and so is the button for bold letters.
    is_inside = control.dialog == dialog != 0 and control.kind in ("entry", "button")
    return control.is_on and (control.kind in SETTERS or is_inside or (is_delete and control.kind == "entry"))


def _as_answer(row: Row, lines: dict[int, Row]) -> str:
    """With its question: the name of the group that it is in, or else the heading above it."""
    around = [lines[number] for number in (*row.within, row.control.heading) if number in lines]
    kinds = ("part", "list", "heading")
    question = next((other.name for other in around if other.name and other.control.kind in kinds), "")
    if (row.control.kind in HOLDS_VALUE and row.name) or not question or question in row.name:
        return _said(row)
    return f"{question}{' ' if question.endswith(('?', ':')) else ': '}{_said(row)}"


def _around(rows: list[Row], number: int, dialog: int, texts: list[Row]) -> str:
    """texts: the fields whose text stands above this on the card."""
    above = {row.number for row in texts}
    seen = [row for row in _outside_fields(rows) if row.is_visible or row.number == number]
    before, after = LINES_BEFORE, LINES_AFTER
    if dialog:
        seen = [row for row in seen if dialog in (row.number, row.control.dialog)]
        before, after = DIALOG_BEFORE, DIALOG_AFTER
    place = next((place for place, row in enumerate(seen) if row.number == number), 0)
    near = seen[max(place - before, 0) : place + after + 1]
    return "\n".join(f"{row.name or NAMELESS} (above)" if row.number in above else _said(row) for row in near)


def _outside_fields(rows: list[Row]) -> list[Row]:
    """The texts in a field are what it holds once more."""
    fields = {row.number for row in rows if row.control.kind == "field"}
    return [row for row in rows if row.control.kind not in ("text", "heading") or fields.isdisjoint(row.within)]


def _as_named(text: str) -> str:
    """To compare a text with the name of a line, which has no double quotes."""
    return bare(text).replace('"', "'")


def _said(row: Row) -> str:
    """A line as the owner reads it, without its number and its kind."""
    held = f": {row.value}" if row.control.kind in HOLDS_VALUE else ""
    states = ", ".join(state for state in row.control.states if state in TELLING_STATES)
    return (row.name or NAMELESS) + held + (f" ({states})" if states else "")


def _in_short(row: Row) -> str:
    """A long text stands further down on the card, in full."""
    if row.control.kind != "field" or not row.value:
        return _said(row)
    return f"{row.name or NAMELESS}: {_shortened(row.value)}"


def _called(row: Row) -> str:
    if row.name:
        return f'"{_shortened(row.name)}"'
    article = "an" if row.control.kind[0] in "aeiou" else "a"
    return f"{article} {row.control.kind} without a name"


def _shortened(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= LONGEST_NAME else f"{text[:LONGEST_NAME]}…"
