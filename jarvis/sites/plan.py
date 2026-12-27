"""The plan of a site, read from what Claude has written of it so far."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

# In this order, writers can begin with the parts one after another while the rest of the plan is still being written.
SECTIONS = ("site", "look", "menu", "pages", "pictures", "data", "shared", "parts", "tries", "ready")
TAGS = ("section", "header", "footer", "dialog", "div", "nav", "aside")
EVERYWHERE = "all"
MOST_PICTURES = 28
MOST_PARTS = 24
NOT_AN_ID = re.compile(r"[^a-z0-9]+")
ANCHOR = re.compile(r"""(?:#|\bid\b\s*[=:]?\s*)["']?([A-Za-z][\w-]*)""")
STEP = re.compile(r"\s*(open|click|type|choose|see)\b\s*(.*)", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class Page:
    name: str
    path: str
    title: str
    about: str = ""


@dataclass(frozen=True)
class Part:
    """anchor: the id with which a link leads to it, or ""."""

    id: str
    page: str
    tag: str
    about: str
    anchor: str = ""


@dataclass(frozen=True)
class Wanted:
    """A picture that the site needs."""

    key: str
    about: str
    is_wide: bool = False


@dataclass(frozen=True)
class DataJob:
    id: str
    about: str


@dataclass(frozen=True)
class Plan:
    """done: the sections that are finished. While the plan is still being written, the last one is not. now: that last
    one."""

    text: str = ""
    done: frozenset[str] = frozenset()
    now: str = ""
    site: dict[str, str] = field(default_factory=dict)
    look: dict[str, str] = field(default_factory=dict)
    menu: tuple[tuple[str, str], ...] = ()
    pages: tuple[Page, ...] = ()
    searches: tuple[str, ...] = ()
    pictures: tuple[Wanted, ...] = ()
    parts: tuple[Part, ...] = ()
    data_jobs: tuple[DataJob, ...] = ()
    has_shared: bool = False
    tries: tuple[tuple[str, str], ...] = ()
    ready: dict[str, str] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return self.site.get("name", "")

    @property
    def language(self) -> str:
        return self.site.get("lang", "") or "en"

    @property
    def others(self) -> tuple[str, ...]:
        """The companies that must not be named in the site."""
        names = (name.strip() for name in re.split(r"[,;/]", self.site.get("like", "")))
        return tuple(name for name in names if len(name) > 2 and name.lower() not in ("none", "empty"))

    @property
    def without_parts(self) -> str:
        """The text without the section about the parts, of which there may be only a half so far."""
        return re.sub(r"\n[ \t]*@parts\b.*?(?=\n[ \t]*@\w|\Z)", "", self.text, flags=re.DOTALL).rstrip()

    def parts_for(self, id_: str) -> str:
        """What the writer of this part has to know about the parts so far: everything about it and those around it, and
        which others there are."""
        own = next((part.page for part in self.parts if part.id == id_), EVERYWHERE)
        lines = (
            f"{part.id} | {part.page} | {part.tag}" + (f" | {part.about}" if part.page in (EVERYWHERE, own) else "")
            for part in self.parts
        )
        return "\n".join(lines)

    @property
    def is_usable(self) -> bool:
        return bool(self.name and self.pages and self.parts)


def id_of(text: str) -> str:
    """A text as a name for classes and files: small letters, digits and single dashes, a letter first."""
    made = NOT_AN_ID.sub("-", text.strip().lower()).strip("-")
    return made if made[:1].isalpha() else f"p-{made}".strip("-")


def read_plan(text: str, is_whole: bool = True) -> Plan:
    """Reads a plan, also half of one. Lines that make no sense are left out."""
    lines = text.replace("\r", "").split("\n")
    if not is_whole:
        lines.pop()
    found: dict[str, list[str]] = {}
    now = ""
    for line in lines:
        mark = re.fullmatch(r"\s*@(\w+)\s*", line)
        if mark and mark[1].lower() in SECTIONS:
            now = mark[1].lower()
            found[now] = []
        elif now and line.strip() and not line.strip().startswith("```"):
            found[now].append(line.strip())
    done = frozenset(found) - ({now} if not is_whole else set())
    pages = _pages(found.get("pages", []))
    names = {page.name for page in pages}
    menu = tuple((label, _address(address)) for label, address in _columns(found.get("menu", []), 2))
    return Plan(
        text=text.strip(),
        done=done,
        now=now,
        site=_named(found.get("site", [])),
        look=_named(found.get("look", [])),
        menu=menu,
        pages=pages,
        searches=_searches(found.get("pictures", [])),
        pictures=_pictures(found.get("pictures", [])),
        parts=_anchored(_parts(found.get("parts", []), names), menu),
        data_jobs=_jobs(found.get("data", [])),
        has_shared=bool(found.get("shared")),
        tries=_ways(found.get("tries", [])),
        ready=_named(found.get("ready", [])),
    )


def _named(lines: list[str]) -> dict[str, str]:
    """Lines such as "name: value"."""
    pairs = {}
    for name, sign, value in (line.lstrip("-* ").partition(":") for line in lines):
        if sign:
            pairs[name.strip().lower() if len(name) < 12 else name.strip()] = value.strip()
    return pairs


def _columns(lines: list[str], count: int) -> list[list[str]]:
    rows = ([cell.strip() for cell in line.lstrip("-* ").split("|", count - 1)] for line in lines)
    return [row for row in rows if len(row) == count and all(row[: count - 1])]


def _address(text: str) -> str:
    text = text.strip()
    if text.startswith("#"):
        return text if len(text) > 1 else "#/"
    return f"#{text if text.startswith('/') else f'/{text}'}"


def _pages(lines: list[str]) -> tuple[Page, ...]:
    pages: dict[str, Page] = {}
    for line in lines:
        cells = [cell.strip() for cell in line.lstrip("-* ").split("|", 3)]
        if len(cells) < 2 or not cells[1].lstrip("#").startswith("/"):
            continue
        name = id_of(cells[0])
        title = cells[2] if len(cells) > 2 else cells[0].capitalize()
        pages.setdefault(name, Page(name, cells[1].lstrip("#"), title, cells[3] if len(cells) > 3 else ""))
    return tuple(sorted(pages.values(), key=lambda page: page.path != "/"))


def _parts(lines: list[str], pages: set[str]) -> tuple[Part, ...]:
    parts: dict[str, Part] = {}
    first = next(iter(pages), "home") if "home" not in pages else "home"
    for id_, page, tag, about in _columns(lines, 4):
        page, kind = id_of(page), (re.findall(r"\w+", tag.lower()) or [""])[0]
        if page != EVERYWHERE and page not in pages:
            page = first
        anchor = ANCHOR.search(tag)
        part = Part(id_of(id_), page, kind if kind in TAGS else "section", about, anchor[1] if anchor else "")
        parts.setdefault(part.id, part)
    return tuple(parts.values())[:MOST_PARTS]


def _anchored(parts: tuple[Part, ...], menu: tuple[tuple[str, str], ...]) -> tuple[Part, ...]:
    """An address of the menu such as #prices needs a part with this anchor. The one whose id fits gets it."""
    made = list(parts)
    for _, address in menu:
        name = address.lstrip("#")
        if name.startswith("/") or any(name in (part.anchor, part.id) and part.anchor for part in made):
            continue
        fitting = [part for part in made if not part.anchor and id_of(name) in (part.id, *part.id.split("-"))]
        if fitting:
            made[made.index(fitting[0])] = replace(fitting[0], anchor=name)
    return tuple(made)


def _ways(lines: list[str]) -> tuple[tuple[str, str], ...]:
    """What somebody does on the site, each with its steps."""
    ways: dict[str, str] = {}
    for line in lines:
        name, sign, steps = line.lstrip("-* ").partition(":")
        if sign and not STEP.match(steps):
            first, _, steps = steps.partition(";")
            name = first if name.strip().lower() in ("name", "way") else f"{name}:{first}"
        if name.strip() and STEP.match(steps):
            ways.setdefault(name.strip(), steps.strip())
    return tuple(ways.items())


def _searches(lines: list[str]) -> tuple[str, ...]:
    """The lines that aren't about one picture, with or without "search:" in front."""
    lines = [line.lstrip("-* ") for line in lines if "|" not in line]
    words = (re.sub(r"^\s*search\s*:", "", line, flags=re.IGNORECASE) for line in lines)
    return tuple(some.strip() for some in words if some.strip())


def _pictures(lines: list[str]) -> tuple[Wanted, ...]:
    pictures: dict[str, Wanted] = {}
    for line in lines:
        cells = [cell.strip() for cell in line.lstrip("-* ").split("|")]
        if len(cells) < 2 or not cells[0] or cells[0].lower().startswith("search:"):
            continue
        key = id_of(cells[0].removesuffix(".jpg"))
        pictures.setdefault(key, Wanted(key, cells[1] or key.replace("-", " "), "wide" in cells[2:]))
    return tuple(pictures.values())[:MOST_PICTURES]


def _jobs(lines: list[str]) -> tuple[DataJob, ...]:
    jobs: dict[str, DataJob] = {}
    for line in lines:
        cells = [cell.strip() for cell in line.lstrip("-* ").split("|", 2)]
        if cells[0].lower() == "job" and len(cells) > 1:
            id_ = id_of(cells[1])
            jobs.setdefault(id_, DataJob(id_, cells[2] if len(cells) > 2 else ""))
    if not jobs and any(":" in line for line in lines):
        return (DataJob("data", "all of DATA"),)
    return tuple(jobs.values())
