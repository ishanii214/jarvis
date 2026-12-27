"""Gets the text out of a PDF, Word, Excel or PowerPoint file. Runs as a script of its own, never inside Jarvis.

These files are packed, and their libraries believe what stands in them. So a small one from a stranger can fill the
memory of the PC or keep a thread busy for hours. Here that costs no more than this process (see reading.py).

    python -I -X utf8 extract.py {the file} {an empty folder}

What has been read goes into the file "text" at once, so it counts however this process ends. How it went stands in the
file "ended". Where that is missing, the process was ended in the middle.
"""

from __future__ import annotations

import posixpath
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import repeat, zip_longest
from pathlib import Path
from typing import IO, Any, NamedTuple
from xml.parsers import expat
from zipfile import ZipFile

TEXT, ENDED = "text", "ended"
WHOLE, TOO_LONG, PROTECTED, SCAN, DAMAGED = "whole", "too long", "protected", "scan", "damaged"

MOST_CHARACTERS = 2_000_000
PIECE = 64 * 1024
MEGABYTE = 1024**2

LARGEST_PAGE = 5 * MEGABYTE
PAGE_TOO_LARGE = "[This page holds {n} MB, which is too large to read here.]"
PAGE_DAMAGED = "[This page can't be read.]"
# The fields of a form can stand in groups, one within the other. In a damaged file they may go round in circles.
MOST_GROUPS = 20
# What a link says is on the page already, and what a popup says is the text of a comment that is there as well.
NOT_ADDED = frozenset({"/Link", "/Popup"})

# The parts of Word's and PowerPoint's XML that matter, by their names without the prefix.
NUMBERED = frozenset({"footnote", "endnote", "comment"})
OPENED = frozenset({"p", "tr", "tc"}) | NUMBERED
WORDS = frozenset({"t", "delText"})
# What Word has tracked. The old words and the new ones both stand in the file, so the text says which is which.
TRACKED = {"ins": "inserted", "del": "deleted", "moveFrom": "moved away", "moveTo": "moved here"}
SIGNS = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"}
# Fallback repeats a text box for old programs. What ends in PrChange is how something looked before. tabs and tabLst
# only say where tab stops are.
LEFT_OUT = frozenset({"Fallback", "pPrChange", "tcPrChange", "tabs", "tabLst"})
# Word has no more than 63 columns.
MOST_COVERED = 62

# In the sheet of an Excel file, a formula up to the end of its cell, and the result that should stand behind it.
FORMULA = re.compile(rb"<(?:\w+:)?f[ />].*?</(?:\w+:)?c>", re.DOTALL)
RESULT = re.compile(rb"<(?:\w+:)?v>[^<]")


class _Unreadable(Exception):
    """This file has no text for anybody, and the reason is no damage."""

    def __init__(self, how: str) -> None:
        super().__init__(how)
        self.how = how


def main(source: Path, folder: Path) -> None:
    with open(folder / TEXT, "wb", buffering=0) as out:
        try:
            how = _write(READERS[source.suffix.lower()](source), out)
        except _Unreadable as reason:
            how = reason.how
        except MemoryError:
            return
        except Exception:
            # The libraries raise almost anything for a damaged file.
            how = DAMAGED
    (folder / ENDED).write_text(how, encoding="utf-8")


def _write(lines: Iterable[str], out: IO[bytes]) -> str:
    left, was_empty = MOST_CHARACTERS, True
    for line in lines:
        is_empty = not line.strip()
        # Of several empty lines one is enough. A sheet can have a million of them.
        if is_empty and was_empty:
            continue
        was_empty = is_empty
        # A PDF can hold half an emoji, which UTF-8 has no bytes for.
        out.write(f"{line}\n"[:left].encode("utf-8", "replace"))
        left -= len(line) + 1
        if left <= 0:
            return TOO_LONG
    return WHOLE


# PDF


def _read_pdf(path: Path) -> Iterator[str]:
    from pypdf import PdfReader
    from pypdf.errors import DependencyError

    reader = PdfReader(path)
    if reader.is_encrypted:
        try:
            is_open = reader.decrypt("")
        except DependencyError:
            is_open = False
        if not is_open:
            raise _Unreadable(PROTECTED)
    fields: set[str] = set()
    is_scan = True
    for number, page in enumerate(reader.pages, start=1):
        text = "\n".join(filter(None, [_text_of_page(page), *_added(page, fields)]))
        is_scan = is_scan and not text
        yield f"[page {number}]\n{text}"
    if is_scan:
        raise _Unreadable(SCAN)


