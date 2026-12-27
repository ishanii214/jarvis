"""Facts the owner asked Jarvis to remember."""

from __future__ import annotations

import re
import threading
from dataclasses import asdict, dataclass
from datetime import date
from typing import TYPE_CHECKING, Any

from jarvis.errors import ToolFailed
from jarvis.store import SaveError, read_json, write_json

if TYPE_CHECKING:
    from pathlib import Path

MOST_FACTS = 200
LONGEST_FACT = 300


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    added: str


class Memory:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self.trouble = read_json(path, _parse, (1, ()))
        self._next, self._facts = self.trouble.value

    def facts(self) -> list[Fact]:
        return list(self._facts)

    def add(self, text: str) -> Fact:
        line = " ".join(text.split())
        if not line:
            raise ToolFailed("The fact is empty, so there is nothing to remember.")
        if len(line) > LONGEST_FACT:
            raise ToolFailed(f"That is too long. Keep a fact under {LONGEST_FACT} characters.")
        with self._lock:
            for fact in self._facts:
                if _same(fact.text) == _same(line):
                    raise ToolFailed(f"Already remembered as {fact.id}.")
            if len(self._facts) >= MOST_FACTS:
                raise ToolFailed(f"Memory is full, with {MOST_FACTS} facts. Ask the owner what to forget.")
            fact = Fact(f"m{self._next}", line, date.today().isoformat())
            self._keep(self._next + 1, (*self._facts, fact))
            return fact

    def remove(self, fact_id: str) -> Fact | None:
        with self._lock:
            for fact in self._facts:
                if fact.id == fact_id:
                    self._keep(self._next, tuple(other for other in self._facts if other is not fact))
                    return fact
        return None

    def _keep(self, next_number: int, facts: tuple[Fact, ...]) -> None:
        """Saves first, so that what is in memory is never more than what is on the disk."""
        if self.trouble.trouble == "locked":
            raise SaveError(
                "Nothing can be saved, because the file with the remembered facts was in use by another program "
                "when Jarvis started. Jarvis has to be started again."
            )
        write_json(self._path, {"format": 1, "next": next_number, "facts": [asdict(fact) for fact in facts]})
        self._next, self._facts = next_number, facts


def _same(text: str) -> str:
    return text.casefold().removesuffix(".").rstrip()


def _parse(value: Any) -> tuple[int, tuple[Fact, ...]]:
    facts = tuple(_parse_fact(item) for item in _list_in(value, "facts"))
    used = [int(match[1]) for fact in facts if (match := re.fullmatch(r"m(\d+)", fact.id))]
    kept = value.get("next")
    return max([1, *(number + 1 for number in used), kept if type(kept) is int else 1]), facts


def _parse_fact(item: Any) -> Fact:
    if not isinstance(item, dict) or not all(isinstance(item.get(name), str) for name in ("id", "text", "added")):
        raise ValueError("a fact needs an id, a text and a date")
    return Fact(item["id"], " ".join(item["text"].split()), item["added"])


def _list_in(value: Any, name: str) -> list[Any]:
    if not isinstance(value, dict) or not isinstance(value.get(name), list):
        raise ValueError(f"the list {name} is missing")
    return value[name]
