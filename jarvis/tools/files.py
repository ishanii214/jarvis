"""Looking through folders and reading files."""

from __future__ import annotations

import heapq
import os
import re
import stat
import time
import unicodedata
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from jarvis import pictures
from jarvis.brain.tool import tool
from jarvis.errors import ToolFailed
from jarvis.insets import Inset
from jarvis.lines import READ_OUTSIDE, READ_PASSWORDS
from jarvis.safety.approvals import make_card
from jarvis.safety.files import READ_PASSWORDS as MAY_HOLD_PASSWORDS
from jarvis.safety.files import judge_list, judge_read, resolve
from jarvis.safety.untrusted import untrusted
from jarvis.tools.paths import (
    check_again,
    count,
    date_text,
    explaining,
    must_be_file,
    must_be_folder,
    must_exist,
    not_blocked,
    shown,
    size_text,
)
from jarvis.tools.reading import PICTURES, read_picture

if TYPE_CHECKING:
    from jarvis.cancel import CancelToken
    from jarvis.safety.files import Target
    from jarvis.tools.registry import Services

MOST_ENTRIES = 200
MOST_FOUND = 50
SEARCH_SECONDS = 10
PART = 20_000

HIDDEN = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM
NOT_SEARCHED = {"appdata", "node_modules"}


def tools(s: Services) -> list[Any]:
    @tool
    def list_folder(path: str) -> str:
        """List what is in a folder, with sizes and dates, folders first. Shows at most 200 entries.

        Args:
            path: The full path, or one that starts with Desktop, Documents, Downloads, Pictures, Music or Videos.
        """
        target = resolve(path, s.paths)
        not_blocked(judge_list(target, s.paths))
        must_be_folder(target)
        check_again(s, {path: target})
        with explaining(target.path), os.scandir(target.path) as found:
            entries = sorted(found, key=lambda entry: (not _is_folder(entry), entry.name.casefold()))
        folders = sum(_is_folder(entry) for entry in entries)
        text = f"{target.path}: {count(folders, 'folder')}, {count(len(entries) - folders, 'file')}"
        if not entries:
            return text
        lines = [_describe(entry) for entry in entries[:MOST_ENTRIES]]
        if len(entries) > MOST_ENTRIES:
            text += f"\nOnly the first {MOST_ENTRIES} are shown."
        return f"{text}\n{untrusted(f'names in {target.path}', '\n'.join(lines))}"

    @tool
    def find_files(name: str, folder: str = "", order: Literal["newest", "oldest", "largest"] = "newest") -> str:
        """Find files and folders by name, in a folder and everything below it. It looks at names, not at what is inside the files, and skips hidden and system folders. The first 50 matches are listed, with sizes and dates.

        Args:
            name: Part of the name, or a pattern with * and ?, such as "invoice" or "*.pdf". Use "*" for everything.
            folder: Where to look. Leave empty to look through the owner's whole home folder.
            order: Which matches come first. largest lists files only.
        """
        folder = folder.strip() or "~"
        target = resolve(folder, s.paths)
        not_blocked(judge_list(target, s.paths))
        must_be_folder(target)
        check_again(s, {folder: target})
        if not name.strip():
            raise ToolFailed("name is empty. Give a part of the name, or a pattern such as *.pdf.")
        search = _Search(name, target.path, s.token)
        found = search.run()
        if order == "largest":
            found = [match for match in found if match.size is not None]
        if found:
            first = heapq.nsmallest(MOST_FOUND, found, key=ORDERS[order])
            listed = untrusted("names of files", "\n".join(match.line() for match in first))
            text = f"Found {len(found)}, {order} first:\n{listed}"
        else:
            text = f'Nothing matches "{name}" in {target.path}.'
        if len(found) > MOST_FOUND:
            text += f"\nOnly the {order} {MOST_FOUND} are listed."
        if search.is_out_of_time:
            text += f"\nStopped looking after {SEARCH_SECONDS} seconds, so there may be more."
        return text

    @tool
    def read_file(path: str, start: int = 0) -> str | list:
        """Read a text, PDF, Word (.docx), Excel (.xlsx) or PowerPoint (.pptx) file, or look at a picture (.jpg, .png, .webp, .gif, .bmp or .tif). Long texts come in parts of 20,000 characters, and the result says how to get the next part. Tracked changes in a Word file stand in brackets, such as [inserted by Ann: 24 months].

        Args:
            path: The full path, or one that starts with Desktop, Documents, Downloads, Pictures, Music or Videos.
            start: The character to start from. Use 0 for the beginning.
        """
        target = allowed_to_read(s, "read_file", path)
        if target.path.suffix.lower() in PICTURES:
            with explaining(target.path):
                picture, (width, height) = read_picture(target.path, s.paths, s.token)
            return pictures.as_result(f"{target.path} (picture, {width} x {height}).", picture)
        with explaining(target.path):
            document = s.documents.read(target.path, s.paths, s.token)
        text = document.text
        if start < 0:
            raise ToolFailed("start must be 0 or more.")
        if start >= max(len(text), 1):
            raise ToolFailed(f"start is past the end of the file, which has {len(text)} characters.")
        end = min(start + PART, len(text))
        part = f"Showing characters {start} to {end}."
        if end < len(text):
            part += f" For the next part, call read_file with start={end}."
        length = f"{len(text)} characters"
        if not document.is_whole:
            length = f"the first {length}, the rest can't be read here"
        head = f"{target.path} ({document.kind}, {length})\n{part}"
        return f"{head}\n{untrusted(str(target.path), text[start:end])}"

    return [list_folder, find_files, read_file]


