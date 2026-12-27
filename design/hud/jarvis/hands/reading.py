"""What UI Automation says about a window, as a list of controls."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from itertools import count
from typing import TYPE_CHECKING

from jarvis.hands.desk import is_drop_down_list, lines_of_window
from jarvis.hands.link import A_PART, CURSOR, EMPTY, UNKNOWN, Control, as_value, bare, lasting
from jarvis.hands.rules import says_it_is_saved, site_of

if TYPE_CHECKING:
    from collections.abc import Iterable

    from jarvis.hands.automation import Node
    from jarvis.hands.desk import Lines

# Everything else is a part, or a button if it can be pressed.
KINDS = {
    "Button": "button",
    "SplitButton": "button",
    "CheckBox": "tick box",
    "RadioButton": "option",
    "Hyperlink": "link",
    "TabItem": "tab",
    "MenuItem": "menu item",
    "ListItem": "entry",
    "TreeItem": "entry",
    "DataItem": "entry",
    "Edit": "field",
    "ComboBox": "box",
    "Slider": "slider",
    "Spinner": "slider",
    "ProgressBar": "slider",
    "Text": "text",
    "ToolTip": "text",
    "Image": "picture",
    "List": "list",
    "Tree": "list",
    "Table": "list",
    "DataGrid": "list",
    "Window": "dialog",
}
ROLES = {"heading": "heading", "switch": "switch", "dialog": "dialog", "alertdialog": "dialog"}
LEFT_OUT = {"TitleBar", "ScrollBar"}
# The inner window of a Store app is no dialog.
INNER_WINDOW = "Windows.UI.Core.CoreWindow"
ONLY_TO_SEE = {"text", "picture", "part"}
MADE_TO_BE_PRESSED = {"button", "switch", "tick box", "option", "link", "tab", "menu item"}
HAS_TICKS = {"switch", "tick box", "menu item"}

PAGE_FRAMEWORKS = {"Chrome", "Gecko"}
ON_THE_WEB = ("http://", "https://")
# What a page has written itself. Any other address, such as that of an extension, is none of Jarvis's business.
OF_THE_PAGE_AROUND = ("about:", "blob:", "data:", "javascript:")
# In pixels. Nothing to read or press fits into a frame that is smaller. Such a one is mostly there to count visitors.
SMALLEST_FRAME = (100, 50)

DIALOG_CLASS = "#32770"
MESSAGE_BOX_CLASS = "MessageBoxView"
FILE_LISTS = {"DUIViewWndClassName", "SHELLDLL_DefView"}
SWITCH_CLASS = "ToggleSwitch"
NO_HEADING = 80050
TICKS = {0: "not ticked", 1: "ticked", 2: "partly ticked"}
TICKED = 1
OPENED = {0: "closed", 1: "open", 2: "open"}
LONGEST_TEXT = 20_000
# Editors for code on a page, by their class: Monaco, CodeMirror and Ace. They tell only the lines near the cursor.
CODE_EDITORS = {"inputarea", "native-edit-context", "cm-content", "ace_text-input"}
# What a mail is called that has no subject yet.
UNTITLED = re.compile(r"\bnew\b|नया|नई", re.IGNORECASE)
# Nobody outside this process learns more about a password than that there is one.
PASSWORD = "(hidden)"


@dataclass
class Heading:
    """The nearest heading so far, by its number. All places in the same part of a window share it."""

    number: int = 0


@dataclass(frozen=True)
class Place:
    """What holds for everything in one part of a window."""

    dialog: int = 0
    heading: Heading = field(default_factory=Heading)
    address: str = ""
    frame: str = ""
    is_page: bool = False
    # The nearest control around it that can be scrolled, and the frame that a page inside the page lies in.
    scroller: Node | None = None
    holder: Node | None = None
    # The number of the control that it is directly in, and the nearest one that is a window of its own.
    within: int = 0
    window: int = 0


class Reader:
    """Makes lists of controls. A control keeps its number for the whole task, and no number is given twice."""

    def __init__(self) -> None:
        self._next_number = count(1)
        self._numbers: dict[tuple[int, ...], int] = {}
        self._earlier: dict[tuple[int, str, str], list[int]] = {}
        self._namesakes: dict[tuple[int, str, str], list[int]] = {}
        self.start_over()

    def start_over(self) -> None:
        """Before a window is read again. Only what the last reading has found can be used."""
        # While a message box is open, the window behind it isn't read, so older readings count too.
        self._earlier |= self._namesakes
        self._namesakes = {}
        self._seen: set[tuple[int, ...]] = set()
        self._given: set[int] = set()
        self.controls: dict[int, Control] = {}
        self.nodes: dict[int, Node] = {}
        # For every control the nearest one that can be scrolled, and the nearest one that is a window, itself included.
        self.scrollers: dict[int, Node] = {}
        # The pages inside the page that have nothing in them yet, each with what has to come into view for that.
        self.empty: dict[int, Node] = {}
        self.windows: dict[int, int] = {}
        self.chooses_file = False

    def list_all(self, nodes: Iterable[Node], place: Place) -> list[Control]:
        """These controls and all that is in them, in the order of the window."""
        found: list[Control] = []
        waiting = [(node, 0, place) for node in reversed(list(nodes))]
        while waiting:
            node, depth, around = waiting.pop()
            if node.id and node.id in self._seen:
                # A dialog is also in the window that it was opened from.
                continue
            self._seen.add(node.id)
            if node.get("ScrollHorizontallyScrollable") or node.get("ScrollVerticallyScrollable"):
                around = replace(around, scroller=node)
            if handle := node.get("NativeWindowHandle"):
                around = replace(around, window=handle)
            number = self._number_of(node, around)
            control, inside = self._look_at(node, number, depth, around)
            if control:
                found.append(control)
                self.controls[number] = control
                self.nodes[number] = node
                self.windows[number] = around.window
                if around.scroller:
                    self.scrollers[number] = around.scroller
            if inside:
                waiting += [(child, depth + 1, replace(inside, within=number)) for child in reversed(node.children())]
        return found

    def state_of(self, number: int, node: Node) -> tuple[str, str, bool]:
        """Name, value, and whether it is on, of a control that has just been read again."""
        kind = self.controls[number].kind
        states = _states_of(node, kind, ())
        return node.get("Name"), _value_of(node, kind), "selected" in states or "ticked" in states

    def is_called(self, name: str, number: int, node: Node) -> bool:
        """Whether a control that has just been read again still has this name.

        The window of a mail is called after its subject, and for a moment after each change it says that it is saved.
        """
        now = node.get("Name")
        if lasting(now) == lasting(name):
            return True
        if self.controls[number].kind != "dialog":
            return False
        is_untitled = says_it_is_saved(name) and UNTITLED.search(now) is not None
        return is_untitled or says_it_is_saved(now) or bare(now) in _held_in(node)

    def lines_of(self, node: Node) -> Lines:
        """How many lines a field has. In one with a single line, Enter often sends a form."""
        if node.get("FrameworkId") in PAGE_FRAMEWORKS:
            return "several" if "multiline=true" in node.get("AriaProperties") else "one"
        if node.type == "Document":
            return "several"
        return lines_of_window(node.get("NativeWindowHandle"))

    def _look_at(self, node: Node, number: int, depth: int, place: Place) -> tuple[Control | None, Place | None]:
        """The control if it is worth a mention, and what holds inside it, or None if that isn't worth looking at."""
        if node.type in LEFT_OUT:
            return None, None
        if node.get("ClassName") in FILE_LISTS:
            self.chooses_file = True
        if is_page(node):
            return self._look_at_page(node, number, depth, place)
        control = self._control(node, number, depth, place)
        if node.type == "Slider":
            # Only its handle, and what moves that by a page.
            return control, None
        if control.kind == "dialog":
            return control, replace(place, dialog=number, heading=Heading())
        if control.kind == "heading":
            place.heading.number = number
        elif control.kind == "part" and control.name and not place.is_page:
            # The programs of Windows have no headings. There the name of a group says what the controls in it are for.
            return control, replace(place, heading=Heading(number))
        return (control if _is_worth_it(control) else None), place

    def _look_at_page(self, node: Node, number: int, depth: int, place: Place) -> tuple[Control | None, Place | None]:
        """A page, or one inside another. That one lies in a frame, which is a page without an address."""
        name, address = node.get("Name"), node.get("ValueValue")
        if not place.is_page:
            return None, replace(place, heading=Heading(), address=address, is_page=True)
        # The page in a frame often has no name, or the same as the frame.
        frame = place.frame if name in place.frame else f"{place.frame} {name}".strip()
        inside = replace(place, heading=Heading(), frame=frame)
        inner = node.children()
        if not address and any(is_page(child) for child in inner):
            return None, replace(inside, holder=node)
        if address and not address.startswith((*ON_THE_WEB, *OF_THE_PAGE_AROUND)):
            return None, None
        if address.startswith(ON_THE_WEB):
            inside = replace(inside, address=address)
        part = Control(number, depth, "part", name, dialog=place.dialog, address=inside.address)
        holder = place.holder or node
        title = name or holder.get("Name")
        # Only a frame has a size as long as nobody has seen what is in it. Many have no name.
        if not inner and (title or not _is_tiny(holder)):
            self.empty[number] = holder
            part = replace(part, name=title or site_of(address), states=(EMPTY,))
        return part, replace(inside, holder=None)

    def _control(self, node: Node, number: int, depth: int, place: Place) -> Control:
        name, kind = node.get("Name"), _kind_of(node)
        can, value = _what_it_can(node, kind, bool(name)), _value_of(node, kind)
        more = (A_PART,) if kind == "field" and _says_a_part(node, value) else ()
        return Control(
            number=number,
            depth=depth,
            kind=kind,
            name=name,
            value=value,
            states=(*_states_of(node, kind, can), *more),
            dialog=place.dialog,
            heading=place.heading.number,
            address=place.address,
            frame=place.frame,
            can=can,
            is_visible=not node.get("IsOffscreen"),
            is_search=node.get("AriaRole") == "searchbox",
            is_password=kind == "field" and node.get("IsPassword"),
            is_one_line=kind == "field" and self.lines_of(node) == "one",
        )

    def _number_of(self, node: Node, place: Place) -> int:
        """The number that it had at earlier readings, or else a new one.

        Some programs of Windows give their entries and small parts no ids, or new ones at every reading. There it is
        the same control if it has the same name in the same place.
        """
        namesakes = (place.within, node.type, node.get("Name"))
        number = self._numbers.get(node.id)
        if number is None or number in self._given:
            earlier = [] if place.is_page else self._earlier.get(namesakes, [])
            number = next((other for other in earlier if other not in self._given), 0) or next(self._next_number)
        if node.id:
            self._numbers[node.id] = number
        self._given.add(number)
        self._namesakes.setdefault(namesakes, []).append(number)
        return number