def _text_of_page(page: Any) -> str:
    with _up_to_damage():
        content = page.get_contents()
        # An empty one is None. A full one counts as false all the same.
        size = 0 if content is None else len(content.get_data())
        if size > LARGEST_PAGE:
            return PAGE_TOO_LARGE.format(n=round(size / MEGABYTE))
        return page.extract_text().strip()
    return PAGE_DAMAGED


def _added(page: Any, fields: set[str]) -> list[str]:
    """What people have added to a page: fields they have filled in, text they have typed onto it, and comments."""
    lines = []
    with _up_to_damage():
        for entry in page.annotations or ():
            with _up_to_damage():
                lines.append(_in_words(entry.get_object(), fields))
    return lines


def _in_words(about: Any, fields: set[str]) -> str:
    """Empty if there is nothing to say.

    fields: the names of those that have been there already, because a choice has a box for each of its answers.
    """
    kind = about["/Subtype"]
    if kind == "/Widget":
        name, value = _field(about)
        if not value or name in fields:
            return ""
        fields.add(name)
        return f"[field {name}] {value}"
    text = "" if kind in NOT_ADDED else _tidy(about["/Contents"])
    return text and f"[{'text box' if kind == '/FreeText' else 'comment'}] {text}"


def _field(about: Any) -> tuple[str, str]:
    """Name and value. Each may stand in a group that the field is in, and the name is made of all of theirs."""
    names, found = [], {}
    for _ in range(MOST_GROUPS):
        if "/T" in about:
            names.insert(0, str(about["/T"]))
        found = {key: about[key] for key in ("/FT", "/V") if key in about} | found
        if "/Parent" not in about:
            break
        about = about["/Parent"]
    return ".".join(names), _filled_in(found.get("/FT"), found.get("/V"))


def _filled_in(kind: Any, value: Any) -> str:
    from pypdf.generic import NameObject

    if isinstance(value, NameObject):
        # Of a box that is ticked. The name is the choice, and mostly "Yes".
        return "" if value == "/Off" else value[1:]
    if isinstance(value, list):
        return ", ".join(_tidy(one.get_object()) for one in value)
    return "signed" if kind == "/Sig" and value else _tidy(value)


def _tidy(text: Any) -> str:
    """Empty if it is no text. The lines of a PDF often end with nothing but a carriage return."""
    return "\n".join(str(text).strip().splitlines()) if isinstance(text, (str, int, float)) else ""


@contextmanager
def _up_to_damage() -> Iterator[None]:
    """Something damaged shouldn't cost what comes behind it. The library raises almost anything there."""
    try:
        yield
    except MemoryError:
        raise
    except Exception:
        pass


# Word and PowerPoint


class _Link(NamedTuple):
    """kind is what the other part is for the first one, such as "header"."""

    id: str
    kind: str
    part: str


class _Package:
    """An Office file: parts in a zip, which lead to one another."""

    def __init__(self, path: Path) -> None:
        self._zip = ZipFile(path)
        self._parts = frozenset(self._zip.namelist())
        self.main = next((link.part for link in self.links("") if link.kind == "officeDocument"), "")

    def open(self, part: str) -> IO[bytes]:
        return self._zip.open(part)

    def links(self, part: str) -> list[_Link]:
        """Where a part leads to within the file. "" stands for the file itself."""
        folder, name = posixpath.split(part)
        list_of_links = posixpath.join(folder, "_rels", f"{name}.rels")
        if list_of_links not in self._parts:
            return []
        links = []
        for tag, about in _elements(self.open(list_of_links)):
            if tag == "Relationship" and about.get("TargetMode") != "External":
                target = posixpath.normpath(posixpath.join("/", folder, about["Target"])).lstrip("/")
                if target in self._parts:
                    links.append(_Link(about["Id"], about["Type"].rpartition("/")[2], target))
        return links


def _read_word(path: Path) -> Iterator[str]:
    package = _Package(path)
    links = package.links(package.main)
    marks = _Marks()
    yield from _around(package, links, "header")
    yield from _lines(package.open(package.main), marks)
    yield from _around(package, links, "footer")
    for kind in ("footnotes", "endnotes", "comments"):
        for link in links:
            if link.kind == kind:
                yield from _lines(package.open(link.part), marks)


