"""The same thing can be done in several ways, and none may be milder than the others (hands/rules.py)."""
from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from hands_bench import HandsBench, call, control, finish
from jarvis.hands.link import CURSOR, AppWindow, Control, View
from jarvis.hands.rules import RESULTS, judge_enter, judge_step, rests_on, says_it_is_saved
from jarvis.hands.view import is_private_there, rows_of
from jarvis.safety.levels import Level


@pytest.fixture
def hands(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> HandsBench:
    return HandsBench(tmp_path, monkeypatch)


def page(*controls: Control) -> View:
    window = AppWindow(1, "A page", "msedge", "Microsoft Edge", "msedge.exe", False)
    return View(window, "A page", "https://example.com/", controls)


def c(number: int, kind: str, name: str, value: str = "", *states: str, depth: int = 0, dialog: int = 0, heading: int = 0) -> Control:
    return Control(number, depth, kind, name, value, states, dialog, heading, can=("press",))


def result(control: Control, view: View, option: str = "") -> str:
    return judge_step(control, view, "open", option)[0]


def test_an_entry_of_an_open_box_is_a_choice() -> None:
    box, group, entry = c(2, "box", "Who can see my last seen", "Nobody"), c(3, "group", "", depth=1), c(4, "entry", "Everyone", depth=2)
    after = c(5, "entry", "Asha")
    view = page(c(1, "heading", "Profile"), box, group, entry, after)
    assert result(box, view, "Everyone") == result(entry, view) == "account" and rests_on(entry, view) == {2}
    assert judge_enter(entry, view)[1] == RESULTS["account"]
    assert result(after, view) == "open" and rests_on(after, view) == set()


def test_the_entries_of_a_box_that_was_opened_later() -> None:
    """They get the highest numbers, although they stand in the middle of the window."""
    entry, last = c(9, "entry", "Everyone", depth=2), c(4, "entry", "Asha", depth=1)
    view = page(c(1, "box", "Who can see my last seen", depth=1), c(8, "list", "", depth=1), entry, c(3, "box", "Colour"), last)
    assert rests_on(entry, view) == set(), "the box is closed, and the list is beside it"
    view = page(c(1, "box", "Who can see my last seen"), c(8, "list", "", depth=1), entry, c(3, "box", "Colour"), last)
    assert (result(entry, view), rests_on(entry, view)) == ("account", {1}) and rests_on(last, view) == {3}


def test_all_open_boxes_count() -> None:
    """Which of them the list belongs to can't be seen."""
    view = page(c(1, "box", "Colour", "", "open"), c(2, "box", "Who can see my last seen", "", "open"), c(3, "entry", "Everyone", depth=1))
    assert (result(view.controls[2], view), rests_on(view.controls[2], view)) == ("account", {1, 2})


@pytest.mark.parametrize(("name", "states", "does"), [
    ("Who can see my last seen", ("open",), "account"), ("Who can see my last seen", (), "open"), ("Search", ("open",), "open"),
])
def test_the_list_of_an_open_box_can_be_somewhere_else(name: str, states: tuple[str, ...], does: str) -> None:
    view = page(c(1, "box", name, "", *states), c(2, "list", ""), c(3, "entry", "How to delete my account and everything", depth=1))
    assert result(view.controls[2], view) == does


@pytest.mark.parametrize(("title", "heading", "kind", "name", "does"), [
    ("Share with", "", "entry", "Asha", "send"), ("", "Share with", "entry", "Asha", "send"), ("Dialog", "Send to", "entry", "Asha", "send"),
    ("Contacts", "", "entry", "Asha", "open"),
    ("Privacy settings", "", "tick box", "Public profile", "account"), ("", "Security", "switch", "Real-time scanning", "account"),
    ("Print", "Pages", "tick box", "Both sides", "open"),
])
def test_what_a_dialog_is_called(title: str, heading: str, kind: str, name: str, does: str) -> None:
    """Many dialogs of pages have no title of their own, only a heading."""
    parts = [c(1, "dialog", title), *([c(2, "heading", heading, dialog=1)] if heading else [])]
    asked = c(3, kind, name, dialog=1, heading=2 if heading else 0)
    assert result(asked, page(*parts, asked)) == does


@pytest.mark.parametrize(("kind", "name", "does"), [
    ("button", "Ravi", "send"), ("link", "Copy link", "send"), ("tick box", "Ravi", "send"), ("menu item", "WhatsApp", "send"), ("tab", "Ravi", "open"),
    ("button", "Cancel", "open"), ("button", "Close", "open"), ("button", "बंद करें", "open"), ("button", "Delete", "delete"), ("button", "Pay now", "pay"),
    # An audience of Instagram, and the group of a school. An entry can always be a person or a group.
    ("button", "Close Friends", "send"), ("tick box", "Back Benchers", "send"), ("entry", "Search", "send"),
])
def test_what_is_pressed_in_a_dialog_for_sharing_shares(kind: str, name: str, does: str) -> None:
    pressed = c(3, kind, name, dialog=1)
    view = page(c(1, "dialog", "Share with"), pressed)
    assert result(pressed, view) == does and rests_on(pressed, view) >= ({1} if kind != "tab" else set())


@pytest.mark.parametrize(("kind", "name", "heading", "says", "does"), [
    ("button", "Save", "", "open", "save"), ("button", "Save changes", "", "open", "save"), ("link", "Save event", "", "open", "save"),
    ("menu item", "सेव करें", "", "open", "save"), ("button", "सहेजें", "", "open", "save"),
    ("button", "बदलाव सहेजें", "", "open", "save"), ("button", "प्रोफ़ाइल सेव करें", "", "open", "save"), ("button", "Apply & save", "", "open", "save"),
    ("button", "Save", "Privacy", "open", "account"), ("button", "Don't save", "", "open", "delete"), ("button", "Save and send", "", "open", "send"),
    ("button", "Add", "", "save", "save"), ("button", "Share", "", "save", "send"), ("tick box", "Buy milk", "", "save", "save"),
    ("tab", "Saved", "", "open", "open"), ("link", "Save up to half on shoes today", "", "open", "open"), ("button", "Done", "", "open", "open"),
    ("button", "Save as…", "", "open", "open"), ("button", "Save as template", "", "open", "save"),
])
def test_what_a_site_keeps_is_asked_about(kind: str, name: str, heading: str, says: str, does: str) -> None:
    """The brief of the owner: nothing outside this PC is changed without a card."""
    asked = replace(c(2, kind, name, heading=1), address="https://example.com/")
    view = page(c(1, "heading", heading), asked)
    assert judge_step(asked, view, says)[0] == does
    if (does, says) == ("save", "open"):
        assert result(replace(asked, address=""), view) == "open", "a program of this PC"


@pytest.mark.parametrize(("kind", "name", "address", "says", "does"), [
    ("link", "Buy", "https://example.com/", "open", "unknown"), ("link", "ORDER", "https://example.com/", "open", "unknown"),
    ("link", "खरीदें", "https://example.com/", "open", "unknown"), ("link", "Order online", "https://example.com/", "open", "open"),
    ("link", "Buy", "https://example.com/", "pay", "pay"), ("link", "Buy now", "https://example.com/", "open", "pay"),
    ("link", "Pay now", "https://example.com/", "open", "pay"), ("link", "Place order", "https://example.com/", "open", "pay"),
    ("button", "Buy", "https://example.com/", "open", "pay"), ("menu item", "Buy", "https://example.com/", "open", "pay"), ("link", "Buy", "", "open", "pay"),
])
def test_a_link_into_a_shop_is_asked_about_and_paying_stays_impossible(kind: str, name: str, address: str, says: str, does: str) -> None:
    asked = replace(c(2, kind, name), address=address)
    view = page(c(1, "heading", "Shoes"), asked)
    assert judge_step(asked, view, says)[0] == does                                                            # type: ignore[arg-type]
    if address and kind == "link":
        inside = replace(asked, dialog=3)
        assert judge_step(inside, page(c(3, "dialog", "Your cart"), inside), says)[0] == ("pay" if name != "Order online" else "open")  # type: ignore[arg-type]


@pytest.mark.parametrize(("name", "value", "site", "is_one_line", "is_private"), [
    ("Code", "port = 8080\nrun()", "https://example.com/", False, False), ("कोड", "x = 1", "https://example.com/", False, False),
    ("Code", "482913", "https://example.com/", True, True), ("Code", "Your code is 482913", "https://example.com/", False, True),
    ("Enter code", "482913", "https://example.com/", False, True), ("OTP", "482913", "https://example.com/", False, True),
    ("Code", "x = 1", "", False, True),
])
def test_an_editor_for_code_is_no_one_time_code(name: str, value: str, site: str, is_one_line: bool, is_private: bool) -> None:
    """Outside a page nobody can tell for certain that a field has several lines."""
    view = page(replace(c(1, "field", name, value), address=site, is_one_line=is_one_line))
    assert (rows_of(view)[0].value == "(private)") is is_private and is_private_there(view, 1, value) is is_private


@pytest.mark.parametrize(("text", "is_so"), [
    ("Draft saved", True), ("Saving…", True), ("Saved", True), ("Draft saved at 5:13 PM", True), ("Last saved 2 minutes ago", True),
    ("All changes saved in Drive", True), ("Your draft has been saved.", True), ("ड्राफ़्ट सेव किया गया", True), ("सेव हो रहा है…", True),
    ("Save", False), ("Saved replies", False), ("Not saved", False), ("Savings account", False), ("Your draft is visible to all", False),
    ("सेव करें", False), ("", False),
])
def test_what_only_says_that_it_is_saved(text: str, is_so: bool) -> None:
    assert says_it_is_saved(text) is is_so


def test_a_heading_outside_of_the_dialog_does_not_name_it() -> None:
    asked = c(3, "entry", "Asha", dialog=2, heading=1)
    assert result(asked, page(c(1, "heading", "Share with"), c(2, "dialog", "Contacts"), asked)) == "open"


@pytest.mark.parametrize(("title", "text", "button", "does"), [
    ("Open Zoom Meetings?", "https://example.com wants to open this application.", "Open Zoom Meetings", "unknown"),
    ("This site is trying to open Command Prompt.", "", "Open", "unknown"),
    ("Open Zoom Meetings?", "https://example.com wants to open this application.", "Cancel", "open"),
    ("Open a file", "Choose one", "Open", "open"),
])
def test_a_page_may_not_start_a_program_unasked(title: str, text: str, button: str, does: str) -> None:
    asked = c(3, "button", button, dialog=1)
    assert result(asked, page(c(1, "dialog", title), c(2, "text", text, dialog=1), asked)) == does


@pytest.mark.parametrize(("kind", "pressed"), [("box", False), ("option", False), ("slider", False), ("entry", True)])
def test_an_arrow_key_does_not_change_a_choice_unseen(hands: HandsBench, kind: str, pressed: bool) -> None:
    """Without a number, a key goes to whatever has the cursor."""
    window = hands.hand.open_windows[0]
    window.add(control(kind, "Who can see my last seen", "Nobody", CURSOR))
    hands.do([call("key", number=0, key="Down", shows=[])], [finish()])
    assert bool(hands.hand.steps) == pressed
