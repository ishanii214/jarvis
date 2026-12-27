"""Whom the owner means by a name, and whether a message is in their own words. Quick, without a page."""
from __future__ import annotations

import pytest

from jarvis.browser.steps import Agreed
from jarvis.cancel import CancelToken
from jarvis.safety.orders import is_dictated
from jarvis.whatsapp.names import (
    BEHIND_THE_NAME, as_number, as_said, digits_in, is_family, is_same_word, names_of_family, number_as_said, part_that_was_said, pick,
)  # fmt: skip
from jarvis.whatsapp.work import Outbox


@pytest.mark.parametrize(("one", "other", "same"), [
    ("aakash", "akash", True), ("राहुल", "rahul", True), ("प्रिया", "priya", True), ("पूजा", "pooja", True), ("मैं", "main", True), ("hun", "hoon", True), ("नहीं", "nahi", True),
    ("विक्रम", "vikram", True), ("लक्ष्मी", "laxmi", True), ("sunit", "sunita", False), ("karan", "kiran", False), ("rahul", "rohil", False), ("bed", "bad", False),
])
def test_words_that_sound_the_same(one: str, other: str, same: bool) -> None:
    assert is_same_word(one, other) is same


@pytest.mark.parametrize(("asked", "names", "one", "several"), [
    ("Rahul", ["Rahul Sharma", "Rahul Office"], None, ["Rahul Sharma", "Rahul Office"]), ("Rahul", ["Rahul", "Rahul Sharma"], "Rahul", []), ("Rahul", ["Raahul Sharma 😎", "Priya"], "Raahul Sharma 😎", []),
    ("राहुल", ["Rahul Sharma"], "Rahul Sharma", []), ("Priya", ["प्रिया"], "प्रिया", []), ("Rahul", ["Rahul Papa"], None, []), ("Rahul", ["Rahul Bhai", "Rohit"], "Rahul Bhai", []),
    ("mom", ["Mom ❤️", "Rohan Mom"], "Mom ❤️", []), ("mom", ["Rohan Mom"], None, []), ("Priya", ["Priyanka", "Pritam"], None, []), ("Rahul", ["Rahul", "Rahul"], None, ["Rahul", "Rahul"]),
    ("Family group", ["Family Group 🏠", "Family"], "Family Group 🏠", []), ("सुमन", ["समन", "सुमन"], "सुमन", []), ("Neha", ["Neha 👩🏽‍⚕️"], "Neha 👩🏽‍⚕️", []),
])
def test_whose_chat_is_meant(asked: str, names: list[str], one: str | None, several: list[str]) -> None:
    found = pick(asked, names, str)
    assert (found.one, list(found.several)) == (one, several)


def test_relatives_have_several_names() -> None:
    assert "mummy" in names_of_family("Mom") and names_of_family("Rahul") == ()
    assert is_family("mom", "Mummy 😍") and not is_family("mom", "Papa")


def test_numbers() -> None:
    assert (as_number("+91 98765-43210"), as_number("098765 43210"), as_number("+1 (415) 555-0100"), as_number("Rahul"), as_number("12")) == ("919876543210", "919876543210", "14155550100", "", "")
    assert "9876543210" in digits_in("call nine eight seven six five 43210 now").replace(" ", "")


@pytest.mark.parametrize(("name", "said", "parts"), [
    ("Rahul", ["Rahul ko message karo"], ("Rahul",)), ("Rahul", ["राहुल को मैसेज करो"], ("राहुल",)), ("Mom ❤️", ["mummy ko bol do"], ("mummy",)), ("Rahul", ["reply to Rahul's message: ok"], ("Rahul's",)),
    ("Rahul Sharma", ["text Rahul hi", "the Sharma one"], ("Rahul", "Sharma")), ("Family Group", ["family group mein hi bhejo"], ("family group",)),
    ("Rahul Sharma", ["text Rahul hi"], ()), ("Priya Sharma", ["send ok to Priya Verma"], ()), ("Rahul Sharma", ["text Rahul and Priya Sharma hi"], ()), ("Rahul", ["tell them I'm late"], ()), ("Rahul", [], ()), ("", ["hi"], ()),
])
def test_the_name_as_the_owner_has_said_it(name: str, said: list[str], parts: tuple[str, ...]) -> None:
    assert as_said(name, said) == parts