def _around(package: _Package, links: list[_Link], kind: str) -> Iterator[str]:
    """What stands above or below the pages. The first page and the even ones often have the same as the others."""
    known = {""}
    for link in links:
        if link.kind == kind:
            text = _in_one_line(_lines(package.open(link.part), _Marks()))
            if text not in known:
                known.add(text)
                yield f"[{kind}] {text}"


def _read_powerpoint(path: Path) -> Iterator[str]:
    package = _Package(path)
    parts = {link.id: link.part for link in package.links(package.main)}
    # "id" is a number of the slide's own. The one with a prefix, such as "r:id", leads to its part.
    order = [
        value
        for tag, about in _elements(package.open(package.main))
        for name, value in about.items()
        if tag == "sldId" and name.endswith(":id")
    ]
    for number, link_id in enumerate(order, start=1):
        slide = parts[link_id]
        yield f"[slide {number}]"
        yield from _lines(package.open(slide), _Marks())
        for link in package.links(slide):
            if link.kind == "notesSlide" and (text := "\n".join(_lines(package.open(link.part), _Marks())).strip()):
                yield f"[notes] {text}"


def _elements(part: IO[bytes]) -> list[tuple[str, dict[str, str]]]:
    """Name and attributes of everything in a small part."""
    found: list[tuple[str, dict[str, str]]] = []
    parser = _parser()
    parser.StartElementHandler = lambda tag, about: found.append((_plain(tag), about))
    parser.ParseFile(part)
    return found


class _Marks:
    """Numbers the notes and the comments, in the order in which the text leads to them."""

    def __init__(self) -> None:
        self._known: dict[tuple[str, str], str] = {}
        self._counts: Counter[str] = Counter()

    def of(self, kind: str, about: dict[str, str]) -> str:
        """The same in the text as in front of the note itself. Footnotes and endnotes are counted as one."""
        key = kind, _value(about, "id")
        if key not in self._known:
            word = "comment" if kind == "comment" else "note"
            self._counts[word] += 1
            self._known[key] = f"[{word} {self._counts[word]}]"
        return self._known[key]


def _lines(part: IO[bytes], marks: _Marks) -> Iterator[str]:
    """The text of a part: a line for each paragraph and for each row of a table."""
    walk, parser = _Walk(marks), _parser()
    parser.StartElementHandler, parser.EndElementHandler = walk.begin, walk.end
    parser.CharacterDataHandler = walk.text
    while piece := part.read(PIECE):
        parser.Parse(piece)
        lines, walk.lines = walk.lines, []
        yield from lines
    parser.Parse(b"", True)
    yield from walk.lines


def _parser() -> Any:
    """Python's own XML reader keeps nothing of what it has read, so even the longest part needs no memory."""
    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = _refuse
    return parser


def _refuse(*declaration: object) -> None:
    raise ValueError("Office files declare no names of their own, and such a name could stand for any file on this PC")


@dataclass(slots=True)
class _Open:
    """A paragraph, row, cell or note that hasn't ended yet.

    lines: what has ended within it. Those of a row are its cells, and those of a paragraph stand in a box beside it.
    change: the tracked change that the last words belong to. Its bracket is still open.
    is_shown: False for a cell that goes on from the one above it, and for the line that Word draws above the notes.
    """

    words: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)
    mark: str = ""
    change: str = ""
    covered: int = 0
    is_shown: bool = True