def has_two_names(window: Node) -> bool:
    """Whether a program tells Windows anything about its window, besides the title."""
    names = 0
    waiting = window.children()
    while waiting and names < 2:
        node = waiting.pop()
        if node.type not in LEFT_OUT:
            names += bool(node.get("Name"))
            waiting += node.children()
    return names == 2


def is_page(node: Node) -> bool:
    return node.type == "Document" and node.get("FrameworkId") in PAGE_FRAMEWORKS


def _is_tiny(frame: Node) -> bool:
    size = frame.size() or SMALLEST_FRAME
    return any(there < least for there, least in zip(size, SMALLEST_FRAME, strict=True))


def message_box_of(browser: Node) -> Node | None:
    """What a page asks in a message box. While that is open, a browser says nothing about the page itself."""
    boxes = [inner for child in browser.children() for inner in child.children() if inner.type == "Window"]
    return next((box for box in boxes if _has_class(box, MESSAGE_BOX_CLASS)), None)


def outermost_pages(window: Node) -> list[Node]:
    found = []
    waiting = [window]
    while waiting:
        node = waiting.pop()
        if is_page(node):
            found.append(node)
        else:
            waiting += reversed(node.children())
    return found


def _has_class(node: Node, name: str) -> bool:
    return node.get("ClassName") == name or any(_has_class(child, name) for child in node.children())