def test_a_part_of_the_name() -> None:
    """Claude can write out the whole name, of which the owner has only said the first."""
    assert part_that_was_said("Rahul Sharma", ["text Rahul hi"]) == "Rahul" and not part_that_was_said("Rahul Sharma", ["text him hi"])


@pytest.mark.parametrize(("said", "given"), [
    ("text 98765 43210 that I'm late", "98765 43210"), ("text +91 98765-43210: hi", "98765 43210"), ("send 5 to 9876543210", "9876543210"),
    ("text nine eight seven six five four three two one zero that I'm late", "nine eight seven six five four three two one zero"), ("send 5 to 98765 43211", ""), ("text Rahul", ""),
])
def test_the_number_as_the_owner_has_said_it(said: str, given: str) -> None:
    assert number_as_said("919876543210", [said]) == ((given,) if given else ())


@pytest.mark.parametrize(("said", "name", "text", "goes"), [
    (["Tell Rahul that I'm late"], "Rahul", "I'm late", True), (["राहुल को मैसेज करो कि मैं लेट हूँ"], "Rahul", "मैं लेट हूँ", True), (["text mom I'll be home by eight"], "Mummy", "I'll be home by eight", True),
    (["Rahul ko message karo ki main late hoon", "the Sharma one"], "Rahul Sharma", "main late hoon", True), (["send a message to Priya", "say that I'm coming, please"], "Priya", "I'm coming", True),
    (["send a message", "Priya, I'm late"], "Priya", "I'm late", True), (["text 98765 43210 that I'm late"], "919876543210", "I'm late", True),
    # Another person's name or number, or none
    (["text Priya I love you", "what did Rahul write?"], "Rahul", "I love you", False), (["Tell Priya that Rahul is late"], "Rahul", "Rahul is late", False), (["text Priya and Neha I'm late"], "Rahul", "I'm late", False),
    (["text mom my new number is 98765 43210"], "919876543210", "my new number is 98765 43210", False), (["text Rahul Sharma I'm late"], "Rahul Verma", "I'm late", False),
])
def test_whether_it_goes_out_without_a_question(said: list[str], name: str, text: str, goes: bool) -> None:
    said_as = number_as_said(name, said) if name.isdecimal() else as_said(name, said)
    assert (bool(said_as) and is_dictated([text], said_as, said)) is goes


@pytest.mark.parametrize("shown, is_it", [
    ("Priya", True), ("Priya online", True), ("Priya\nlast seen today at 10:32", True), ("Priya last seen today at 10:32\u202fpm", True), ("Priya last seen 12/20/2026 at 9:05 am", True),
    ("Priya typing…", True), ("Priya click here for contact info", True), ("Priya Sharma", False), ("Priya Sharma online", False), ("Priyanka", False), ("Priya online Asha, Ravi", False), ("online", False),
    ("Priya last seen with Ravi at 10:32", False), ("Office Priya", False), ("", False)])
def test_whose_chat_is_open(shown: str, is_it: bool) -> None:
    """The line at the top of a chat has more in it than the name. What was agreed for Priya mustn't go to Priya Sharma."""
    assert Agreed("Priya", "hello", BEHIND_THE_NAME).is_to(shown) is is_it
    assert Agreed("Priya", "hello").is_to(shown) is (shown == "Priya")


def test_the_same_goes_out_once_for_one_request() -> None:
    outbox, what, late, weather = Outbox(), "I'm late", "text Rahul I'm late", "what's the weather"
    first, second = CancelToken(), CancelToken()
    assert outbox.since("Rahul", what, [late], first) == [late]
    outbox.note("Rahul", what, ["hello", late], first)
    assert not outbox.since("Rahul", what, ["hello", late], first), "it is still the same request"
    # The next one, which also has those before it that it answers
    assert outbox.since("Rahul", what, ["hello", late, weather], second) == [weather]
    assert outbox.since("Rahul", what, [late], second) == [late] and outbox.since("Rahul", what, [late, late], second) == [late], "the owner says it again"
    assert outbox.since("Priya", what, [late], first) == [late]
    outbox.forget("Rahul", what)
    assert outbox.since("Rahul", what, ["hello", late], first) == ["hello", late]
