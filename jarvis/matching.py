"""Finding the app or the window that the owner means by a name."""

from __future__ import annotations

import difflib
import re
from collections.abc import Callable
from typing import TypeVar

from jarvis.pc.base import WindowInfo

T = TypeVar("T")
Window = TypeVar("Window", bound=WindowInfo)

SIMILAR = 0.8


def best_matches(asked: str, things: list[T], names_of: Callable[[T], list[str]]) -> list[T]:
    """The things whose name fits what was asked for, but only those that fit best."""
    wanted = plain(asked)
    if not wanted:
        return []
    fits: tuple[Callable[[str], bool], ...] = (
        lambda name: name == wanted,
        lambda name: name.startswith(wanted) or wanted.startswith(f"{name} "),
        lambda name: set(wanted.split()) <= set(name.split()),
        lambda name: difflib.SequenceMatcher(None, wanted, name).ratio() >= SIMILAR,
    )
    for fit in fits:
        found = [thing for thing in things if any(fit(plain(name)) for name in names_of(thing) if plain(name))]
        if found:
            return found
    return []


def matching_windows(asked: str, windows: list[Window]) -> list[Window]:
    """The windows of the program with that name, or else those that have it in their title."""
    return windows_of_program(asked, windows) or windows_with_title(asked, windows)


def windows_of_program(asked: str, windows: list[Window]) -> list[Window]:
    return best_matches(asked, windows, _names_of_program)


def windows_with_title(asked: str, windows: list[Window]) -> list[Window]:
    wanted = plain(asked)
    return [window for window in windows if wanted and wanted in plain(window.title)]


def programs_of(windows: list[Window]) -> list[str]:
    return list(dict.fromkeys(window.description or window.program for window in windows))


def is_same_name(one: str, other: str) -> bool:
    return plain(one) == plain(other)


def likeness(asked: str, name: str) -> float:
    return difflib.SequenceMatcher(None, plain(asked), plain(name)).ratio()


def _names_of_program(window: WindowInfo) -> list[str]:
    return [window.program.rpartition(".")[0] or window.program, window.description]


def plain(name: str) -> str:
    """Small letters and digits only, with single spaces between the words."""
    return " ".join(re.sub(r"[\W_]+", " ", name.lower()).split())
