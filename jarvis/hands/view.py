"""A window as text for Claude, one line for each control."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, replace
from itertools import groupby
from typing import TYPE_CHECKING

from jarvis.hands.link import CURSOR, EMPTY
from jarvis.hands.rules import is_only_code, is_private_field, is_private_text, judge_address, site_of
from jarvis.safety.approvals import HIDDEN
from jarvis.safety.levels import ALLOWED

if TYPE_CHECKING:
    from jarvis.hands.link import Control, View

MOST_LINES = 250
MOST_ENTRIES = 30
MOST_LEVELS = 6
MOST_CHANGES = 100
LONGEST_NAME = 150
LONGEST_VALUE = 500

HOLDS_VALUE = {"field", "box", "slider"}
STAYS_WITHOUT_NAME = {"button", "dialog"}
PRIVATE = "(private)"
NOTHING = "Nothing has changed."
MORE = "[{n} more: use look with find, or scroll]"
NOT_USED = "[a part from {site} that Jarvis doesn't use]"
MAY_BE_THERE = "It may be in one of these:"
# Many mails and pages show a code by itself, above or below the words that say what it is.
BARE_CODE = re.compile(r"\d{4,8}|\d{2,4}[ -]\d{2,4}")
LINE_BREAK = re.compile("\r\n|[\r\v\f\x85\u2028\u2029]")
# Many pages ask for a code in so many fields or more, one for each digit.
FEWEST_BOXES = 4


@dataclass(frozen=True)
class Row:
    """The line of a control. name and value: tidy, and without what is private, as in the line.

    within: the controls it lies in, the nearest first. home: the list it is in.
    """

    control: Control
    name: str
    value: str
    within: tuple[int, ...]
    home: int
    whole: str
    cut: str

    @property
    def number(self) -> int:
        return self.control.number

    @property
    def is_visible(self) -> bool:
        return self.control.is_visible

    def says_the_same(self, other: Row) -> bool:
        """Where the cursor is doesn't count. That changes with every press."""
        mine, others = ([state for state in row.control.states if state != CURSOR] for row in (self, other))
        return (self.control.kind, self.name, self.value, mine) == (other.control.kind, other.name, other.value, others)


def write_down(view: View, find: str = "", number: int = 0) -> str:
    """What is in view, as a list. With find or number, lines are whole, and those out of view are there too."""
    rows = rows_of(view)
    if number:
        rows = [row for row in rows if number in (row.number, *row.within)]
        if not rows:
            return f"Line {number} isn't there any more."
    if find:
        wanted = _tidy(find)
        # The number in front of a line is no part of what it says.
        found = [row.whole for row in rows if wanted.lower() in _tidy(row.whole.partition(" ")[2]).lower()]
        if found:
            return _limited(found)
        said = f'No line has "{wanted}" in it.'
        empty = [row.whole for row in rows if EMPTY in row.control.states]
        return _limited([f"{said} {MAY_BE_THERE}", *empty]) if empty else said
    if number:
        levels: dict[int, int] = {}
        return _limited([_indent(row, levels) + row.whole for row in rows])
    return "\n".join([_header(view), *_lines_in_view(rows)])


def changes(before: View, after: View) -> str:
    """What has changed in view. When that is a lot, the whole list is easier to read."""
    old, new = ({row.number: row for row in rows_of(view) if row.is_visible} for view in (before, after))
    found = [] if _header(before) == _header(after) else [f"~ {_header(after)}"]
    for number, row in new.items():
        if number not in old:
            found.append(f"+ {row.cut}")
        elif not row.says_the_same(old[number]):
            found.append(f"~ {row.cut}")
    found += [f"- {row.cut}" for number, row in old.items() if number not in new]
    if not found:
        return NOTHING
    if len(found) > MOST_CHANGES or len(found) > len(new) / 2:
        return f"The window now:\n{write_down(after)}"
    return "\n".join(found)


def usable(view: View) -> dict[int, Control]:
    """The controls that a step may name: those with a line. For Claude, what is on a blocked site isn't there."""
    lines = {row.number for row in rows_of(view) if row.control.kind != "blocked"}
    return {control.number: control for control in view.controls if control.number in lines}


def is_private_there(view: View, number: int, text: str) -> bool:
    """Whether the list would hide this text in this field: for what it is, or for what the window says about it."""
    filled = [replace(control, value=text) if control.number == number else control for control in view.controls]
    row = next(row for row in rows_of(replace(view, controls=tuple(filled))) if row.number == number)
    return row.value == PRIVATE or row.control.is_password or is_private_field(_telling_name(row.control))


