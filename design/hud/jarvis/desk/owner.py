"""The first name of whoever has signed in to Windows. It is only for the window: never logged, and never sent."""

from __future__ import annotations

import ctypes
import os
import unicodedata
from contextlib import suppress
from ctypes import wintypes
from itertools import takewhile

FULL_NAME = 3
SHORTEST, LONGEST = 2, 12


def first_name() -> str:
    """Empty when neither the full name nor the name of the account begins with something like a name."""
    for name in (_full_name(), _account()):
        letters = "".join(takewhile(_is_letter, name.strip()))
        if SHORTEST <= len(letters) <= LONGEST:
            return letters
    return ""


def _is_letter(sign: str) -> bool:
    # In Hindi the signs for vowels count as marks.
    return unicodedata.category(sign)[0] in "LM"


def _full_name() -> str:
    ask, size = ctypes.WinDLL("secur32").GetUserNameExW, wintypes.ULONG()
    ask(FULL_NAME, None, ctypes.byref(size))
    name = ctypes.create_unicode_buffer(size.value + 1)
    size = wintypes.ULONG(len(name))
    return name.value if ask(FULL_NAME, name, ctypes.byref(size)) else ""


def _account() -> str:
    with suppress(OSError):
        return os.getlogin()
    return ""
