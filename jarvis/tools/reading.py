"""Getting out of a file what Claude can read: its text, whatever kind of document it is, or its picture."""

from __future__ import annotations

import codecs
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from jarvis import pictures
from jarvis.errors import ToolFailed
from jarvis.pc.child import child_environment, run_child, work_folder
from jarvis.tools import extract

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path
    from types import ModuleType

    from jarvis.cancel import CancelToken
    from jarvis.paths import Paths

LARGEST_FILE = 50 * 1024**2
LOOKED_AT = 4096
# What a process of its own may use for one file, see extract.py.
MOST_SECONDS = 60
MOST_MEMORY = 1024**3

PICTURES = frozenset(".jpg .jpeg .png .webp .gif .bmp .tif .tiff".split())
DOCUMENTS = {
    ".pdf": "PDF",
    ".docx": "Word",
    ".docm": "Word",
    ".dotx": "Word",
    ".xlsx": "Excel",
    ".xlsm": "Excel",
    ".pptx": "PowerPoint",
}

NOT_TEXT = "This kind of file can't be read as text."
NOT_A_PICTURE = "This file can't be read as a picture."
PROTECTED = (
    "This file is protected with a password. Use open_file, so that the owner can type it there, and don't ask for it."
)
A_SCAN = "This PDF has no text in it. It is probably a scan."
TOO_MUCH = "This file takes too much time or memory to read here."

# What an Office file starts with when it is protected: it is wrapped in the format that Office had before.
OLD_OFFICE = b"\xd0\xcf\x11\xe0"
MARKS = (
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)


@dataclass(frozen=True, slots=True)
class Document:
    """is_whole is False when only the first part could be read."""

    kind: str
    text: str
    is_whole: bool = True


class Documents:
    """Reads files, and remembers the last document, so that its next part comes at once."""

    def __init__(self) -> None:
        self._last: tuple[tuple[Path, int, int], Document] | None = None

    def read(self, path: Path, paths: Paths, token: CancelToken) -> Document:
        """Returns as much of a file as can be read. Raises ToolFailed, or OSError when Windows refuses."""
        _check_size(path)
        kind = DOCUMENTS.get(path.suffix.lower())
        if not kind:
            return Document("text", read_plain(path)[1])
        now = path.stat()
        seen = (path, now.st_size, now.st_mtime_ns)
        if not self._last or self._last[0] != seen:
            self._last = None
            self._last = seen, _read_document(path, kind, paths, token)
        return self._last[1]


def read_picture(
    path: Path, paths: Paths, token: CancelToken, stays_clear: bool = False
) -> tuple[bytes, tuple[int, int]]:
    """Returns a JPEG that Claude can look at, and the size of the picture in the file. Raises as Documents.read().

    stays_clear: a picture that one can look through in places comes as a PNG that is still like that, and so does one
    that is drawn, such as a logo or a screenshot, because a JPEG blurs its edges.
    """
    _check_size(path)
    with _taken_apart(path, pictures, paths, token, *(("clear",) if stays_clear else ())) as folder:
        ended = _content(folder / pictures.ENDED)
        if ended == pictures.DAMAGED:
            raise ToolFailed(NOT_A_PICTURE)
        if not ended:
            raise ToolFailed(TOO_MUCH)
        width, height = map(int, ended.split())
        return (folder / pictures.PICTURE).read_bytes(), (width, height)


def read_plain(path: Path) -> tuple[bytes, str, str]:
    """What a plain text file holds, as it is and as text, and the encoding that anything added has to have."""
    _check_size(path)
    data = path.read_bytes()
    for mark, encoding in MARKS:
        if data.startswith(mark):
            return data, data[len(mark) :].decode(encoding, "replace"), encoding
    if b"\0" in data[:LOOKED_AT]:
        raise ToolFailed(NOT_TEXT)
    try:
        return data, data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data, data.decode("cp1252", "replace"), "cp1252"


def _read_document(path: Path, kind: str, paths: Paths, token: CancelToken) -> Document:
    with open(path, "rb") as file:
        if file.read(len(OLD_OFFICE)) == OLD_OFFICE:
            raise ToolFailed(PROTECTED)
    with _taken_apart(path, extract, paths, token) as folder:
        text, ended = (_content(folder / name) for name in (extract.TEXT, extract.ENDED))
    if ended in (extract.PROTECTED, extract.SCAN):
        raise ToolFailed(PROTECTED if ended == extract.PROTECTED else A_SCAN)
    if not text and ended != extract.WHOLE:
        raise ToolFailed(NOT_TEXT if ended == extract.DAMAGED else TOO_MUCH)
    return Document(kind, text, ended == extract.WHOLE)


@contextmanager
def _taken_apart(
    path: Path, script: ModuleType, paths: Paths, token: CancelToken, *more: str
) -> Iterator[Path]:
    """Runs a module on a file in a process of its own, and gives the folder with what came out of it."""
    with work_folder(paths) as folder:
        args = [str(paths.python), "-I", "-X", "utf8", script.__file__, str(path), str(folder), *more]
        environment = child_environment(paths, dry_run=False)
        run_child(args, folder, environment, MOST_SECONDS, token, leaves_nothing=True, memory=MOST_MEMORY)
        yield folder


def _check_size(path: Path) -> None:
    if path.stat().st_size > LARGEST_FILE:
        raise ToolFailed("This file is larger than 50 MB, which is too large to read here.")


def _content(file: Path) -> str:
    """Empty if the process never came to it. If it was ended while it wrote, the last letter may be cut in half."""
    return file.read_bytes().decode("utf-8", "ignore").rstrip("\n") if file.exists() else ""
