"""How careful Jarvis has to be with an action."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import IntEnum


class Level(IntEnum):
    ALLOW = 0
    ASK = 1
    BLOCK = 2


@dataclass(frozen=True)
class Ruling:
    """A level and, unless it is ALLOW, the reason in plain English.

    order: a key of KINDS in orders.py. If the owner has asked for just that in their own words, nobody asks them once
    more. Without it they are asked every time.
    """

    level: Level
    reason: str = ""
    order: str = ""


ALLOWED = Ruling(Level.ALLOW)


def strictest(*rulings: Ruling) -> Ruling:
    """The strictest one. Of several with the same level one that is always asked about, or else the first."""
    result = max(rulings, key=lambda ruling: (ruling.level, not ruling.order), default=ALLOWED)
    orders = {ruling.order for ruling in rulings if ruling.level == result.level}
    # One order doesn't cover what another one is for.
    return result if len(orders) <= 1 or not result.order else replace(result, order="")