def readable_title(title: str) -> str:
    """The title of a window as Claude may read it."""
    title = _tidy(title)
    return PRIVATE if is_private_text(title) else _shortened(title, LONGEST_NAME)


def rows_of(view: View) -> list[Row]:
    """Everything that is worth a line, in view or not. Dialogs come first."""
    outer = _outer_controls(view)
    kept = _worth_a_line(view, outer)
    near, in_boxes = _neighbours(kept), _codes_in_boxes(kept)
    rows = [
        _row(control, outer[control.number], near[control.number], control.number in in_boxes) for control in kept
    ]
    return sorted(rows, key=lambda row: row.control.kind != "dialog" and not row.control.dialog)


def _header(view: View) -> str:
    title, site = readable_title(view.title), site_of(view.address)
    return f'Page "{title}" at {site}' if site else f'Window "{title}"'


def _lines_in_view(rows: list[Row]) -> list[str]:
    """The cut lines, with a note wherever some are missing. It says how many."""
    visible = [row for row in rows if row.is_visible]
    further = _further_entries(visible)
    missing = Counter(further.values())
    lines: list[str] = []
    levels: dict[int, int] = {}
    written, left = 0, len(rows)
    for row in visible:
        if written == MOST_LINES:
            break
        if row.number not in further:
            lines.append(_indent(row, levels) + row.cut)
            written += 1
            left -= 1
        elif count := missing.pop(further[row.number], 0):
            lines.append(_indent(row, levels) + MORE.format(n=count))
            left -= count
    return [*lines, MORE.format(n=left)] if left else lines


def _further_entries(rows: list[Row]) -> dict[int, int]:
    """The lines that are too many for their list, with the number of the list. What lies in an entry goes with it."""
    entries: Counter[int] = Counter()
    further: dict[int, int] = {}
    for row in rows:
        around = next((further[number] for number in row.within if number in further), None)
        if around is not None:
            further[row.number] = around
        elif row.control.kind == "entry":
            entries[row.home] += 1
            if entries[row.home] > MOST_ENTRIES:
                further[row.number] = row.home
    return further


def _limited(lines: list[str]) -> str:
    left = len(lines) - MOST_LINES
    return "\n".join(lines if left <= 0 else [*lines[:MOST_LINES], MORE.format(n=left)])


def _indent(row: Row, levels: dict[int, int]) -> str:
    """One level more than the nearest line that it lies in."""
    level = next((levels[number] + 1 for number in row.within if number in levels), 0)
    levels[row.number] = level
    return "  " * min(level, MOST_LEVELS)


def _outer_controls(view: View) -> dict[int, tuple[Control, ...]]:
    """For every control those that it lies in, the nearest first."""
    outer: dict[int, tuple[Control, ...]] = {}
    around: tuple[Control, ...] = ()
    for control in view.controls:
        while around and around[0].depth >= control.depth:
            around = around[1:]
        outer[control.number] = around
        around = (control, *around)
    return outer


def _blocked_parts(view: View, outer: dict[int, tuple[Control, ...]]) -> dict[int, str]:
    """The controls on a page from a blocked site and all that lies in them, with the name of the site."""
    addresses = {control.address for control in view.controls}
    sites = {address: site_of(address) for address in addresses if judge_address(address, in_browser=False) != ALLOWED}
    blocked: dict[int, str] = {}
    for control in view.controls:
        around = next((blocked[other.number] for other in outer[control.number] if other.number in blocked), "")
        if site := around or sites.get(control.address, ""):
            blocked[control.number] = site
    return blocked


def _worth_a_line(view: View, outer: dict[int, tuple[Control, ...]]) -> list[Control]:
    """The controls that get a line, with tidy names. For a blocked part the first one stands for all of it."""
    blocked = _blocked_parts(view, outer)
    kept: dict[int, Control] = {}
    above: Control | None = None
    mentioned: set[str] = set()
    for control in view.controls:
        if site := blocked.get(control.number):
            if site not in mentioned:
                mentioned.add(site)
                kept[control.number] = above = replace(control, kind="blocked", name=site, states=())
            continue
        tidy = replace(control, name=_tidy(control.name))
        around = next((kept[other.number] for other in outer[control.number] if other.number in kept), None)
        if _says_something(tidy) and not any(other and _repeats(tidy, other) for other in (above, around)):
            kept[control.number] = above = tidy
    return list(kept.values())


