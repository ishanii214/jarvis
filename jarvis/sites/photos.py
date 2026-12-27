"""Real pictures for a site, with a licence that allows it, found through Openverse. Claude looks at small versions and
chooses; where nothing fits, Jarvis draws something plain.

Without an account, Openverse allows ten searches a day. So a site gets a few broad ones, and their results are kept.
Wikimedia Commons turns away programs that give no address of a person to write to, and Jarvis doesn't give the owner's.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jarvis import log
from jarvis.cancel import Cancelled
from jarvis.errors import ToolFailed
from jarvis.sites.assemble import Credit
from jarvis.sites.web import WebProblem
from jarvis.store import SaveError, write_bytes

if TYPE_CHECKING:
    from PIL.Image import Image as Picture

    from jarvis.cancel import CancelToken
    from jarvis.sites.look import Look
    from jarvis.sites.plan import Wanted
    from jarvis.sites.web import Web

OPENVERSE = "https://api.openverse.org/v1/images/"
# More filters would leave out most photos, because Openverse doesn't know the kind and size of many.
FILTERS = {"license": "cc0,pdm,by", "mature": "false", "page_size": 20}
REFUSES = "wikimedia"
MOST_SEARCHES = 3
LONGEST_SEARCH = 200
SMALLEST_SIDE = 480
MOST_POINTS = 36_000_000
FORMATS = ("JPEG", "PNG", "WEBP")
LICENCES = {"cc0": "CC0", "pdm": "Public domain", "by": "CC BY"}
SIDES = {False: 1000, True: 1800}
QUALITY = 80
# How much of its width and height is left of a picture that is used a second time.
CLOSE = 0.6
FLICKR = re.compile(r"(https://live\.staticflickr\.com/\d+/\d+_[0-9a-f]+)(?:_[a-z])?\.jpg")
KEY = re.compile(r"[\w-]{1,80}")
COLUMNS, CELL = 6, (200, 150)

CHOOSER_PROMPT = """\
You choose photographs for a website. You see numbered candidates on a sheet and a list of places on the site, each \
with a key and what should be seen there. For each key choose the number of the picture that really shows it and looks \
best: sharp, well lit, natural colours, close enough, no text, no watermark, no frame, nothing distracting. Food has \
to look appetizing. Use a picture for one key only; if nothing else fits, you may use one a second time with the word \
close behind its number: then only its middle is seen, enlarged. Write 0 if none shows the right thing or all of them \
look bad: a plain area is better than a wrong or ugly picture. Answer with one line for each key and nothing else, \
such as:
biryani: 12
rice: 12 close"""

MORE_PROMPT = """\
You choose photographs for what is on offer on a website. You see numbered candidates on a sheet, and a list of things \
with numbers such as t7. For each thing find a photo that a customer would take for exactly this thing and that looks \
good: sharp, well lit, close enough, no text, nothing distracting. Take a different one for each thing as far as \
possible, and never the same for things that stand near each other in the list. Take one that is in use already only \
if no other shows the thing. Where no photo really shows it, leave the thing out: no picture is better than a wrong \
one. Answer with one line for each thing that gets a photo and nothing else, such as:
t7: 31"""


@dataclass(frozen=True)
class Candidate:
    title: str
    address: str
    small: str
    author: str
    licence: str
    licence_address: str
    page: str


@dataclass(frozen=True)
class Chosen:
    photo: Candidate
    is_close: bool = False


@dataclass(frozen=True)
class Colours:
    """For drawing where there is no photo."""

    first: str
    second: str
    third: str


def colours_for(look: Look) -> Colours:
    return Colours(look.values["brand-soft"], look.values["brand"], look.values["accent"])


class Photos:
    """choose: gets a prompt, a text and sheets as JPEG, and gives Claude's answer. kept: where results stay."""

    def __init__(
        self, web: Web, choose: Callable[[str, str, list[bytes]], str], kept: Path, token: CancelToken
    ) -> None:
        self._web = web
        self._choose = choose
        self._kept = kept
        self._token = token
        self._seen: list[tuple[Candidate, Picture]] = []
        self._used: dict[Candidate, str] = {}

    def fetch(
        self,
        searches: Sequence[str],
        wanted: Sequence[Wanted],
        folder: Path,
        colours: Colours,
        on_ready: Callable[[str], None],
    ) -> list[Credit]:
        """Puts a picture for every key into the folder. on_ready gets the key of each as soon as it is there."""
        folder.mkdir(parents=True, exist_ok=True)
        chosen: dict[str, Chosen] = {}
        try:
            candidates = self._found(searches)
            chosen = self._chosen(wanted, candidates) if candidates else {}
        except Cancelled:
            raise
        except (WebProblem, ToolFailed) as failed:
            log.event("site-photos", failed=type(failed).__name__)

        def one(want: Wanted) -> bool:
            self._token.check()
            is_real = want.key in chosen and self._load(chosen[want.key], want.key, want.is_wide, folder)
            if not is_real:
                write_bytes(folder / f"{want.key}.jpg", drawn(colours, want.is_wide, want.key))
            on_ready(want.key)
            return is_real

        with ThreadPoolExecutor(4, "site-photo") as pool:
            are_real = list(pool.map(one, wanted))
        log.event("site-photos", wanted=len(wanted), found=sum(are_real))
        used = [want.key for want, real in zip(wanted, are_real, strict=True) if real]
        self._used = {chosen[key].photo: key for key in reversed(used) if not chosen[key].is_close}
        return [_credit(key, chosen[key].photo) for key in used]

    def more(self, things: Sequence[tuple[str, str]], folder: Path) -> tuple[dict[int, str], list[Credit]]:
        """Photos for more things, among those that were found before. things: the key that a new picture would get, and
        what it has to show. Returns the key for each that gets one, by its place, and where the new ones come from."""
        if not self._seen:
            return {}, []
        numbers = {photo: number for number, (photo, _) in enumerate(self._seen, start=1)}
        in_use = ", ".join(str(numbers[photo]) for photo in self._used)
        asked = "\n".join(f"t{number}: {about}" for number, (_, about) in enumerate(things, start=1))
        text = f"In use already: {in_use or 'none'}\n\nThe things:\n{asked}"
        answer = self._choose(MORE_PROMPT, text, [_sheet([picture for _, picture in self._seen])])
        photos: dict[int, Candidate] = {}
        for thing, number in re.findall(r"^\W*t(\d+)\W+(\d+)", answer, re.MULTILINE):
            if 0 < int(thing) <= len(things) and 0 < int(number) <= len(self._seen):
                photos[int(thing) - 1] = self._seen[int(number) - 1][0]
        keys = {photo: things[place][0] for place, photo in reversed(photos.items())} | self._used
        new = [photo for photo in dict.fromkeys(photos.values()) if photo not in self._used]

        def one(photo: Candidate) -> bool:
            self._token.check()
            return self._load(Chosen(photo), keys[photo], False, folder)

        with ThreadPoolExecutor(6, "site-photo") as pool:
            loaded = {photo for photo, is_there in zip(new, pool.map(one, new), strict=True) if is_there}
        log.event("site-photos", things=len(things), photos=len(photos), new=len(loaded))
        found = {place: keys[photo] for place, photo in photos.items() if photo in loaded or photo in self._used}
        return found, [_credit(keys[photo], photo) for photo in new if photo in loaded]

    # ---- finding ----

    def _found(self, searches: Sequence[str]) -> list[Candidate]:
        found: dict[str, Candidate] = {}
        for words in list(dict.fromkeys(searches))[:MOST_SEARCHES]:
            for result in self._search(" ".join(words.split())[:LONGEST_SEARCH]):
                candidate = _read(result)
                if candidate:
                    found.setdefault(candidate.address, candidate)
        return list(found.values())

    def _search(self, words: str) -> list[dict[str, Any]]:
        """The results for these words. When the searches of a day are used up, those of a similar earlier one."""
        kept = self._kept_results()
        if words.lower() in kept:
            return kept[words.lower()]
        try:
            results = self._web.json(OPENVERSE, FILTERS | {"q": words}).get("results", [])
        except WebProblem:
            log.event("site-photos", failed="search")
            wanted = set(words.lower().split())
            nearest = max(kept, key=lambda other: len(wanted & set(other.split())), default="")
            return kept[nearest] if wanted & set(nearest.split()) else []
        if results:
            self._keep(words.lower(), results)
        return results

    def _kept_results(self) -> dict[str, list[dict[str, Any]]]:
        kept = {}
        for file in self._kept.glob("*.json"):
            try:
                content = json.loads(file.read_text(encoding="utf-8"))
                kept[str(content["words"])] = list(content["results"])
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return kept

    def _keep(self, words: str, results: list[dict[str, Any]]) -> None:
        name = f"{hashlib.sha256(words.encode()).hexdigest()[:20]}.json"
        try:
            self._kept.mkdir(parents=True, exist_ok=True)
            content = json.dumps({"words": words, "results": results}, ensure_ascii=False)
            write_bytes(self._kept / name, content.encode("utf-8", "replace"))
        except (OSError, SaveError):
            log.event("site-photos", failed="keep")

    # ---- choosing ----

    def _chosen(self, wanted: Sequence[Wanted], candidates: list[Candidate]) -> dict[str, Chosen]:
        with ThreadPoolExecutor(12, "site-thumb") as pool:
            pictures = list(pool.map(self._small, candidates))
        seen = [(one, picture) for one, picture in zip(candidates, pictures, strict=True) if picture]
        self._seen = seen
        if not seen:
            return {}
        asked = "\n".join(f"{want.key}: {want.about}" for want in wanted)
        answer = self._choose(CHOOSER_PROMPT, f"The keys:\n{asked}", [_sheet([picture for _, picture in seen])])
        keys = {want.key for want in wanted}
        chosen: dict[str, Chosen] = {}
        for key, number, close in re.findall(r"^\W*([a-z0-9-]+)\W*:\W*(\d+)[^\S\n]*(close)?", answer, re.MULTILINE):
            if key in keys and 0 < int(number) <= len(seen):
                photo = seen[int(number) - 1][0]
                is_used = any(other.photo == photo for other in chosen.values())
                chosen[key] = Chosen(photo, is_close=bool(close) or is_used)
        return chosen

    def _small(self, candidate: Candidate) -> Picture | None:
        try:
            return opened(self._web.get(candidate.small, most=3_000_000))
        except (WebProblem, OSError, ValueError):
            return None

    def _load(self, found: Chosen, key: str, is_wide: bool, folder: Path) -> bool:
        try:
            picture = opened(self._web.get(found.photo.address))
            if found.is_close:
                picture = _middle_of(picture)
            side = SIDES[is_wide]
            picture.thumbnail((side, side))
            write_bytes(folder / f"{key}.jpg", as_jpeg(_developed(picture)))
            return True
        except (WebProblem, OSError, ValueError):
            return False