class _Walk:
    """Takes the events of a part, and puts together what belongs into one line."""

    def __init__(self, marks: _Marks) -> None:
        self.lines: list[str] = []
        self._marks = marks
        self._open: list[_Open] = []
        self._changes: list[str] = []
        self._left_out = 0
        self._is_text = False

    def begin(self, tag: str, about: dict[str, str]) -> None:
        name = _plain(tag)
        if self._left_out or name in LEFT_OUT or (name == "fld" and about.get("type") == "slidenum"):
            self._left_out += 1
        elif name in TRACKED:
            author = _value(about, "author")
            self._changes.append(TRACKED[name] + (f" by {author}" if author else ""))
        elif name in OPENED:
            self._open.append(self._begin_note(name, about) if name in NUMBERED else _Open())
        elif self._open:
            self._add(name, about, self._open[-1])

    def text(self, text: str) -> None:
        if self._is_text and self._open and not self._left_out:
            self._say(text, self._open[-1])

    def end(self, tag: str) -> None:
        name = _plain(tag)
        if self._left_out:
            self._left_out -= 1
        elif name in TRACKED:
            self._changes.pop()
        elif name in WORDS:
            self._is_text = False
        elif name in OPENED:
            done = self._open.pop()
            (self._open[-1].lines if self._open else self.lines).extend(_finished(name, done))

    def _say(self, text: str, here: _Open) -> None:
        """Word cuts a change into many pieces. Those that follow each other share a pair of brackets."""
        change = ", ".join(self._changes)
        if change != here.change:
            here.words.append(("]" if here.change else "") + (f"[{change}: " if change else ""))
            here.change = change
        here.words.append(text)

    def _add(self, name: str, about: dict[str, str], here: _Open) -> None:
        if name in WORDS:
            self._is_text = True
        elif name in SIGNS:
            self._say(SIGNS[name], here)
        elif name == "numId":
            here.mark = "" if _value(about) == "0" else "- "
        elif name == "gridSpan":
            here.covered = min(int(_value(about)) - 1, MOST_COVERED)
        elif name == "vMerge":
            here.is_shown = _value(about) == "restart"
        elif name.removesuffix("Reference") in NUMBERED:
            self._say(self._marks.of(name.removesuffix("Reference"), about), here)

    def _begin_note(self, name: str, about: dict[str, str]) -> _Open:
        # Only the line above the notes has a type.
        if _value(about, "type"):
            return _Open(is_shown=False)
        author = _value(about, "author")
        return _Open(mark=f"{self._marks.of(name, about)} {f'{author}: ' if author else ''}")


def _finished(name: str, done: _Open) -> list[str]:
    if name == "p":
        return [done.mark + "".join(done.words) + ("]" if done.change else ""), *done.lines]
    if name == "tr":
        return ["\t".join(done.lines).rstrip("\t")]
    text = _in_one_line(done.lines) if done.is_shown else ""
    if name == "tc":
        return [text, *repeat("", done.covered)]
    return [done.mark + text] if text else []


def _in_one_line(lines: Iterable[str]) -> str:
    return " ".join(" ".join(lines).split())


def _value(about: dict[str, str], name: str = "val") -> str:
    return next((value for key, value in about.items() if _plain(key) == name), "")


def _plain(name: str) -> str:
    """Without the prefix, which every program can choose for itself."""
    return name.rpartition(":")[2]


# Excel


def _read_excel(path: Path) -> Iterator[str]:
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True, data_only=True)
    # openpyxl gives either results or formulas. Reading the file twice takes twice as long, so only when it has to be.
    formulas = load_workbook(path, read_only=True) if _lacks_results(path) else None
    for sheet in book.worksheets:
        yield f"## {sheet.title}"
        written = _rows(formulas[sheet.title], values_only=True) if formulas else repeat(())
        for cells, values in zip(_rows(sheet), written):
            yield "\t".join(_cell_text(*pair) for pair in zip_longest(cells, values)).rstrip("\t")


def _rows(sheet: Any, **how: bool) -> Iterator[tuple[Any, ...]]:
    # Some programs write a wrong size into the file, and whatever lies outside of it would be left out.
    sheet.reset_dimensions()
    return sheet.iter_rows(**how)


def _lacks_results(path: Path) -> bool:
    """Whether some formula has no result behind it, because a program other than Excel wrote the file."""
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.startswith("xl/worksheets/"):
                continue
            with archive.open(name) as sheet:
                rest = b""
                while part := sheet.read(MEGABYTE):
                    rest += part
                    if any(not RESULT.search(cell) for cell in FORMULA.findall(rest)):
                        return True
                    # The last cell may go on in the next part.
                    rest = rest[max(rest.rfind(b"c>"), 0) :]
    return False


def _cell_text(cell: Any, written: Any) -> str:
    if cell.value is not None:
        return str(cell.value)
    # A formula for several cells at once comes as an object.
    formula = getattr(written, "text", written)
    # Excel marks a result that is an empty text with "str".
    if isinstance(formula, str) and formula.startswith("=") and cell.data_type != "str":
        return f"[{formula}, not worked out yet]"
    return ""


READERS: dict[str, Callable[[Path], Iterator[str]]] = {
    ".pdf": _read_pdf,
    ".docx": _read_word,
    ".docm": _read_word,
    ".dotx": _read_word,
    ".xlsx": _read_excel,
    ".xlsm": _read_excel,
    ".pptx": _read_powerpoint,
}

if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
