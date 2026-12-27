"""Reading and writing small files so that nothing is lost when something goes wrong half-way."""

from __future__ import annotations

import errno
import json
import os
import secrets
import shutil
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Generic, Literal, TypeVar

from jarvis import log

T = TypeVar("T")

READ_TRIES = 5
READ_PAUSE = 0.2
WRITE_TRIES = 5
WRITE_PAUSE = 0.1

NAMES = {
    "settings.json": "The settings",
    "memory.json": "The remembered facts",
    "reminders.json": "The reminders",
    "plans.json": "The planned jobs",
    "desk.json": "What you chose for the window",
    "notes.txt": "Your notes",
    ".env": "The key",
}

REASONS = {
    2: "the folder isn't there any more",
    3: "the folder isn't there any more",
    5: "Windows doesn't allow it",
    19: "the disk is write-protected",
    32: "another program is using the file",
    33: "another program is using the file",
    39: "the disk is full",
    112: "the disk is full",
    123: "Windows doesn't allow that name",
    206: "the path is too long",
}
REASONS_BY_ERRNO = {
    errno.ENOENT: REASONS[2],
    errno.EACCES: REASONS[5],
    errno.EROFS: REASONS[19],
    errno.ENOSPC: REASONS[112],
    errno.EINVAL: REASONS[123],
}
# What the owner can do about it
ADVICE = {
    REASONS[112]: " Free some space and try again.",
    REASONS[5]: " Another program may be using the file, or it is write-protected.",
    REASONS[32]: " Close that program and try again.",
}


class SaveError(Exception):
    """A file couldn't be written. The message is ready for the owner."""

    @classmethod
    def about(cls, what: str, error: OSError) -> SaveError:
        reason = plain_reason(error)
        return cls(f"{what} couldn't be saved: {reason}.{ADVICE.get(reason, '')}")


@dataclass(frozen=True)
class Loaded(Generic[T]):
    """What a file held, or the default and what was wrong with the file."""

    value: T
    trouble: Literal["", "damaged", "locked"] = ""
    set_aside: str = ""


def read_json(path: Path, parse: Callable[[Any], T], default: T) -> Loaded[T]:
    """Reads a file. A damaged one is renamed and kept; parse raises ValueError for a wrong shape."""
    try:
        data = read_bytes(path)
    except FileNotFoundError:
        return Loaded(default)
    except OSError:
        return Loaded(default, "locked")
    try:
        return Loaded(parse(json.loads(data.decode("utf-8-sig"))))
    except (ValueError, RecursionError):
        aside = unused(path.with_name(f"{path.name}.damaged-{datetime.now():%Y%m%d-%H%M%S}"))
    try:
        os.rename(path, aside)
    except OSError:
        return Loaded(default, "locked")
    log.event("problem", damaged=path.name, kept_as=aside.name)
    return Loaded(default, "damaged", aside.name)


def write_json(path: Path, value: Any) -> None:
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def write_text(path: Path, text: str) -> None:
    write_bytes(path, text.encode("utf-8", "replace"))


def write_bytes(path: Path, data: bytes) -> None:
    """Writes a temporary file next to the real one and then swaps them, so that a crash leaves the old one whole."""
    temporary = path.with_name(f"~jarvis-{secrets.token_hex(6)}.tmp")
    try:
        with open(temporary, "wb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        _repeat(lambda: os.replace(temporary, path), WRITE_TRIES, WRITE_PAUSE)
    except OSError as error:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)
        raise SaveError.about(NAMES.get(path.name, f"The file {path.name}"), error) from error


def rename(old: Path, new: Path) -> None:
    """Renames a file or folder, also when a virus scanner holds it for a moment. Raises OSError."""
    _repeat(lambda: os.rename(old, new), WRITE_TRIES, WRITE_PAUSE)


def remove_folder(path: Path) -> None:
    """Removes a folder with all that is in it, also when a virus scanner holds a file for a moment."""
    with suppress(OSError):
        _repeat(lambda: shutil.rmtree(path), WRITE_TRIES, WRITE_PAUSE)


def plain_reason(error: OSError) -> str:
    """Why Windows refused, in words that fit after a colon."""
    code = getattr(error, "winerror", None)
    if code in REASONS:
        return REASONS[code]
    return REASONS_BY_ERRNO.get(error.errno or 0, "Windows reported a problem with the disk")


def read_bytes(path: Path) -> bytes:
    """Reads a file, also when a virus scanner holds it for a moment. Raises OSError."""
    return _repeat(path.read_bytes, READ_TRIES, READ_PAUSE)


def _repeat(action: Callable[[], T], tries: int, pause: float) -> T:
    """Tries again after a moment, because a virus scanner or a sync program may hold the file."""
    for _ in range(tries - 1):
        try:
            return action()
        except FileNotFoundError:
            raise
        except OSError:
            time.sleep(pause)
    return action()


def unused(path: Path) -> Path:
    """The path itself, or with a number behind it when that name is taken."""
    candidate, number = path, 2
    while candidate.exists():
        candidate, number = path.with_name(f"{path.name}-{number}"), number + 1
    return candidate