def _read(result: dict[str, Any]) -> Candidate | None:
    """One result of a search, if everything is there that has to be named with the picture."""
    licence = LICENCES.get(result.get("license", ""))
    address = result.get("url") or ""
    page = result.get("foreign_landing_url") or ""
    author = result.get("creator") or ""
    sides = [side for side in (result.get("width"), result.get("height")) if side]
    if not licence or not address.startswith("https://") or not page.startswith("https://"):
        return None
    if result.get("source") == REFUSES or not address.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
        return None
    if (licence == "CC BY" and not author) or (sides and min(sides) < SMALLEST_SIDE):
        return None
    flickr = FLICKR.fullmatch(address)
    version = f" {result.get('license_version')}" if licence.startswith("CC") and result.get("license_version") else ""
    return Candidate(
        title=" ".join((result.get("title") or "Photo").split())[:120],
        address=address,
        small=f"{flickr[1]}_n.jpg" if flickr else result.get("thumbnail") or address,
        author=" ".join(author.split())[:120],
        licence=f"{licence}{version}",
        licence_address=(result.get("license_url") or "").replace("http://", "https://"),
        page=page,
    )


def _credit(key: str, found: Candidate) -> Credit:
    return Credit(key, found.title, found.author, found.licence, found.licence_address, found.page)


