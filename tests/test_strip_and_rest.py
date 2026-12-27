"""The strip that shows while Jarvis has the mouse, in the colours of the window, and a window that rests while others hide it."""
from __future__ import annotations

import ctypes
import re
from types import SimpleNamespace
from typing import Any

import pytest

from helpers import PROGRAM
from jarvis.desk.looks import LOOKS
from jarvis.ui import strip, window
from jarvis.ui.bridge import PageSender


def light(colour: int) -> float:
    share = lambda part: (part / 255 / 12.92) if part <= 10 else ((part / 255 + 0.055) / 1.055) ** 2.4
    return 0.2126 * share(colour >> 16) + 0.7152 * share(colour >> 8 & 255) + 0.0722 * share(colour & 255)


def contrast(one: int, other: int) -> float:
    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("name", LOOKS)
def test_the_strip_has_the_colour_of_the_window(name: str) -> None:
    css = (PROGRAM / "jarvis" / "ui" / "page.css").read_text(encoding="utf-8")
    (neon,) = re.findall(rf'\[data-look="{name}"\] {{ --neon: #(\w{{6}});', css)
    look = strip._Look("Jarvis has the mouse", False, (0, 0, 1920, 1080), 144, strip._neon_of(name))
    assert look.neon == int(neon, 16)
    assert look.tone(1) == look.neon and look.tone(0) == strip.BACKGROUND
    tones = [light(look.tone(share)) for share in (0, strip.FIELD, strip.RAISED, strip.PRESSED, strip.EDGE, 1)]
    assert tones == sorted(tones) and len(set(tones)) == 6, "each of them is a little brighter"
    assert all(contrast(strip.TEXT, look.tone(share)) >= 4.5 for share in (0, strip.FIELD, strip.RAISED, strip.PRESSED)), "its words can be read"


class Screen:
    """Windows' own functions, with a window of a hundred by a hundred and what lies over it."""

    def __init__(self, *, in_front: int = 0, is_small: bool = False, over: Any = lambda x, y: 7) -> None:
        self._in_front, self._is_small, self._over = in_front, is_small, over
        self.asked: list[tuple[int, int]] = []

    def GetForegroundWindow(self) -> int:
        return self._in_front

    def IsIconic(self, hwnd: int) -> bool:
        return self._is_small

    def GetWindowRect(self, hwnd: int, place: Any) -> None:
        ctypes.memmove(place, bytes((ctypes.c_long * 4)(1000, 200, 1100, 300)), 16)

    def WindowFromPoint(self, point: Any) -> int:
        self.asked.append((point.x, point.y))
        return self._over(point.x, point.y)

    def GetAncestor(self, hwnd: int, kind: int) -> int:
        return {51: 5}.get(hwnd, hwnd)                       # 51 is the browser inside of window 5


@pytest.mark.parametrize("screen, is_behind", [
    (Screen(), True), (Screen(in_front=5), False), (Screen(is_small=True), False), (Screen(over=lambda x, y: 51), False),
    (Screen(over=lambda x, y: 51 if x > 1085 else 7), False), (Screen(over=lambda x, y: 0), True),
])
def test_whether_others_hide_the_window(monkeypatch: pytest.MonkeyPatch, screen: Screen, is_behind: bool) -> None:
    monkeypatch.setattr(window, "_user32", lambda: screen)
    assert window._is_behind_others(5) is is_behind
    assert all(1000 <= x < 1100 and 200 <= y < 300 for x, y in screen.asked)


def test_the_page_hears_of_it_only_when_it_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[Any] = []
    states = iter([False, True, True, False, False])
    monkeypatch.setattr(window, "_is_behind_others", lambda hwnd: next(states))
    me = SimpleNamespace(_hwnd=5, _is_behind=False, _sender=SimpleNamespace(push=sent.append))
    for _ in range(5):
        window._Window._notice_others(me)
    assert sent == [{"type": "behind", "on": True}, {"type": "behind", "on": False}]


def test_when_the_page_is_ready() -> None:
    sender = PageSender(lambda script: None)
    assert not sender.is_ready
    sender.page_ready()
    assert sender.is_ready
    sender.page_gone()
    assert not sender.is_ready
    sender.stop()
