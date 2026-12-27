"""Typing (hands/keyboard.py) with a stand-in for Windows. No key is pressed: the real ones are for L16 and L17."""

from __future__ import annotations

import ctypes
from typing import Any

import pytest

from jarvis.hands import keyboard
from jarvis.hands.keyboard import KEYS, Keyboard, letters_of

WINDOW, ANOTHER = 7, 8
KEY_UP, KEY_UNICODE, KEY_EXTENDED = 0x2, 0x4, 0x1
SHIFT, CONTROL, ENTER, LETTER_A = 0x10, 0x11, 0x0D, 0x41


class FakeWindows:
    """What the keyboard module asks Windows. before_look is called before every letter, with how many have gone."""

    def __init__(self) -> None:
        self.sent: list[list[tuple[int, int, int]]] = []
        self.front, self.pointer, self.down = WINDOW, (100, 100), set()
        self.has_cursor = True
        self.before_look = lambda gone: None

    def SendInput(self, count: int, inputs: Any, size: int) -> int:
        assert (len(inputs), size) == (count, 40), "Windows ignores anything of another size"
        self.sent.append([(each.key.code, each.key.letter, each.key.flags) for each in inputs])
        return count

    def GetAsyncKeyState(self, key: int) -> int:
        return 0x8000 if key in self.down else 0

    def GetCursorPos(self, place: Any) -> int:
        place._obj.x, place._obj.y = self.pointer
        return 1

    @property
    def text(self) -> str:
        """What has arrived as letters."""
        codes = [letter for inputs in self.sent for code, letter, flags in inputs if flags == KEY_UNICODE]
        return b"".join(code.to_bytes(2, "little") for code in codes).decode("utf-16-le")


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> FakeWindows:
    fake = FakeWindows()

    def front_window() -> int:
        fake.before_look(len(fake.text))
        return fake.front

    monkeypatch.setattr(keyboard, "_user32", fake)
    monkeypatch.setattr(keyboard, "front_window", front_window)
    monkeypatch.setattr(keyboard, "window_around", lambda handle: handle)
    monkeypatch.setattr(keyboard, "LETTER_PAUSE", 0)
    return fake


def write(windows: FakeWindows, text: str, old: str = "goes") -> tuple[int, str]:
    typist = Keyboard(WINDOW, lambda: windows.has_cursor)
    return typist.write(text, old, lambda: None), typist.hindrance


def test_l16_a_letter_goes_together_with_its_signs() -> None:
    assert letters_of("नमस्ते 🙂") == ["न", "म", "स्", "ते", " ", "🙂"]
    assert letters_of("👩\u200d💻 ❤\ufe0f") == ["👩\u200d💻", " ", "❤\ufe0f"]
    assert letters_of("e\u0301a") == ["e\u0301", "a"]


@pytest.mark.parametrize("text", ["ok", "नमस्ते Asha 🙂", "👩\u200d💻!"])
def test_l16_the_whole_text_arrives(windows: FakeWindows, text: str) -> None:
    assert write(windows, text) == (len(text), "")
    assert windows.text == text


def test_l16_every_key_goes_down_and_up_in_one_go(windows: FakeWindows) -> None:
    write(windows, "a\n🙂")
    assert windows.sent[0] == [(CONTROL, 0, 0), (LETTER_A, 0, 0), (LETTER_A, 0, KEY_UP), (CONTROL, 0, KEY_UP)]
    assert windows.sent[2] == [(SHIFT, 0, 0), (ENTER, 0, 0), (ENTER, 0, KEY_UP), (SHIFT, 0, KEY_UP)]
    for inputs in windows.sent:
        held = [code or letter for code, letter, flags in inputs if not flags & KEY_UP]
        let_go = [code or letter for code, letter, flags in inputs if flags & KEY_UP]
        assert sorted(held) == sorted(let_go)


@pytest.mark.parametrize("text", ["one\n\u093ftwo", "one\n\u200dtwo", "one\u200d\ntwo", "\n\u0301"])
def test_l16_a_line_break_stays_alone(windows: FakeWindows, text: str) -> None:
    """Joined to the sign behind it, it would go out as a letter, and many chats send at that."""
    assert write(windows, text, "") == (len(text), "") and "\n" not in windows.text


@pytest.mark.parametrize("after", [0, 3])
def test_l17_what_windows_does_not_take_is_not_counted(windows: FakeWindows, after: int) -> None:
    """While the screen is being locked, for example."""
    take = windows.SendInput
    windows.SendInput = lambda count, inputs, size: take(count, inputs, size) if len(windows.sent) < after else 0
    assert write(windows, "x" * 30, "") == (after, "refused") and len(windows.text) == after
    typist = Keyboard(WINDOW, lambda: True)
    typist.press("Enter")
    assert typist.hindrance == "refused"


def test_l16_adding_goes_to_the_end_instead_of_replacing(windows: FakeWindows) -> None:
    write(windows, "a", "stays")
    end = KEYS["End"]
    down, up = KEY_EXTENDED, KEY_EXTENDED | KEY_UP
    assert windows.sent[0] == [(CONTROL, 0, 0), (end, 0, down), (end, 0, up), (CONTROL, 0, KEY_UP)]


def test_an_empty_text_empties_the_field(windows: FakeWindows) -> None:
    assert write(windows, "") == (0, "")
    assert windows.sent[1:] == [[(0x08, 0, 0), (0x08, 0, KEY_UP)]]
    assert write(windows, "", "stays") == (0, "")
    assert len(windows.sent) == 3
    assert write(windows, "", "") == (0, "")
    assert len(windows.sent) == 3


@pytest.mark.parametrize(
    ("name", "value", "hindrance"),
    [
        ("front", ANOTHER, "window"),
        ("pointer", (150, 100), "owner"),
        ("down", {0x41}, "owner"),
        ("down", {0x01}, "owner"),
        ("has_cursor", False, "cursor"),
    ],
)
def test_l17_it_stops_and_knows_how_much_has_arrived(
    windows: FakeWindows, name: str, value: Any, hindrance: str
) -> None:
    text = "x" * 300

    def disturb(gone: int) -> None:
        if gone == 42:
            setattr(windows, name, value)

    windows.before_look = disturb
    typed, why = write(windows, text)
    assert (len(windows.text), why) == (typed, hindrance)
    assert 42 <= typed < 42 + 5


def test_l17_a_mouse_on_a_table_trembles_and_jarvis_presses_a_key_itself(windows: FakeWindows) -> None:
    def tremble(gone: int) -> None:
        windows.pointer = (100 + gone % 4, 100 - gone % 3)
        windows.down = {0xE7}

    windows.before_look = tremble
    assert write(windows, "x" * 50) == (50, "")


def test_l17_nothing_is_typed_when_the_cursor_is_elsewhere(windows: FakeWindows) -> None:
    windows.has_cursor = False
    assert write(windows, "secret") == (0, "cursor")
    assert windows.sent == []


def test_a_single_key(windows: FakeWindows) -> None:
    typist = Keyboard(WINDOW, lambda: True)
    typist.press("Page Down")
    assert windows.sent == [[(0x22, 0, KEY_EXTENDED), (0x22, 0, KEY_EXTENDED | KEY_UP)]]
    windows.front = ANOTHER
    typist.press("Enter")
    assert (len(windows.sent), typist.hindrance) == (1, "window")


def test_windows_expects_this_size() -> None:
    assert ctypes.sizeof(keyboard._Input) == 40
