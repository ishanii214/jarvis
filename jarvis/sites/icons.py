"""The icons that a site can use: the whole Lucide set, and the signs of a few well-known services."""

from __future__ import annotations

import gzip
import json
import re
from collections.abc import Iterable
from difflib import get_close_matches
from functools import cache
from pathlib import Path

SET = Path(__file__).parent / "base" / "icons.json.gz"

# Lucide has no signs of companies any more. These are from Feather (MIT), which it grew out of.
SERVICES = {
    "instagram": "<rect x='2' y='2' width='20' height='20' rx='5'/><path d='M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 "
    "11.37z'/><path d='M17.5 6.5h.01'/>",
    "facebook": "<path d='M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3z'/>",
    "youtube": "<path d='M22.5 6.4a2.8 2.8 0 0 0-1.9-2C18.9 4 12 4 12 4s-6.9 0-8.6.5a2.8 2.8 0 0 0-1.9 2A29 29 0 0 0 1 "
    "11.8a29 29 0 0 0 .5 5.3 2.8 2.8 0 0 0 1.9 1.9c1.7.5 8.6.5 8.6.5s6.9 0 8.6-.5a2.8 2.8 0 0 0 1.9-2 29 29 0 0 0 "
    ".5-5.2 29 29 0 0 0-.5-5.4z'/><path d='m9.8 15 5.7-3.2-5.7-3.3z'/>",
    "github": "<path d='M9 19c-5 1.5-5-2.5-7-3m14 6v-3.9a3.4 3.4 0 0 0-.9-2.6c3.1-.3 6.4-1.5 6.4-7A5.4 5.4 0 0 0 20 "
    "4.8 5 5 0 0 0 19.9 1S18.7.7 16 2.5a13.4 13.4 0 0 0-7 0C6.3.7 5.1 1 5.1 1A5 5 0 0 0 5 4.8a5.4 5.4 0 0 0-1.5 3.7c0 "
    "5.5 3.3 6.7 6.4 7a3.4 3.4 0 0 0-.9 2.6V22'/>",
    "linkedin": "<path d='M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-4 0v7h-4v-7a6 6 0 0 1 6-6z'/><path d='M2 9h4v12H2z'/>"
    "<circle cx='4' cy='4' r='2'/>",
    "twitter": "<path d='M4 4l16 16M20 4 4 20'/>",
    "whatsapp": "<path d='M3 21l1.6-4.6A9 9 0 1 1 8 19.6z'/><path d='M9 8.5c0 4 2.5 6.500 6.500 6.500l1-2-2.300-1.200-1 "
    "1c-1.200-.5-1.700-1-2.200-2.200l1-1L10.800 7.400z'/>",
}
# What those names have become.
RENAMED = {
    "home": "house", "filter": "funnel", "edit": "square-pen", "edit-2": "pen", "bike": "motorbike",
    "trash-2": "trash", "alert-circle": "circle-exclamation-point", "help-circle": "circle-question-mark",
    "check-circle": "circle-check", "check-circle-2": "circle-check", "x-circle": "circle-x",
    "plus-circle": "circle-plus", "minus-circle": "circle-minus", "more-horizontal": "ellipsis",
    "more-vertical": "ellipsis-vertical", "unlock": "lock-open", "sort": "arrow-up-down", "bar-chart": "chart-column",
    "grid": "layout-grid", "alert-triangle": "triangle-exclamation-point", "x-twitter": "twitter", "close": "x",
    "location": "map-pin", "cart": "shopping-cart", "bag": "shopping-bag", "veg": "leaf", "time": "clock",
    "delivery": "motorbike", "send-horizontal": "send", "sliders": "sliders-horizontal", "user-circle": "circle-user",
    "play-circle": "circle-play", "message": "message-circle", "tick": "check", "arrow": "arrow-right",
}
NEEDED = ("chevron-left", "chevron-right", "x")
FALLBACK = "circle"

HEAD = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='{fill}' stroke='black' stroke-width='{width}' "
    "stroke-linecap='round' stroke-linejoin='round'>"
)
IN_MARKUP = re.compile(r"""data-icon=["']([a-z0-9-]+)["']""")
IN_QUOTES = re.compile(r"""["'`]([a-z][a-z0-9-]{1,40})["'`]""")


@cache
def shapes() -> dict[str, str]:
    known: dict[str, str] = json.loads(gzip.decompress(SET.read_bytes()))
    return known | SERVICES


def shape_of(name: str) -> str:
    """The drawing for a name, also for one that Lucide had earlier or that is only nearly right."""
    known = shapes()
    name = RENAMED.get(name, name)
    if name not in known:
        near = get_close_matches(name, known, n=1, cutoff=0.75)
        name = near[0] if near else FALLBACK
    return known.get(name, "<circle cx='12' cy='12' r='9'/>")


def used_in(texts: Iterable[str]) -> list[str]:
    """The names of icons in these files. In a script any quoted word that is the name of an icon may be one."""
    names: set[str] = set(NEEDED)
    known = shapes()
    for text in texts:
        names.update(IN_MARKUP.findall(text))
        names.update(word for word in IN_QUOTES.findall(text) if word in known or word in RENAMED)
    return sorted(names)


def stylesheet(names: Iterable[str]) -> str:
    lines = [
        "/* The icons this site uses, from Lucide (lucide.dev) and Feather. Their licences: icons-licence.txt */",
        ":root {",
        f"  --icon-arrow: {_as_url(shape_of('chevron-down'), stroke='gray')};",
        f"  --icon-star-full: {_as_url(shape_of('star'), fill='black')};",
        "}",
    ]
    for name in names:
        lines.append(f'[data-icon="{name}"] {{ --icon: {_as_url(shape_of(name))}; }}')
        if name in ("star", "heart", "bookmark"):
            lines.append(f'.is-on > [data-icon="{name}"], [aria-pressed="true"] > [data-icon="{name}"] '
                         f"{{ --icon: {_as_url(shape_of(name), fill='black')}; }}")
    return "\n".join(lines) + "\n"


def _as_url(drawing: str, fill: str = "none", stroke: str = "black") -> str:
    svg = f"{HEAD.format(fill=fill, width=2)}{drawing}</svg>".replace("stroke='black'", f"stroke='{stroke}'")
    for sign, code in (("%", "%25"), ("#", "%23"), ("<", "%3C"), (">", "%3E")):
        svg = svg.replace(sign, code)
    return f'url("data:image/svg+xml,{svg}")'