def _kind_of(node: Node) -> str:
    if kind := ROLES.get(node.get("AriaRole")):
        return kind
    if (node.get("HeadingLevel") or NO_HEADING) > NO_HEADING:
        return "heading"
    if node.get("ClassName") == DIALOG_CLASS:
        return "dialog"
    if node.get("ClassName") == INNER_WINDOW:
        return "part"
    if SWITCH_CLASS in node.get("ClassName") and node.get("IsTogglePatternAvailable"):
        return "switch"
    if node.type in ("ComboBox", "Spinner", "Document") and _takes_text(node):
        return "field"
    kind = KINDS.get(node.type, "part")
    return "button" if kind in ONLY_TO_SEE and _can_be_pressed(node) else kind


def _takes_text(node: Node) -> bool:
    return node.get("IsTextPatternAvailable") and not node.get("ValueIsReadOnly")


def _can_be_pressed(node: Node) -> bool:
    ways = ("IsInvokePatternAvailable", "IsTogglePatternAvailable", "IsSelectionItemPatternAvailable")
    return any(node.get(way) for way in ways) or _opened(node) is not None


def _opened(node: Node) -> str | None:
    """None if there is nothing to open in it."""
    if not node.get("IsExpandCollapsePatternAvailable"):
        return None
    return OPENED.get(node.get("ExpandCollapseExpandCollapseState"))


def _what_it_can(node: Node, kind: str, has_name: bool) -> tuple[str, ...]:
    is_field = kind == "field"
    by_default = kind in MADE_TO_BE_PRESSED and node.get("LegacyIAccessibleDefaultAction")
    ways = {
        "press": not is_field and kind != "slider" and (_can_be_pressed(node) or by_default),
        "choose": (kind == "box" and _has_entries(node)) or (kind == "slider" and _can_be_set(node)),
        "fill": is_field and (_takes_text(node) or _can_be_filled(node)),
        # Pages are full of nameless parts that can have the cursor.
        "type": node.get("IsKeyboardFocusable") and (has_name or kind not in ONLY_TO_SEE),
        "scroll": node.get("ScrollHorizontallyScrollable") or node.get("ScrollVerticallyScrollable"),
    }
    return tuple(way for way, is_there in ways.items() if is_there)