def allowed_to_read(s: Services, tool_name: str, path: str, goes_to: str = "is sent to Anthropic") -> Target:
    """The file, after the rules or the owner have said that Claude may see what is in it, or what goes_to says."""
    target = resolve(path, s.paths)
    ruling = not_blocked(judge_read(target, s.paths))
    must_exist(target)
    must_be_file(target)
    is_picture = target.path.suffix.lower() in PICTURES
    question = READ_PASSWORDS if ruling == MAY_HOLD_PASSWORDS else READ_OUTSIDE
    s.require(
        ruling,
        lambda level: make_card(
            tool=tool_name,
            level=level,
            title="Read this file?",
            rows=[
                ("File", shown(target.path, s.paths)),
                ("Why you're asked", ruling.reason),
                ("What happens", f"{'The picture' if is_picture else 'Its text'} {goes_to}."),
            ],
            yes="Yes, read it",
            spoken=question.en,
            spoken_hindi=question.hi,
        ),
    )
    check_again(s, {path: target})
    return target


def pictures_of_owner(s: Services, tool_name: str, paths: Iterable[str], *more: str) -> list[Inset]:
    """What is to go into a drawing or a document, after the rules or the owner have allowed it. more: see above."""
    insets = []
    for path in paths:
        target = allowed_to_read(s, tool_name, path, *more)
        if target.path.suffix.lower() not in PICTURES:
            raise ToolFailed(f"{target.path} isn't a picture.")
        with explaining(target.path):
            data, _ = read_picture(target.path, s.paths, s.token, stays_clear=True)
        insets.append(Inset(str(target.path), data, *pictures.size_of(data)))
    return insets


@dataclass(frozen=True, slots=True)
class _Match:
    """size is None for a folder."""

    path: str
    size: int | None
    changed: float

    def line(self) -> str:
        parts = [self.path, None if self.size is None else size_text(self.size), date_text(self.changed)]
        return "  ".join(part for part in parts if part)


ORDERS = {
    "newest": lambda match: -match.changed,
    "oldest": lambda match: match.changed,
    "largest": lambda match: -match.size,
}


class _Search:
    """Looks for names in a folder and below it, for a limited time."""

    def __init__(self, name: str, folder: Path, token: CancelToken) -> None:
        wanted = _plain(name.strip())
        self._pattern = wanted if re.search(r"[*?]", wanted) else f"*{_literally(wanted)}*"
        self._folder = folder
        self._token = token
        self.is_out_of_time = False

    def run(self) -> list[_Match]:
        until = time.monotonic() + SEARCH_SECONDS
        found, folders = [], deque([self._folder])
        while folders:
            for entry in self._entries(folders.popleft()):
                if time.monotonic() > until:
                    self.is_out_of_time = True
                    return found
                is_folder = entry.is_dir(follow_symlinks=False)
                if fnmatchcase(_plain(entry.name), self._pattern):
                    about = entry.stat(follow_symlinks=False)
                    found.append(_Match(entry.path, None if is_folder else about.st_size, about.st_mtime))
                if is_folder:
                    folders.append(Path(entry.path))
        return found

    def _entries(self, folder: Path) -> Iterator[os.DirEntry[str]]:
        self._token.check()
        try:
            with os.scandir(folder) as entries:
                yield from (entry for entry in entries if _is_searched(entry))
        except OSError:
            return


def _is_searched(entry: os.DirEntry[str]) -> bool:
    if entry.name.startswith(".") or entry.name.casefold() in NOT_SEARCHED:
        return False
    # Folders in OneDrive carry a mark like that of a link, so the marks alone would leave them out.
    if entry.is_junction() or entry.is_symlink():
        return False
    return not entry.stat(follow_symlinks=False).st_file_attributes & HIDDEN


def _plain(name: str) -> str:
    """Without capitals, and every letter written in one way. In a name, é or ढ़ can be one character or two, and nobody sees which."""
    return unicodedata.normalize("NFC", name).casefold()


def _literally(text: str) -> str:
    """Keeps square brackets in a name from being taken for a pattern."""
    return text.replace("[", "[[]")


def _is_folder(entry: os.DirEntry[str]) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False


def _describe(entry: os.DirEntry[str]) -> str:
    if _is_folder(entry):
        return f"Folder  {entry.name}"
    try:
        found = entry.stat()
    except OSError:
        return f"File  {entry.name}"
    return f"File  {entry.name}  {size_text(found.st_size)}  {date_text(found.st_mtime)}"
