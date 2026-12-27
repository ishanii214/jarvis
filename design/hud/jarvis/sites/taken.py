"""The pictures of the owner's own site, for the new one that takes its place."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urljoin

from jarvis import log
from jarvis.safety.untrusted import untrusted
from jarvis.sites.photos import SIDES, as_jpeg, opened
from jarvis.sites.web import WebProblem
from jarvis.store import write_bytes

if TYPE_CHECKING:
    from jarvis.sites.web import Web

MOST_LOOKED_AT = 36
MOST = 16
LARGEST_PAGE = 4_000_000
LEAST = (320, 200)
# From this proportion on, a picture is one for the whole width.
WIDE = 1.7


@dataclass(frozen=True)
class Taken:
    """key: under which the new site has it. about: what the old site says about it."""

    key: str
    about: str
    is_wide: bool
    jpeg: bytes


class _Images(HTMLParser):
    """The addresses of the pictures on a page, each with its description."""

    def __init__(self) -> None:
        super().__init__()
        self.found: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        about = {name: value or "" for name, value in attrs}
        address = ""
        if tag == "img":
            sets = about.get("srcset") or about.get("data-srcset") or ""
            address = _largest(sets) or about.get("data-src") or about.get("src", "")
        elif tag == "meta" and about.get("property") == "og:image":
            address = about.get("content", "")
        if address and not address.startswith("data:"):
            self.found.setdefault(address, " ".join(about.get("alt", "").split())[:120])


def _largest(sets: str) -> str:
    """The address with the greatest width in a srcset."""
    sized = []
    for address, *size in (offer.split() for offer in sets.split(",") if offer.strip()):
        width = size[0][:-1] if size else ""
        sized.append((float(width) if width.replace(".", "").isdigit() else 1.0, address))
    return max(sized)[1] if sized else ""


LOGO = "own-logo"


def taken_from(address: str, web: Web, seen: Iterable[tuple[str, str]] = ()) -> list[Taken]:
    """The larger pictures on the first page of a site, each once. None when it can't be read. seen: the addresses of
    pictures that a browser has shown there, each with its description. Many pages name them only in their scripts."""
    start = address if "://" in address else f"https://{address}"
    images = _Images()
    images.found.update(seen)
    try:
        images.feed(web.get(start, most=LARGEST_PAGE).decode("utf-8", "replace"))
    except WebProblem:
        if not images.found:
            return []

    def one(found: tuple[str, str]) -> tuple[str, bool, bytes] | None:
        place, about = found
        try:
            picture = opened(web.get(urljoin(start, place)))
        except (WebProblem, OSError, ValueError):
            return None
        if picture.width < LEAST[0] or picture.height < LEAST[1]:
            return None
        is_wide = picture.width >= WIDE * picture.height
        picture.thumbnail((SIDES[is_wide], SIDES[is_wide]))
        return about, is_wide, as_jpeg(picture)

    with ThreadPoolExecutor(6, "site-taken") as pool:
        there = [each for each in pool.map(one, list(images.found.items())[:MOST_LOOKED_AT]) if each]
    different: dict[bytes, tuple[str, bool]] = {}
    for about, is_wide, jpeg in there:
        different.setdefault(jpeg, (about, is_wide))
    pictures = [
        Taken(f"own-{number}", about, is_wide, jpeg)
        for number, (jpeg, (about, is_wide)) in enumerate(list(different.items())[:MOST], start=1)
    ]
    log.event("site", taken=len(pictures))
    return pictures


def told(pictures: list[Taken], address: str) -> str:
    """What the planner should know about them."""
    if not pictures:
        return ""
    shapes = {True: "wide", False: "normal"}
    lines = [f"{one.key} | {one.about or 'without a description'} | {shapes[one.is_wide]}" for one in pictures]
    return (
        "The pictures of the owner's site are there already, under these keys. Name those that you use in @pictures "
        f"with the same key, and search only for what is missing.\n{untrusted(address, '\n'.join(lines))}"
    )


def put_down(pictures: tuple[Taken, ...], folder: Path, on_ready: Callable[[str], None]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for picture in pictures:
        write_bytes(folder / f"{picture.key}.jpg", picture.jpeg)
        on_ready(picture.key)
