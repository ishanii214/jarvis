"""The page of a drawing: how it stands in Claude's answer, how it is changed, and what the browser gets of it."""

from __future__ import annotations

import html
import re
from typing import TYPE_CHECKING

from jarvis.sites.edits import SWAP, swapped

if TYPE_CHECKING:
    from collections.abc import Sequence

    from jarvis.drawing.sizes import Size
    from jarvis.insets import Inset

PAGE = re.compile(r"<!doctype html.*</html\s*>", re.IGNORECASE | re.DOTALL)
CANT = re.compile(r"\A\W*CAN['’]?T\W*:\W*(.+)", re.IGNORECASE | re.DOTALL)
ABOUT = re.compile(r"""<meta\s+name=["']description["']\s+content=(["'])(.*?)\1""", re.IGNORECASE | re.DOTALL)
# Where one of the owner's pictures stands: in an address of HTML, SVG or CSS.
PICTURE = re.compile(r"""(?<=["'(])picture-(\d{1,2})(?=["')])""")
LONGEST_ABOUT, LONGEST_REASON = 300, 300

# The page is Claude's, but its words may come from anywhere. So it can't run, load or open anything.
CLOSED = "default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'"
BEGINNING = """<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{closed}">
<style>
{faces}
@page {{ margin: 0; }}
html {{ width: {width}px !important; height: {height}px !important; overflow: hidden !important; {ground} }}
body {{ margin: 0; }}
* {{ animation: none !important; transition: none !important; }}
</style>
"""


def page_in(answer: str) -> str:
    """The page in an answer, or nothing if there is none or its end is missing."""
    found = PAGE.search(answer)
    return found[0] if found else ""


def reason_in(answer: str) -> str:
    """Why Claude doesn't draw it, if that is the answer."""
    found = CANT.search(answer)
    return " ".join(found[1].split())[:LONGEST_REASON] if found and not page_in(answer) else ""


def about(page: str) -> str:
    """What can be seen, in the words of the page."""
    found = ABOUT.search(page)
    return " ".join(html.unescape(found[2]).split())[:LONGEST_ABOUT] if found else ""


def changed(page: str, answer: str) -> tuple[str, list[str]]:
    """The page with the changes of an answer, and the beginnings of those that didn't fit."""
    if whole := page_in(answer):
        return whole, []
    failed = []
    for old, new in SWAP.findall(answer):
        now = swapped(page, old.rstrip("\n"), new.rstrip("\n")) if old.strip() else None
        if now is None:
            failed.append(" ".join(old.split())[:80])
        else:
            page = now
    return page, failed


# A page that goes on to another one by itself. Without a network, the browser's own page about an error would come.
LEAVES = re.compile(r"""\bhttp-equiv(?=\s*=\s*["']?\s*refresh\b)""", re.IGNORECASE)


def framed(page: str, size: Size, faces: str, insets: Sequence[Inset]) -> str:
    """The page as the browser gets it: with its typefaces and pictures in it, and closed to everything else."""

    def address(name: re.Match[str]) -> str:
        number = int(name[1])
        return insets[number - 1].address if 0 < number <= len(insets) else name[0]

    beginning = BEGINNING.format(
        closed=CLOSED, faces=faces, width=size.width, height=size.height,
        ground="" if size.is_clear else "background: #fff;",
    )
    page = LEAVES.sub("data-was", PICTURE.sub(address, page))
    place = re.search(r"<head\b[^>]*>", page, re.IGNORECASE)
    if place:
        return f"{page[: place.end()]}\n{beginning}{page[place.end() :]}"
    place = re.search(r"<html\b[^>]*>", page, re.IGNORECASE) or re.search(r"<!doctype[^>]*>", page, re.IGNORECASE)
    end = place.end() if place else 0
    return f"{page[:end]}\n<head>\n{beginning}</head>{page[end:]}"
