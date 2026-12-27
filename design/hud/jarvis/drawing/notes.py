"""What Jarvis keeps of its drawings: the page of each, so that it can be changed later, and how it was before."""

from __future__ import annotations

import hashlib
import os
from contextlib import suppress
from dataclasses import asdict, dataclass, field, fields
from typing import TYPE_CHECKING, Any

from jarvis.store import read_json, write_json

if TYPE_CHECKING:
    from pathlib import Path

MOST_DRAWINGS = 100
MOST_PAGES = 10


@dataclass
class Notes:
    """path: the file. digest: of what Jarvis wrote into it. pages: how the drawing was, the last one as it is now.
    pictures: the paths of the owner's pictures in it."""

    path: str
    digest: str
    size: str
    pages: list[str]
    pictures: list[str] = field(default_factory=list)


class Portfolio:
    """One file for each drawing, in a folder of Jarvis's own."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def keep(self, notes: Notes) -> None:
        """Raises SaveError. The drawings that weren't touched for longest are forgotten when there are too many."""
        self._folder.mkdir(parents=True, exist_ok=True)
        notes.pages = notes.pages[-MOST_PAGES:]
        write_json(self._place(notes.path), {"format": 1} | asdict(notes))
        for old in self._files()[MOST_DRAWINGS:]:
            with suppress(OSError):
                old.unlink()

    def find(self, path: Path) -> Notes | None:
        """What is known of the drawing in this file, also when the owner has moved or renamed it."""
        notes = self._read(self._place(str(path)))
        if notes:
            return notes
        digest = digest_of(path)
        known = (self._read(file) for file in self._files()) if digest else ()
        return next((notes for notes in known if notes and notes.digest == digest), None)

    def last(self) -> Notes | None:
        """The drawing that was worked on last."""
        return next((notes for notes in map(self._read, self._files()) if notes), None)

    def _files(self) -> list[Path]:
        """The one that was written last comes first."""
        found = []
        with suppress(OSError):
            for file in self._folder.glob("*.json"):
                with suppress(OSError):
                    found.append((file.stat().st_mtime_ns, file))
        return [file for _, file in sorted(found, reverse=True)]

    def _place(self, path: str) -> Path:
        return self._folder / f"{hashlib.sha256(os.path.normcase(path).encode()).hexdigest()[:20]}.json"

    def _read(self, file: Path) -> Notes | None:
        return read_json(file, _parse, None).value


def digest_of(path: Path) -> str:
    """Of what is in the file now, or nothing if it can't be read."""
    try:
        with open(path, "rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()
    except OSError:
        return ""


def _parse(value: Any) -> Notes | None:
    if not isinstance(value, dict) or value.get("format") != 1:
        raise ValueError("not a drawing")
    texts = [value.get(name) for name in ("path", "digest", "size")]
    lists = [value.get(name) for name in ("pages", "pictures")]
    if not all(isinstance(text, str) for text in texts) or not value.get("pages"):
        raise ValueError("not a drawing")
    if not all(isinstance(each, list) and all(isinstance(one, str) for one in each) for each in lists):
        raise ValueError("not a drawing")
    return Notes(**{one.name: value[one.name] for one in fields(Notes)})