def _has_entries(node: Node) -> bool:
    return node.get("IsExpandCollapsePatternAvailable") or is_drop_down_list(node.get("NativeWindowHandle"))


def _can_be_set(node: Node) -> bool:
    is_range = node.get("IsRangeValuePatternAvailable") and not node.get("RangeValueIsReadOnly")
    return is_range or _can_be_filled(node)


def _can_be_filled(node: Node) -> bool:
    return node.get("IsValuePatternAvailable") and not node.get("ValueIsReadOnly")


def _value_of(node: Node, kind: str) -> str:
    """Only what a field, box or slider holds, and a dialog's texts. All else, such as a link's address, stays here."""
    if kind == "dialog":
        return as_value(_texts_in(node))
    if kind not in ("field", "box", "slider"):
        return ""
    value = node.get("ValueValue")
    if node.get("IsPassword"):
        return PASSWORD if value else ""
    if kind == "slider" and not value and node.get("IsRangeValuePatternAvailable"):
        return f"{node.get('RangeValueValue'):g}"
    if kind == "field" and not value and not _is_surely_empty(node):
        text = node.text(LONGEST_TEXT) if node.get("IsTextPatternAvailable") else None
        value = UNKNOWN if text is None else text
    return value or (UNKNOWN if kind == "field" and _is_for_code(node) else "")


def _says_a_part(field: Node, value: str) -> bool:
    # Windows counts an emoji as two.
    is_cut = value != field.get("ValueValue") and len(value.encode("utf-16-le", "surrogatepass")) // 2 >= LONGEST_TEXT
    return is_cut or _is_for_code(field)


def _is_for_code(field: Node) -> bool:
    """An editor for code. It tells the lines around the cursor at most."""
    return not CODE_EDITORS.isdisjoint(field.get("ClassName").split())


def _texts_in(dialog: Node) -> list[str]:
    """What it says besides its title. What its fields hold and that it has been saved come and go by themselves."""
    known = {bare(dialog.get("Name")), *_held_in(dialog)}
    texts = [node.get("Name") for node in _all_in(dialog) if _kind_of(node) in ("text", "heading")]
    return [text for text in texts if bare(text) not in known and not says_it_is_saved(text)]


def _held_in(dialog: Node) -> set[str]:
    """The texts of its fields. Some stand elsewhere in it too, such as the subject of a mail."""
    texts = [bare(node.get("ValueValue")) for node in _all_in(dialog) if _kind_of(node) == "field"]
    return {text for text in texts if text}


def _all_in(dialog: Node) -> list[Node]:
    """Everything but what lies in a field, because that is its text once more."""
    found: list[Node] = []
    waiting = [dialog]
    while waiting:
        node = waiting.pop()
        found.append(node)
        if node.type not in LEFT_OUT and _kind_of(node) != "field":
            waiting += reversed(node.children())
    return found


def _is_surely_empty(node: Node) -> bool:
    """A field without a value. In a page that is enough, but some fields of Windows have one that is always empty."""
    is_all_it_tells = node.get("FrameworkId") in PAGE_FRAMEWORKS or not node.get("IsTextPatternAvailable")
    return node.get("IsValuePatternAvailable") and is_all_it_tells


def _states_of(node: Node, kind: str, can: tuple[str, ...]) -> tuple[str, ...]:
    ticks = node.get("ToggleToggleState") if node.get("IsTogglePatternAvailable") else None
    has_ticks = kind in HAS_TICKS and ticks is not None
    states = {
        "selected": node.get("SelectionItemIsSelected") or (ticks == TICKED and not has_ticks),
        TICKS.get(ticks, ""): has_ticks,
        # Every box can be opened, so that is worth a word only when it is.
        _opened(node) or "": _opened(node) == "open" or (kind != "box" and _opened(node)),
        "greyed out": not node.get("IsEnabled"),
        CURSOR: node.get("HasKeyboardFocus"),
        "can't be pressed": kind in MADE_TO_BE_PRESSED and "press" not in can,
    }
    return tuple(state for state, is_so in states.items() if is_so)


def _is_worth_it(control: Control) -> bool:
    """A list stays without a name too, because the list for Claude counts the entries of each."""
    return bool(control.name or control.can or control.value) or control.kind not in {*ONLY_TO_SEE, "entry", "heading"}
