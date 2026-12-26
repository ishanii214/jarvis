"""How careful Jarvis has to be with an action."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class Level(IntEnum):
    ALLOW = 0
    ASK = 1
    ASK_CLICK = 2
    BLOCK = 3


@dataclass(frozen=True)
class Ruling:
    """A level and, unless it is ALLOW, the reason in plain English."""

    level: Level
    reason: str = ""


ALLOWED = Ruling(Level.ALLOW)


def strictest(*rulings: Ruling) -> Ruling:
    """The strictest one. Of several with the same level, the first."""
    return max(rulings, key=lambda ruling: ruling.level, default=ALLOWED)
