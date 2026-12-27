"""What must be right in every site, whatever a writer has written: no names of the companies that it is modelled on, no
field for a password or a card, nothing loaded from strangers, and a footer that says what is only an example."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from html import escape
from typing import TYPE_CHECKING

from jarvis.sites.assemble import words_of
from jarvis.sites.pieces import Piece

if TYPE_CHECKING:
    from jarvis.sites.look import Look
    from jarvis.sites.plan import Plan

# Names that are ordinary words can't be looked for.
TOO_COMMON = frozenset(
    "uber eats food shop store market online delivery the and for amazon prime apple target square open table "
    "medium notion square stripe wise bolt gap next mango zara".split()
)
SECRET = re.compile(
    r"\b(password|passwort|passcode|cvv|cvc|card.?number|card.?no|cardnum|upi.?pin|otp|one.?time.?code|"
    r"security.?code|expiry|cc-number|cc-csc|cc-exp|current-password|new-password|one-time-code)\b",
    re.IGNORECASE,
)
INPUT = re.compile(r"<input\b(?:\$\{(?:[^{}]|\{[^{}]*\})*\}|\"[^\"]*\"|'[^']*'|[^>\"'])*>", re.IGNORECASE)
ELSEWHERE = re.compile(
    r"""<script\b[^>]*\bsrc=[^>]*>\s*</script>|<link\b[^>]*\bhref=["']?https?:[^>]*>|@import[^;]*;|"""
    r"""<iframe\b(?![^>]*\bsrc=["']https://(?:www\.)?(?:youtube(?:-nocookie)?\.com|openstreetmap\.org|google\.com/maps)"""
    r""")[^>]*>\s*</iframe>""",
    re.IGNORECASE,
)
FAR_PICTURE = re.compile(
    r"""(["'(])https?://[^"')\s]+\.(?:jpe?g|png|webp|gif|svg|avif)(?:\?[^"')\s]*)?(["')])""", re.IGNORECASE
)
NOTHING = "data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27/%3E"
EXAMPLES = {
    "en": "Everything offered here is an example.",
    "hi": "यहाँ दिखाई गई हर चीज़ सिर्फ़ एक उदाहरण है।",
}
USED = re.compile(r"\b(app|DATA)\.([A-Za-z_$][\w$]*)")
MADE = re.compile(r"\b(app|DATA)\.([A-Za-z_$][\w$]*)\s*(?:=(?![=>])|\?\?=)")
MADE_TOGETHER = re.compile(r"\bObject\.assign\(\s*(app|DATA)\b")
USED_VARIABLE = re.compile(r"\bvar\(\s*--([\w-]+)\s*\)")
MADE_VARIABLE = re.compile(r"(?<![\w-])--([\w-]+)\s*[:\"'`]")
SAYS_SO = re.compile(r"\b(example|demo|sample|invented|fictional|made up)|उदाहरण|डेमो|नमून|काल्पनिक", re.IGNORECASE)


def names_of(others: Iterable[str], like: str, own: str) -> tuple[str, ...]:
    """The names of other companies that must not stand in the site, without words that mean something else too."""
    names = [name.strip() for name in others]
    if re.fullmatch(r"[\w'.&-]{3,20}", like.strip()):
        names.append(like.strip())
    kept = []
    for name in dict.fromkeys(names):
        plain = re.sub(r"\.(com|in|org|net|co|io)$", "", name, flags=re.IGNORECASE)
        if len(plain) > 2 and plain.lower() not in TOO_COMMON and plain.lower() not in own.lower():
            kept.append(plain)
    return tuple(dict.fromkeys(kept))


def named(text: str, names: Iterable[str]) -> list[str]:
    """Which of these names stand in the text."""
    return [name for name in names if re.search(_whole_word(name), text, re.IGNORECASE)]


def cleaned(piece: Piece, names: Iterable[str]) -> Piece:
    """Without the names of others, without fields for secrets, and without anything from other servers."""
    texts = [piece.css, piece.html, piece.js]
    for index, text in enumerate(texts):
        for name in names:
            text = re.sub(_whole_word(name), "others", text, flags=re.IGNORECASE)
        text = INPUT.sub(lambda found: "" if _asks_secret(found[0]) else found[0], text)
        text = ELSEWHERE.sub("", text)
        texts[index] = FAR_PICTURE.sub(lambda found: f"{found[1]}{NOTHING}{found[2]}", text)
    return Piece(*texts, is_whole=piece.is_whole)


def completed(plan: Plan, pieces: Mapping[str, Piece]) -> dict[str, Piece]:
    """With what the footer has to say: that things are examples, where nothing real is sold, and where pictures and
    typefaces come from."""
    made = dict(pieces)
    footer = next((part for part in plan.parts if part.tag == "footer"), None)
    if not footer or footer.id not in made:
        return made
    piece = made[footer.id]
    language = "hi" if plan.language.lower().startswith("hi") else "en"
    lines = []
    if plan.data_jobs and plan.others and not SAYS_SO.search(piece.html):
        lines.append(f"<span>{EXAMPLES[language]}</span>")
    if "credits.html" not in piece.html:
        lines.append(f'<a href="credits.html" style="color:inherit">{escape(words_of(plan)["credits"])}</a>')
    if lines:
        style = "padding-block:14px;font-size:var(--text-s)"
        html = f'{piece.html}\n<p class="wrap row" style="{style}">{" ".join(lines)}</p>'
        made[footer.id] = Piece(piece.css, html, piece.js, piece.is_whole)
    return made


def loose_ends(look: Look, base: str, pieces: Mapping[str, Piece]) -> list[tuple[str, str]]:
    """Names that a part uses and nobody has made, because the writers don't see each other's code: the part, and what
    is wrong. base: the stylesheet that every site has."""
    code = "\n".join(f"{piece.css}\n{piece.html}\n{piece.js}" for piece in pieces.values())
    made = {found.groups() for found in MADE.finditer(code)}
    together = {found[1] for found in MADE_TOGETHER.finditer(code)}
    variables = {*look.values, *MADE_VARIABLE.findall(code), *MADE_VARIABLE.findall(base)}
    found = []
    for id_, piece in pieces.items():
        names = dict.fromkeys(USED.findall(f"{piece.html}\n{piece.js}"))
        found += [
            (id_, f"{kind}.{name} is used here, but nobody defines it")
            for kind, name in names if kind not in together and (kind, name) not in made
        ]
        missing = dict.fromkeys(USED_VARIABLE.findall(f"{piece.css}\n{piece.html}\n{piece.js}"))
        found += [
            (id_, f"The variable --{name} is used here, but it doesn't exist")
            for name in missing if name not in variables and not name.startswith("icon")
        ]
    return found


def problems(plan_names: Iterable[str], files: Mapping[str, str]) -> list[str]:
    """What still isn't as it has to be, in the finished files of the site."""
    found = []
    names = tuple(plan_names)
    for name, text in files.items():
        if name.startswith(("js/base", "css/base", "css/icons")):
            continue
        found += [f"{name} names another company: {other}" for other in named(text, names)]
        found += [f"{name} asks for something secret" for field in INPUT.findall(text) if _asks_secret(field)][:1]
    return found


def _whole_word(name: str) -> str:
    return rf"(?<![\w-]){re.escape(name)}(?!\w)"


def _asks_secret(field: str) -> bool:
    return bool(re.search(r"""type=["']?password""", field, re.IGNORECASE) or SECRET.search(field))
