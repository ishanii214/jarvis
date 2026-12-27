"""The typefaces of a drawing. They are the free ones of the websites, and go into the page itself."""

from __future__ import annotations

import base64
import re
from typing import TYPE_CHECKING

from jarvis.sites import fonts

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from jarvis.sites.fonts import Family, FontFile

# Where a page names its typefaces: in CSS, there also in a variable, and as an attribute of SVG.
NAMED = re.compile(
    r"""(?:\bfont(?:-family)?|--[\w-]+)\s*[:=]\s*("[^"]*"|'[^']*'|[^;}<>]*)[^;}<>]*""", re.IGNORECASE
)
DEVANAGARI = re.compile(r"[\u0900-\u097f]")
WEIGHTS = (400, 700, 900)


def families_in(page: str) -> list[Family]:
    """The typefaces of the list that a page asks for."""
    named = " ".join(found[0] for found in NAMED.finditer(page)).lower()
    return [family for family in fonts.BY_ID.values() if re.search(rf"\b{re.escape(family.name.lower())}\b", named)]


def faces_for(page: str, kept: Path, load: Callable[[str], bytes]) -> tuple[str, list[str]]:
    """The rules that bring its typefaces into a page, and the names of those that couldn't be fetched. kept: where the
    files stay."""
    families = families_in(page)
    parts = ("latin", "latin-ext", *(("devanagari",) if DEVANAGARI.search(page) else ()))
    there = fonts.fetch(fonts.files_for(families, WEIGHTS, parts), kept, kept, load)
    names = {file.family.name for file in there}
    return "\n".join(_face(file, kept) for file in there), [one.name for one in families if one.name not in names]


def _face(file: FontFile, kept: Path) -> str:
    data = base64.b64encode((kept / file.name).read_bytes()).decode()
    return (
        f'@font-face {{ font-family: "{file.family.name}"; font-weight: {file.weight}; '
        f'src: url("data:font/woff2;base64,{data}") format("woff2"); unicode-range: {fonts.RANGES[file.part]}; }}'
    )