def opened(data: bytes) -> Picture:
    """A picture from the web, after a look at how large it would become."""
    from PIL import Image, ImageOps

    picture = Image.open(BytesIO(data), formats=FORMATS)
    if picture.width * picture.height > MOST_POINTS:
        raise ValueError
    return ImageOps.exif_transpose(picture).convert("RGB")


def as_jpeg(picture: Picture) -> bytes:
    file = BytesIO()
    picture.save(file, "JPEG", quality=QUALITY, optimize=True, progressive=True)
    return file.getvalue()


def _middle_of(picture: Picture) -> Picture:
    """The middle, and the other way round, so that it doesn't look like the same picture."""
    from PIL import ImageOps

    left, top = (round(side * (1 - CLOSE) / 2) for side in picture.size)
    return ImageOps.mirror(picture.crop((left, top, picture.width - left, picture.height - top)))


def _developed(picture: Picture) -> Picture:
    """Photos of many people look more alike when each uses the whole range from dark to light."""
    from PIL import ImageEnhance, ImageOps

    full = ImageOps.autocontrast(picture, cutoff=(0.4, 0.4), preserve_tone=True)
    return ImageEnhance.Color(full).enhance(1.06)


def _sheet(pictures: Sequence[Picture]) -> bytes:
    from PIL import Image, ImageDraw, ImageOps

    width, height = CELL
    rows = -(-len(pictures) // COLUMNS)
    sheet = Image.new("RGB", (width * COLUMNS, height * rows), "white")
    pen = ImageDraw.Draw(sheet)
    for index, picture in enumerate(pictures):
        left, top = index % COLUMNS * width, index // COLUMNS * height
        fitted = ImageOps.contain(picture, (width - 4, height - 4))
        sheet.paste(fitted, (left, top))
        pen.rectangle((left, top, left + 26, top + 18), fill="black")
        pen.text((left + 4, top + 2), str(index + 1), fill="white", font_size=14)
    return as_jpeg(sheet)


def fill_in(keys: Iterable[str], folder: Path, colours: Colours) -> None:
    """For pictures that a page asks for and nobody has planned: the one with the most similar name, or a drawn one."""
    folder.mkdir(parents=True, exist_ok=True)
    there = {path.stem: path for path in folder.glob("*.jpg")}
    for key in keys:
        if not KEY.fullmatch(key) or key in there:
            continue
        words = set(key.split("-"))
        near = max(there, key=lambda other: (len(words & set(other.split("-"))), other), default="")
        is_near = bool(words & set(near.split("-")))
        write_bytes(folder / f"{key}.jpg", there[near].read_bytes() if is_near else drawn(colours, False, key))


def drawn(colours: Colours, is_wide: bool, seed: str) -> bytes:
    """A pattern of tiles in the colours of the site, a different one for each key."""
    import random

    from PIL import Image, ImageDraw

    chance = random.Random(seed)
    # Drawn at twice the size, so that the curves become smooth.
    across, down, tile = (6, 3, 540) if is_wide else (4, 3, 480)
    picture = Image.new("RGB", (across * tile, down * tile), colours.first)
    pen = ImageDraw.Draw(picture)
    soft, deep = _between(colours.first, colours.second, 0.16), _between(colours.first, colours.second, 0.34)
    fills = [colours.first, soft, soft, deep, deep, colours.second, colours.third]
    for place in range(across * down):
        left, top = place % across * tile, place // across * tile
        ground, shape = chance.sample(range(len(fills)), 2)
        pen.rectangle((left, top, left + tile, top + tile), fill=fills[ground])
        # A whole circle in the tile, or a quarter of a large one around one of its corners.
        if chance.random() < 0.2:
            x, y, size = 0, 0, tile
        else:
            x, y, size = -chance.choice((0, 1)) * tile, -chance.choice((0, 1)) * tile, 2 * tile
        area = Image.new("L", (tile, tile))
        ImageDraw.Draw(area).ellipse((x, y, x + size, y + size), fill=255)
        picture.paste(fills[shape], (left, top), area)
    return as_jpeg(picture.resize((across * tile // 2, down * tile // 2), Image.Resampling.LANCZOS))


def _between(first: str, second: str, share: float) -> str:
    from jarvis.sites.look import mix

    return mix(first, second, share)
