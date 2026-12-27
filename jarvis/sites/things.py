"""Gives the things on offer, such as the dishes of a restaurant, photos of their own. Those who write the data only
know the few pictures of the plan, so that many things would share one. But the search has found far more."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from jarvis.sites.pieces import Piece

if TYPE_CHECKING:
    from jarvis.sites.assemble import Credit
    from jarvis.sites.photos import Photos

IMAGE = re.compile(r"""\bimage:\s*(["'])([\w-]*)\1""")
NAME = re.compile(r"""\b(?:name|title|label):\s*(["'`])(.*?)(?<!\\)\1""")
ABOUT = re.compile(r"""\b(?:text|about|description):\s*(["'`])(.*?)(?<!\\)\1""")
LIST = re.compile(r"\bDATA\.(\w+)\s*=")
LONGEST_ABOUT = 70
MOST = 160


@dataclass(frozen=True)
class Thing:
    """An entry of the data that has room for a picture. job and line: where it stands. list_: which list it is in."""

    job: str
    line: int
    list_: str
    name: str
    about: str
    key: str


def things_in(pieces: Mapping[str, Piece]) -> list[Thing]:
    """All entries that have a name and a picture, or an empty place for one. Each stands on a line of its own."""
    found = []
    for job, piece in pieces.items():
        list_ = ""
        for number, line in enumerate(piece.js.split("\n")):
            begins = LIST.search(line)
            list_ = begins[1] if begins else list_
            images, name, about = IMAGE.findall(line), NAME.search(line), ABOUT.search(line)
            if len(images) == 1 and name:
                text = about[2][:LONGEST_ABOUT] if about else ""
                found.append(Thing(job, number, list_, name[2], text, images[0][1]))
    return found


def without_own(things: list[Thing]) -> list[Thing]:
    """Those that have no picture, or one that an entry before them has too."""
    seen: set[str] = set()
    found = []
    for thing in things:
        if not thing.key or thing.key in seen:
            found.append(thing)
        seen.add(thing.key)
    return found[:MOST]


def give_photos(
    pieces: Mapping[str, Piece], photos: Photos, folder: Path, taken: Collection[str]
) -> tuple[dict[str, Piece], list[Credit]]:
    """Returns the data with new keys, and where the new pictures come from. taken: keys that have a meaning already."""
    everything = things_in(pieces)
    asked = without_own(everything)
    if not asked:
        return dict(pieces), []
    keys = _new_keys(asked, taken)
    texts = [f"{thing.name} ({thing.about})" if thing.about else thing.name for thing in asked]
    found, credits = photos.more(list(zip(keys, texts, strict=True)), folder)
    if not found:
        return dict(pieces), []
    # A wrong picture is worse than none, but only in a list where some have none.
    may_be_bare = {thing.list_ for thing in everything if not thing.key}
    new = {
        thing: found.get(place, "" if thing.list_ in may_be_bare else thing.key) for place, thing in enumerate(asked)
    }
    return _with_keys(pieces, new), credits


def _new_keys(things: list[Thing], taken: Collection[str]) -> list[str]:
    """A name for the picture of each: from its own name where that has Latin letters."""
    keys: list[str] = []
    used = set(taken)
    for thing in things:
        plain = "-".join(re.findall(r"[a-z0-9]+", thing.name.lower()))[:40].strip("-") or "photo"
        key, number = plain, 1
        while key in used:
            number += 1
            key = f"{plain}-{number}"
        used.add(key)
        keys.append(key)
    return keys


def _with_keys(pieces: Mapping[str, Piece], new: Mapping[Thing, str]) -> dict[str, Piece]:
    made = dict(pieces)
    for job, piece in pieces.items():
        lines = piece.js.split("\n")
        for thing, key in new.items():
            if thing.job == job:
                lines[thing.line] = IMAGE.sub(f'image: "{key}"', lines[thing.line], count=1)
        made[job] = Piece(piece.css, piece.html, "\n".join(lines), piece.is_whole)
    return made
