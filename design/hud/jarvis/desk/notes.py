"""The notepad of the window: one page of plain text, kept in notes.txt."""

from __future__ import annotations

import codecs
import threading
import time
from collections.abc import Callable
from pathlib import Path

from jarvis.pc.base import PcProblem
from jarvis.store import plain_reason, read_bytes, write_bytes, write_text

LONGEST = 20_000
FULL = f"The notepad has room for {LONGEST:,} characters."
# What was on the page before somebody emptied it
BEFORE = "notes.before.txt"
# The same, while BEFORE holds a whole file of which the page only shows a part
EMPTIED = "notes.emptied.txt"
KEPT_WHOLE = f"The notepad can't show everything that is in its file. All of it is kept in {BEFORE}."
# So long it may take until the page has heard of a change.
A_MOMENT = 1.0


class Notepad:
    """Saves everything at once, and loses nothing: a file that can't be read isn't written to either, and what can't be
    saved stays here until it can.
    """

    def __init__(self, path: Path, tell: Callable[[str], None]) -> None:
        self._path = path
        self._tell = tell
        self._lock = threading.RLock()
        self._text = ""
        # None as long as nobody can say what is in it
        self._in_file: str | None = None
        # The lines that Jarvis has put there last, and when
        self._added = ""
        self._added_at = float("-inf")

    @property
    def is_waiting(self) -> bool:
        """Whether something couldn't be read or saved yet."""
        return self._text != self._in_file

    def read(self) -> str:
        """The newest text. Raises PcProblem while Windows doesn't let anybody read the file."""
        with self._lock:
            if self._in_file is None:
                self._in_file = self._load()
                # The owner may have written something before the file could be read.
                self._text = "\n".join(filter(None, (self._in_file, self._text)))
                self._save()
            return self._text

    def write(self, text: str) -> None:
        """All that the owner has typed. What Jarvis added meanwhile may not be in it yet, and stays all the same."""
        with self._lock:
            if self._added not in text and time.monotonic() - self._added_at < A_MOMENT:
                text = with_lines(text, self._added)
            self._text = text
            self.catch_up()

    def change(self, change: Callable[[str], str]) -> str:
        """For Jarvis: makes the new text out of the old one, and gives back the old one."""
        with self._lock:
            before = self.read()
            after = change(before)
            if len(after) > LONGEST:
                raise PcProblem(FULL)
            self._added = after[len(before) :].strip("\n") if after.startswith(before) else ""
            self._added_at = time.monotonic()
            self._text = after
            self._save()
            return before

    def catch_up(self) -> None:
        """Saves what isn't saved yet. If the file couldn't be read before, it is read first."""
        with self._lock:
            self.read()
            self._save()

    def _save(self) -> None:
        if self._text == self._in_file:
            return
        if self._in_file and not self._text.strip():
            name = EMPTIED if self._is_the_only_whole_copy() else BEFORE
            write_text(self._path.with_name(name), self._in_file)
        write_text(self._path, self._text)
        self._in_file = self._text

    def _is_the_only_whole_copy(self) -> bool:
        """Whether BEFORE holds more than the page can show. When nobody can tell, it may."""
        try:
            text, is_whole = _decoded(read_bytes(self._path.with_name(BEFORE)))
        except FileNotFoundError:
            return False
        except OSError:
            return True
        return len(text) > LONGEST or not is_whole

    def _load(self) -> str:
        try:
            data = read_bytes(self._path)
        except FileNotFoundError:
            return ""
        except OSError as error:
            reason = f"Your notes can't be read: {plain_reason(error)}. Jarvis tries again and leaves the file as it is."
            raise PcProblem(reason) from error
        text, is_whole = _decoded(data)
        if len(text) > LONGEST or not is_whole:
            write_bytes(self._path.with_name(BEFORE), data)
            self._tell(KEPT_WHOLE)
        return text[:LONGEST]


def with_lines(text: str, more: str) -> str:
    """With something more at the end that begins on a line of its own."""
    return f"{text}{'' if not text or text.endswith('\n') else '\n'}{more}"


def with_other_words(text: str, old: str, new: str) -> str:
    """With new in the place of old, which has to be there. A line of which nothing is left goes altogether."""
    start = text.index(old)
    end = start + len(old)
    is_whole = (start == 0 or text[start - 1] == "\n") and (end == len(text) or text[end] == "\n")
    if is_whole and not new:
        start, end = (start, end + 1) if end < len(text) else (max(0, start - 1), end)
    return text[:start] + new + text[end:]


def _decoded(data: bytes) -> tuple[str, bool]:
    """The text, and whether that is really all of it. The owner may have changed the file with another program."""
    is_wide = data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    try:
        text, is_whole = data.decode("utf-16" if is_wide else "utf-8-sig"), True
    except UnicodeDecodeError:
        text, is_whole = data.decode("cp1252", "replace"), False
    return text.replace("\r\n", "\n").replace("\0", ""), is_whole
