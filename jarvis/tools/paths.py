"""What every tool that takes a path has to do before it acts."""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import TYPE_CHECKING

from jarvis.errors import Blocked, ToolFailed
from jarvis.paths import KNOWN_FOLDERS
from jarvis.safety.files import Landmarks, Target, is_inside, landmarks, resolve
from jarvis.safety.levels import Level, Ruling
from jarvis.store import REASONS, plain_reason

if TYPE_CHECKING:
    from pathlib import Path

    from jarvis.paths import Paths
    from jarvis.tools.registry import Services

KILOBYTE = 1024
DISK_FULL = 112


def not_blocked(ruling: Ruling) -> Ruling:
    """Refuses what is forbidden before anything is said about the file, even whether it is there."""
    if ruling.level == Level.BLOCK:
        raise Blocked(ruling.reason)
    return ruling


def must_exist(target: Target) -> None:
    if not target.exists:
        raise ToolFailed(f"There is nothing at {target.path}.")


def must_be_folder(target: Target) -> None:
    must_exist(target)
    if not target.is_folder:
        raise ToolFailed(f"{target.path} is a file, not a folder.")


def must_be_file(target: Target) -> None:
    if target.is_folder:
        raise ToolFailed(f"{target.path} is a folder. Use list_folder to see what is in it.")


def check_again(s: Services, targets: dict[str, Target]) -> None:
    """Right before the action: every path still has to mean what the owner has seen on the card."""
    marks = Landmarks(s.paths)
    for text, target in targets.items():
        if resolve(text, marks) != target:
            raise ToolFailed(f"{target.path} changed while the owner was deciding, so nothing was done.")
        if marks.is_dry_run and not is_inside(target.path, marks.root):
            raise ToolFailed(f"This is a dry run, so only files inside {s.paths.root} can be used.")


@contextmanager
def explaining(path: Path) -> Iterator[None]:
    """Turns Windows' refusals into something Claude can pass on."""
    try:
        yield
    except OSError as error:
        if plain_reason(error) == REASONS[DISK_FULL]:
            raise ToolFailed(f"Windows couldn't do that for {path}, because the disk is full.") from error
        raise ToolFailed(f"Windows wouldn't allow that for {path}. It may be open in another program.") from error


def shown(path: Path, p: Paths | Landmarks) -> str:
    """A path as the owner reads it: Downloads\\list.txt for one in their folder for downloads, otherwise in full."""
    around = [
        (len(folder.parts), name)
        for name, folder in zip(KNOWN_FOLDERS, landmarks(p).own)
        if name != "home" and is_inside(path, folder)
    ]
    if not around:
        return str(path)
    depth, name = max(around)
    return "\\".join([name.capitalize(), *path.parts[depth:]])


def item_rows(items: list[Path], marks: Landmarks) -> tuple[list[tuple[str, str]], dict[Path, str]]:
    """For a card: how each item is called on it, and the row that names their folder if they are all in one."""
    folders = {item.parent for item in items}
    if len(folders) > 1:
        return [], {item: shown(item, marks) for item in items}
    return [("From", shown(folders.pop(), marks))], {item: item.name for item in items}


def item_line(item: Path, name: str) -> str:
    """Such as "list.txt  3.4 KB  14 Mar 2025" or "Holiday  folder"."""
    try:
        found = os.stat(item)
    except OSError:
        return name
    if stat.S_ISDIR(found.st_mode):
        return f"{name}  folder"
    return f"{name}  {size_text(found.st_size)}  {date_text(found.st_mtime, '%#d %b %Y')}"


def date_text(changed: float, pattern: str = "%Y-%m-%d %H:%M") -> str:
    try:
        return f"{datetime.fromtimestamp(changed):{pattern}}"
    except (OSError, ValueError, OverflowError):
        # A file can have any date, such as one in the year 1601.
        return "no date"


def count(number: int, thing: str) -> str:
    return f"{number:,} {thing}" if number == 1 else f"{number:,} {thing}s"


def size_text(size: int) -> str:
    """Such as "512 bytes", "3.4 MB" or "120 MB"."""
    if size < KILOBYTE:
        return count(size, "byte")
    amount, units = size / KILOBYTE, ["KB", "MB", "GB", "TB"]
    while amount >= KILOBYTE and len(units) > 1:
        amount /= KILOBYTE
        units.pop(0)
    return f"{amount:.1f} {units[0]}" if amount < 10 else f"{amount:.0f} {units[0]}"
