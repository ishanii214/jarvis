"""The names of the window's colours. The page changes them every minute or two, and every start begins with others."""

from __future__ import annotations

import random

LOOKS = ("blue", "cyan", "orange", "green", "violet", "pink", "gold", "red", "ice", "lime", "indigo", "aurora")


def next_look(last: str) -> str:
    """Blue for the very first start, afterwards another one than the last."""
    return random.choice([look for look in LOOKS if look != last]) if last else LOOKS[0]
