"""Reading simple markdown, so that Jarvis can make real documents out of what Claude writes.

It knows what Claude uses: headings, paragraphs, lists, tables, quotes, code, lines across, pictures, and inside a line
bold, italic, code and links. Everything else stays the text it is.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Literal

# A chart is made out of a table and the line below it, see office.py.
Kind = Literal["heading", "text", "item", "table", "quote", "code", "line", "chart", "pictures"]

HEADING = re.compile(r" {0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
ITEM = re.compile(r"(\s*)(?:[-*+]|(\d{1,9})[.)])\s+(.*)$")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
ACROSS = re.compile(r" {0,3}([-*_])(?:\s*\1){2,}\s*$")
RULE_OF_TABLE = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
# Windows puts numbers into brackets, as in photo (1).jpg, and never has a quotation mark in a name.
PICTURE = re.compile(
    r"!\[((?:[^\[\]]|\[[^\[\]]*+\])*+)\]"
    r"\(\s*+(<[^<>]++>|(?:[^()<>\"]|\([^()]*+\))++)\s*+(?:\"([^\"]*+)\"\s*+)?\)"
)
ONLY_PICTURES = re.compile(rf"\s*(?:(?:[-*+]|\d{{1,9}}[.)])\s+)?(?:{PICTURE.pattern}\s*+)++$")
SIZES = ("small", "large")
DEEPEST_ITEM = 2
SPACES_PER_LEVEL = 2

# In this order: what stands in code is nothing but text, and two stars go before one. An underscore inside a word, as in a
# file name, belongs to the word.
INLINE = re.compile(
    r"\\(?P<plain>[\\`*_\[\]#|])"
    r"|`(?P<code>[^`]+)`"
    r"|\[(?P<name>[^\[\]]+)\]\((?P<address>https?://[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)\)"
    r"|\*\*(?P<bold>(?=\S).+?(?<=\S))\*\*(?!\*)"
    r"|(?<!\w)__(?P<bold2>(?=\S).+?(?<=\S))__(?!\w)"
    r"|\*(?P<italic>(?=\S)[^*]+?(?<=\S))\*"
    r"|(?<!\w)_(?P<italic2>(?=\S)[^_]+?(?<=\S))_(?!\w)"
)


@dataclass(frozen=True)
class Piece:
    """A stretch of a line that looks the same from its beginning to its end."""

    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False
    address: str = ""


@dataclass(frozen=True)
class Picture:
    """path: as it was written. caption: what is to stand below it, or nothing. size: small, large, or neither."""

    path: str
    caption: str = ""
    size: str = ""


@dataclass(frozen=True)
class Block:
    """level: of a heading from 1 to 6, of an item from 0. number: of an item in a numbered list, otherwise 0. pictures:
    those of one line, which stand beside each other."""

    kind: Kind
    text: str = ""
    level: int = 0
    number: int = 0
    rows: tuple[tuple[str, ...], ...] = field(default=())
    pictures: tuple[Picture, ...] = ()


def blocks_of(text: str) -> list[Block]:
    return list(_read(text.replace("\r\n", "\n").replace("\r", "\n").split("\n")))


def pieces_of(line: str, bold: bool = False, italic: bool = False) -> list[Piece]:
    pieces: list[Piece] = []
    end = 0

    def add(text: str) -> None:
        if text:
            pieces.append(Piece(text, bold, italic))

    for found in INLINE.finditer(line):
        add(line[end : found.start()])
        end = found.end()
        if found["plain"]:
            add(found["plain"])
        elif found["code"]:
            pieces.append(Piece(found["code"], bold, italic, code=True))
        elif found["name"]:
            pieces.append(Piece(plain_text(found["name"]), bold, italic, address=found["address"]))
        elif strong := found["bold"] or found["bold2"]:
            pieces += pieces_of(strong, True, italic)
        else:
            pieces += pieces_of(found["italic"] or found["italic2"], bold, True)
    add(line[end:])
    return pieces


def plain_text(line: str) -> str:
    """The words alone, for places that can't show anything else, such as the name of a sheet."""
    return "".join(piece.text for piece in pieces_of(line))


def _read(lines: list[str]) -> Iterator[Block]:
    at = 0
    while at < len(lines):
        line = lines[at]
        if not line.strip():
            at += 1
        elif fence := FENCE.match(line):
            end = at + 1
            while end < len(lines) and not _ends_code(lines[end], fence[1]):
                end += 1
            yield Block("code", "\n".join(lines[at + 1 : end]))
            at = end + 1
        elif heading := HEADING.match(line):
            yield Block("heading", heading[2], level=len(heading[1]))
            at += 1
        elif ACROSS.match(line):
            yield Block("line")
            at += 1
        elif ONLY_PICTURES.match(line):
            yield Block("pictures", pictures=tuple(_picture(*found) for found in PICTURE.findall(line)))
            at += 1
        elif _is_table(lines, at):
            end = at + 2
            while end < len(lines) and "|" in lines[end]:
                end += 1
            yield Block("table", rows=_even([_cells(row) for row in (line, *lines[at + 2 : end])]))
            at = end
        elif line.lstrip().startswith(">"):
            end = at
            while end < len(lines) and lines[end].lstrip().startswith(">"):
                end += 1
            yield Block("quote", " ".join(row.lstrip()[1:].strip() for row in lines[at:end]).strip())
            at = end
        elif item := ITEM.match(line):
            end = _end_of_text(lines, at + 1)
            level = min(DEEPEST_ITEM, len(item[1].expandtabs(4)) // SPACES_PER_LEVEL)
            words = " ".join([item[3], *(row.strip() for row in lines[at + 1 : end])])
            yield Block("item", words.strip(), level=level, number=int(item[2] or 0))
            at = end
        else:
            end = _end_of_text(lines, at + 1)
            yield Block("text", " ".join(row.strip() for row in lines[at:end]))
            at = end


def _picture(caption: str, path: str, size: str) -> Picture:
    size = size.strip().lower()
    return Picture(path.strip().strip("<>").strip(), plain_text(caption).strip(), size if size in SIZES else "")


def _end_of_text(lines: list[str], at: int) -> int:
    """Where something else begins than the next line of the same paragraph."""
    while at < len(lines) and lines[at].strip() and not _begins_something(lines, at):
        at += 1
    return at


def _begins_something(lines: list[str], at: int) -> bool:
    line = lines[at]
    starts = (FENCE, HEADING, ACROSS, ITEM, ONLY_PICTURES)
    return line.lstrip().startswith(">") or any(start.match(line) for start in starts) or _is_table(lines, at)


def _ends_code(line: str, mark: str) -> bool:
    return line.strip().startswith(mark) and not line.strip().strip(mark[0])


def _is_table(lines: list[str], at: int) -> bool:
    has_rule = at + 1 < len(lines) and "-" in lines[at + 1] and RULE_OF_TABLE.match(lines[at + 1]) is not None
    return "|" in lines[at] and has_rule and len(_cells(lines[at])) == len(_cells(lines[at + 1]))


def _cells(line: str) -> tuple[str, ...]:
    inside = line.strip().removeprefix("|")
    if inside.endswith("|") and not inside.endswith("\\|"):
        inside = inside[:-1]
    return tuple(cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", inside))


def _even(rows: list[tuple[str, ...]]) -> tuple[tuple[str, ...], ...]:
    """Every row as long as the first one."""
    width = len(rows[0])
    return tuple((*row[:width], *[""] * (width - len(row))) for row in rows)
