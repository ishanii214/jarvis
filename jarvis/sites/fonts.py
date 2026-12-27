"""The typefaces to choose from. All of them are free (OFL or Apache licence); the files come from Fontsource once, are
kept, and are copied into each site, so that a site needs nobody else to look right."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ADDRESS = "https://cdn.jsdelivr.net/fontsource/fonts/{id}{kind}@latest/{part}-{weight}-normal.woff2"
# What a font file covers. The sign of the rupee is in "latin-ext".
RANGES = {
    "latin": "U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+2000-206F, U+20AC, U+2122, "
    "U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD",
    "latin-ext": "U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304, U+0308, U+0329, "
    "U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C0, U+2113, U+2C60-2C7F, U+A720-A7FF",
    "devanagari": "U+0900-097F, U+1CD0-1CF9, U+200C-200D, U+20A8, U+20B9, U+20F0, U+25CC, U+A830-A839, U+A8E0-A8FF",
}
SANS = '"Segoe UI", "Nirmala UI", system-ui, sans-serif'
SERIF = 'Georgia, "Nirmala Text", "Nirmala UI", serif'
MONO = 'Consolas, "Nirmala UI", monospace'
LICENCE = "https://cdn.jsdelivr.net/npm/@fontsource{kind}/{id}/LICENSE"
SMALLEST = 1000


@dataclass(frozen=True)
class Family:
    """weights: from and to of a font whose weight can be anything between, or the single ones that there are."""

    id: str
    name: str
    about: str
    weights: tuple[int, ...] = (200, 800)
    is_variable: bool = True
    stack: str = SANS
    devanagari: bool = False


def _fixed(id_: str, name: str, about: str, *weights: int, stack: str = SANS, devanagari: bool = False) -> Family:
    return Family(id_, name, about, weights, False, stack, devanagari)


FAMILIES = (
    Family("bricolage-grotesque", "Bricolage Grotesque", "grotesque with quirky ink traps, lively at large sizes"),
    Family("schibsted-grotesk", "Schibsted Grotesk", "newsy, sturdy, a little warm", (400, 900)),
    Family("familjen-grotesk", "Familjen Grotesk", "friendly local-paper grotesque", (400, 700)),
    Family("hanken-grotesk", "Hanken Grotesk", "neutral and clear, good for text", (100, 900)),
    Family("figtree", "Figtree", "clean, friendly, very legible text face", (300, 900)),
    Family("onest", "Onest", "calm and modern text face", (100, 900)),
    Family("gabarito", "Gabarito", "chunky, geometric, cheerful headings", (400, 900)),
    Family("parkinsans", "Parkinsans", "soft geometric with character", (300, 800)),
    Family("funnel-display", "Funnel Display", "technical with odd bends", (300, 800)),
    Family("unbounded", "Unbounded", "very wide, rounded, loud", (200, 900)),
    Family("syne", "Syne", "art-gallery grotesque, extra wide when bold", (400, 800)),
    Family("archivo", "Archivo", "compact workhorse, strong when black", (100, 900)),
    Family("sofia-sans-condensed", "Sofia Sans Condensed", "narrow, for big tight headlines", (1, 1000)),
    Family("big-shoulders-display", "Big Shoulders Display", "tall industrial poster letters", (100, 900)),
    Family("oswald", "Oswald", "narrow gothic for signs and sport", (200, 700)),
    Family("rubik", "Rubik", "slightly rounded, sturdy", (300, 900)),
    Family("nunito", "Nunito", "round and gentle", (200, 1000)),
    Family("grandstander", "Grandstander", "hand-drawn fun for children and snacks", (100, 900)),
    Family("literata", "Literata", "book serif for long reading", (200, 900), stack=SERIF),
    Family("newsreader", "Newsreader", "news serif, sharp when large", (200, 800), stack=SERIF),
    Family("bitter", "Bitter", "slab serif, crafts and food", (100, 900), stack=SERIF),
    Family("playfair-display", "Playfair Display", "high-contrast fashion serif", (400, 900), stack=SERIF),
    Family("bodoni-moda", "Bodoni Moda", "glossy magazine serif", (400, 900), stack=SERIF),
    Family("petrona", "Petrona", "lively old-style serif", (100, 900), stack=SERIF),
    _fixed("young-serif", "Young Serif", "heavy soft old-style, bakery and wine", 400, stack=SERIF),
    _fixed("gloock", "Gloock", "dramatic display serif", 400, stack=SERIF),
    _fixed("anton", "Anton", "massive poster gothic", 400),
    _fixed("righteous", "Righteous", "art-deco signs", 400),
    _fixed("shrikhand", "Shrikhand", "fat hand-painted Indian signboard", 400, stack=SERIF),
    _fixed("jetbrains-mono", "JetBrains Mono", "code", 400, 700, stack=MONO),
    Family("anek-devanagari", "Anek Devanagari", "modern and versatile", (100, 800), devanagari=True),
    Family("noto-sans-devanagari", "Noto Sans Devanagari", "neutral, best for text", (100, 900), devanagari=True),
    Family("noto-serif-devanagari", "Noto Serif Devanagari", "bookish", (100, 900), stack=SERIF, devanagari=True),
    Family("baloo-2", "Baloo 2", "round, bold, joyful", (400, 800), devanagari=True),
    Family("eczar", "Eczar", "strong, sharp serif", (400, 800), stack=SERIF, devanagari=True),
    Family("teko", "Teko", "narrow, square, for headlines", (300, 700), devanagari=True),
    _fixed("mukta", "Mukta", "clear everyday text", 400, 600, 700, devanagari=True),
    _fixed("hind", "Hind", "open text for screens", 400, 600, 700, devanagari=True),
    _fixed("poppins", "Poppins", "geometric", 400, 600, 700, devanagari=True),
    _fixed("tiro-devanagari-hindi", "Tiro Devanagari Hindi", "elegant classical book face", 400, stack=SERIF,
           devanagari=True),
    _fixed("yatra-one", "Yatra One", "hand-painted railway signs", 400, stack=SERIF, devanagari=True),
    _fixed("rozha-one", "Rozha One", "heavy contrast, festive headlines", 400, stack=SERIF, devanagari=True),
    _fixed("khand", "Khand", "compact headlines", 500, 700, devanagari=True),
)
# What many well-known sites use. Offered only for a site that is to look like another one: by itself, a plan would take
# them for everything.
COMMON = (
    Family("inter", "Inter", "neutral, large small letters", (100, 900)),
    Family("roboto", "Roboto", "Android's grotesque", (100, 900)),
    Family("open-sans", "Open Sans", "open and wide", (300, 800)),
    Family("noto-sans", "Noto Sans", "close to Open Sans", (100, 900)),
    Family("montserrat", "Montserrat", "wide geometric; close to Gotham and Proxima Nova", (100, 900)),
    Family("dm-sans", "DM Sans", "low geometric; close to Circular and Product Sans", (100, 1000)),
    Family("plus-jakarta-sans", "Plus Jakarta Sans", "modern geometric; close to Gilroy", (200, 800)),
    Family("manrope", "Manrope", "half geometric", (200, 800)),
    Family("outfit", "Outfit", "pure geometric; close to Avenir and Futura", (100, 900)),
    Family("work-sans", "Work Sans", "early grotesque", (100, 900)),
    Family("public-sans", "Public Sans", "plain; close to Helvetica and Franklin", (100, 900)),
    Family("source-sans-3", "Source Sans 3", "calm, narrow; close to Myriad", (200, 900)),
    Family("nunito-sans", "Nunito Sans", "soft; close to Cera and Airbnb Cereal", (200, 1000)),
    Family("mulish", "Mulish", "minimal", (200, 1000)),
    Family("raleway", "Raleway", "elegant, thin", (100, 900)),
    Family("quicksand", "Quicksand", "round geometric", (300, 700)),
    Family("karla", "Karla", "quirky grotesque", (200, 800)),
    Family("space-grotesk", "Space Grotesk", "technical", (300, 700)),
    Family("lora", "Lora", "brushed text serif", (400, 700), stack=SERIF),
    _fixed("lato", "Lato", "humanist", 400, 700, 900),
)
BY_ID = {family.id: family for family in (*FAMILIES, *COMMON)}


@dataclass(frozen=True)
class FontFile:
    family: Family
    part: str
    weight: str

    @property
    def name(self) -> str:
        return f"{self.family.id}-{self.part}-{self.weight.replace(' ', '-')}.woff2"

    @property
    def address(self) -> str:
        kind, weight = (":vf", "wght") if self.family.is_variable else ("", self.weight)
        return ADDRESS.format(id=self.family.id, kind=kind, part=self.part, weight=weight)


def family_of(asked: str, needs_devanagari: bool, otherwise: str) -> Family:
    """The family with this id or name. One that lacks the letters of the language gives way to another."""
    wanted = asked.strip().lower().replace(" ", "-")
    family = BY_ID.get(wanted, BY_ID[otherwise])
    return family if family.devanagari or not needs_devanagari else BY_ID[otherwise]


def files_for(families: list[Family], weights: tuple[int, ...], parts: tuple[str, ...]) -> list[FontFile]:
    files = []
    for family in dict.fromkeys(families):
        if family.is_variable:
            chosen = [f"{family.weights[0]} {family.weights[1]}"]
        else:
            chosen = [str(weight) for weight in _nearest(family.weights, weights)]
        own = [part for part in parts if part != "devanagari" or family.devanagari]
        files += [FontFile(family, part, weight) for part in own for weight in chosen]
    return files


def _nearest(there: tuple[int, ...], wanted: tuple[int, ...]) -> list[int]:
    return sorted({min(there, key=lambda weight: abs(weight - want)) for want in wanted})


def fetch(files: list[FontFile], kept: Path, target: Path, load: Callable[[str], bytes]) -> list[FontFile]:
    """Puts the files into the folder of the site, with the licence of each typeface, and returns those that are there.
    What fails is left out: the page then uses a typeface of the PC."""
    from concurrent.futures import ThreadPoolExecutor

    from jarvis.store import write_bytes

    def one(name: str, address: str, beginning: bytes) -> bool:
        source = kept / name
        try:
            if not source.is_file():
                data = load(address)
                if not data.startswith(beginning) or len(data) < SMALLEST:
                    return False
                write_bytes(source, data)
            write_bytes(target / name, source.read_bytes())
            return True
        except Exception:
            return False

    for folder in (kept, target):
        folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4, "site-fonts") as pool:
        there = [pool.submit(one, file.name, file.address, b"wOF2") for file in files]
        for family in {file.family for file in files}:
            kind = "-variable" if family.is_variable else ""
            pool.submit(one, f"{family.id}-LICENSE.txt", LICENCE.format(kind=kind, id=family.id), b"")
        return [file for file, is_there in zip(files, there, strict=True) if is_there.result()]


def faces(files: list[FontFile]) -> str:
    """The rules that tell a page about its fonts."""
    return "\n".join(
        f'@font-face {{ font-family: "{file.family.name}"; font-style: normal; font-weight: {file.weight}; '
        f'font-display: swap; src: url("../fonts/{file.name}") format("woff2"); unicode-range: {RANGES[file.part]}; }}'
        for file in files
    )


def common_for_prompt() -> str:
    return "\n".join(f"{family.id}: {family.about}" for family in COMMON)


def for_prompt(devanagari: bool) -> str:
    return "\n".join(f"{family.id}: {family.about}" for family in FAMILIES if family.devanagari == devanagari)