def _neighbours(kept: list[Control]) -> dict[int, list[Control]]:
    """For every line itself and those right above and below it, among all lines and among those in view."""
    near: dict[int, list[Control]] = {control.number: [] for control in kept}
    for lines in (kept, [control for control in kept if control.is_visible]):
        for place, control in enumerate(lines):
            near[control.number] += lines[max(place - 1, 0) : place + 2]
    return near


def _codes_in_boxes(kept: list[Control]) -> set[int]:
    """Fields one after the other that hold one digit each. Their names differ only in a number, if at all.

    In a form that asks for adults, children, rooms and nights they don't.
    """
    fields = [control for control in kept if control.kind == "field"]
    found: set[int] = set()
    for (holds_digit, _), alike in groupby(fields, _as_box):
        boxes = {control.number for control in alike}
        if holds_digit and len(boxes) >= FEWEST_BOXES:
            found |= boxes
    return found


def _as_box(control: Control) -> tuple[bool, str]:
    return re.fullmatch(r"\d", control.value.strip()) is not None, re.sub(r"\d+", "", control.name)


def _says_something(control: Control) -> bool:
    holds_value = control.kind in HOLDS_VALUE and control.value
    is_needed = control.kind in STAYS_WITHOUT_NAME or EMPTY in control.states
    return bool(control.name or control.can or holds_value or is_needed)


def _repeats(control: Control, other: Control) -> bool:
    """A text whose words are already there in the line above it or around it, if that one can be seen."""
    is_there = other.is_visible or not control.is_visible
    return control.kind == "text" and is_there and f" {control.name} " in f" {other.name} "


def _row(control: Control, outer: tuple[Control, ...], near: list[Control], is_part_of_code: bool) -> Row:
    within = tuple(other.number for other in outer)
    name = _name(control, near)
    value = PRIVATE if is_part_of_code else _value(control, name, near)
    if control.kind == "blocked":
        whole = cut = NOT_USED.format(site=control.name)
    else:
        whole = _line(control, name, value)
        cut = _line(control, _shortened(name, LONGEST_NAME), _shortened(value, LONGEST_VALUE))
    return Row(
        control=control,
        name=name,
        value=value,
        within=within,
        home=next((other.number for other in outer if other.kind == "list"), within[0] if within else 0),
        whole=whole,
        cut=cut,
    )


def _line(control: Control, name: str, value: str) -> str:
    text = f'{control.number} {control.kind} "{name}"'
    if control.kind in HOLDS_VALUE:
        held = value.replace("\n", r"\n")
        text += f' = "{held}"'
    return f"{text} [{', '.join(control.states)}]" if control.states else text


def _name(control: Control, near: list[Control]) -> str:
    return PRIVATE if is_private_text(control.name) or _is_code(control.name, near) else control.name


def _value(control: Control, name: str, near: list[Control]) -> str:
    """What it holds, still with real line breaks. Its name or a line next to it can say that digits are a code."""
    if control.kind not in HOLDS_VALUE or not control.value:
        return ""
    value = HIDDEN.sub("", LINE_BREAK.sub("\n", control.value))
    telling = _telling_name(control)
    if control.is_password or is_private_field(telling) or is_private_text(f"{telling} {value}"):
        return PRIVATE
    # The name of another field only says what is in that one.
    others = [other for other in near if other.kind not in HOLDS_VALUE]
    return PRIVATE if name == PRIVATE or _is_code(value.strip(), others) else value


def _telling_name(control: Control) -> str:
    """The name of a field, as far as it can say that its text is private. Code of several lines is a program."""
    # Outside a page nobody knows for certain that a field has several lines.
    has_lines = bool(control.address) and not control.is_one_line
    return "" if has_lines and is_only_code(control.name) else control.name


def _is_code(text: str, near: list[Control]) -> bool:
    """Whether it is digits only, and one of the lines near it says that they are a code."""
    return BARE_CODE.fullmatch(text) is not None and any(is_private_text(f"{other.name} {text}") for other in near)


def _tidy(text: str) -> str:
    """One line, without hidden characters and without the sign that ends a name in the list."""
    # Some line breaks are among the hidden characters, and words mustn't run together where one was.
    seen = HIDDEN.sub("", " ".join(text.split()))
    return " ".join(seen.split()).replace('"', "'")


def _shortened(text: str, most: int) -> str:
    return text if len(text) <= most else f"{text[:most]}…"
