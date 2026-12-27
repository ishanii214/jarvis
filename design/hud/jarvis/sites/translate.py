"""Puts a finished site into another language. Several translators at once name the texts in a stretch of its code, and
only these are replaced. So it takes seconds, and nothing else can change."""

from __future__ import annotations

import re
import threading
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

from jarvis.sites.pieces import Piece
from jarvis.sites.plan import STEP

AT_ONCE = 14
LONGEST = 4_500
ARROW = "⇒"
FIXED = re.compile(r"\$\{[^{}]*\}|<[^<>]*>")
QUOTES = "\"'`"
# Between these signs a single word is a text and not a part of the code.
BEFORE, BEHIND = f"{QUOTES}>}}", f"{QUOTES}<$"
IN_QUOTES = re.compile(r'"([^"]*)"')
# Right before a place that is the value of an attribute, and the attributes that hold a text for people.
ATTRIBUTE = re.compile(r"""([\w-]+)=(?:["'][^"'<>=]*)?$""")
TOLD = re.compile(
    r"placeholder|title|alt|label|content|textContent|innerText|aria-(label|description|valuetext|placeholder)"
    r"|data-(message|zoom|label|title|text|hint)"
)


@dataclass(frozen=True)
class _Stretch:
    part: str
    kind: str
    code: str


def translated(
    pieces: Mapping[str, Piece], ask: Callable[[str, Callable[[], None]], str], check: Callable[[], None],
    on_done: Callable[[int, int], None],
) -> tuple[dict[str, Piece], dict[str, str]]:
    """The pieces in the new language, and which text has become which. ask: gives a stretch of code to a translator
    and returns the answer; it calls its second argument when the answer begins. check: raises when all of this is to be
    stopped."""
    bundles = _bundles(pieces)
    begun, lock, done = threading.Event(), threading.Lock(), [0]

    def one(number: int) -> list[tuple[_Stretch, dict[str, str]]]:
        # The others can only take the common beginning from the cache once the first answer has begun.
        while number and not begun.wait(0.1):
            check()
        try:
            code = "\n\n".join(f'<code part="{s.part}" kind="{s.kind}">\n{s.code}</code>' for s in bundles[number])
            pairs = read_pairs(ask(code, begun.set))
        finally:
            begun.set()
        with lock:
            done[0] += 1
            on_done(done[0], len(bundles))
        return [(stretch, pairs) for stretch in bundles[number]]

    with ThreadPoolExecutor(AT_ONCE, "site-translator") as pool:
        answers = [answer for some in pool.map(one, range(len(bundles))) for answer in some]
    made: dict[tuple[str, str], str] = {}
    texts: dict[str, str] = {}
    for stretch, pairs in answers:
        place = (stretch.part, stretch.kind)
        made[place] = made.get(place, "") + put_in(stretch.code, pairs)
        texts |= {_bare(old): _bare(new) for old, new in pairs.items()}
    new = dict(pieces)
    for (part, kind), code in made.items():
        new[part] = replace(new[part], **{kind: code.strip()})
    return new, texts


def _bundles(pieces: Mapping[str, Piece]) -> list[list[_Stretch]]:
    """The code in stretches of whole lines, small ones together, so that all translators have about as much to do."""
    bundles: list[list[_Stretch]] = [[]]
    size = 0
    for id_, piece in pieces.items():
        for kind in ("html", "js"):
            for code in _stretches(getattr(piece, kind)):
                if size and size + len(code) > LONGEST:
                    bundles.append([])
                    size = 0
                bundles[-1].append(_Stretch(id_, kind, code))
                size += len(code)
    return [bundle for bundle in bundles if bundle]


def _stretches(code: str) -> Iterator[str]:
    stretch = ""
    for line in code.splitlines(keepends=True):
        if stretch and len(stretch) + len(line) > LONGEST:
            yield stretch
            stretch = ""
        stretch += line
    if stretch:
        yield stretch


def read_pairs(answer: str) -> dict[str, str]:
    """The lines "old ⇒ new" of an answer, as far as they can't do any harm to the code."""
    pairs = {}
    for line in answer.split("\n"):
        old, arrow, new = (side.strip() for side in line.partition(ARROW))
        safe = _safe(old, new) if arrow and old and new else ""
        if safe and safe != old:
            pairs[old] = safe
    return pairs


def _safe(old: str, new: str) -> str:
    """The new text with only those signs of the code that the old one has, or "" if it can't be used."""
    if Counter(FIXED.findall(old)) != Counter(FIXED.findall(new)):
        return ""
    before, behind = old[0] if old[0] in f"{QUOTES}>}}" else "", old[-1] if old[-1] in f"{QUOTES}<{{" else ""
    if not (new.startswith(before) and new.endswith(behind)):
        return ""
    middle = new[len(before) : len(new) - len(behind)]
    pieces = re.split(f"({FIXED.pattern})", middle)
    pieces[::2] = [_without_signs(piece) for piece in pieces[::2]]
    return f"{before}{''.join(pieces)}{behind}" if middle.strip() else ""


def _without_signs(text: str) -> str:
    text = re.sub(r"[<>{}$]|\\(?!n)", "", text)
    return text.replace("'", "’").replace("`", "’").replace('"', "”")


def _bare(text: str) -> str:
    return text.strip(f"{QUOTES}<>{{}} ")


def put_in(code: str, pairs: Mapping[str, str]) -> str:
    """The code with the new texts, in one go, so that no new text is taken for an old one."""
    if not pairs:
        return code
    longest_first = sorted(pairs, key=len, reverse=True)

    def new(found: re.Match[str]) -> str:
        return pairs[found[0]] if _is_text(code, found) else found[0]

    return re.sub("|".join(re.escape(old) for old in longest_first), new, code)


def _is_text(code: str, found: re.Match[str]) -> bool:
    """Whether this place is a text of its own and not the middle of a word or a name in the code."""
    old, before, behind = found[0], code[max(found.start() - 200, 0) : found.start()], code[found.end() :][:20]
    attribute = ATTRIBUTE.search(before)
    if attribute and not TOLD.fullmatch(attribute[1]):
        # A choice in a form is often shown again later just as it stands in its value.
        return attribute[1] == "value" and _bare(old)[:1].isupper()
    if re.match(r"\w", old) and re.search(r"[\w.$#/-]$", before[-1:]):
        return False
    if re.search(r"\w$", old) and re.match(r"[\w(-]", behind[:1]):
        return False
    if re.fullmatch(r"\w+", old):
        return before.rstrip()[-1:] in tuple(BEFORE) and behind.lstrip()[:1] in tuple(BEHIND)
    return True


def tries_in(tries: tuple[tuple[str, str], ...], texts: Mapping[str, str]) -> tuple[str, ...]:
    """The ways through the site with the new labels, as lines of the plan. Those that can't be told in the new language
    are left out: words typed into a search that would find nothing any more, and labels that nobody has named."""
    known = {word for text in texts for word in _words(text)}
    lines = []
    for name, steps in tries:
        made = []
        for step in steps.split(";"):
            found = STEP.match(step)
            said = IN_QUOTES.findall(found[2]) if found else []
            if not found or not said:
                continue
            verb = found[1].lower()
            labels, typed = ([], said) if verb == "open" else (said[:1], said[1:]) if verb == "type" else (said, [])
            finds_nothing = verb == "type" and any(known & set(_words(one)) for one in typed)
            if finds_nothing or any(label not in texts for label in labels):
                break
            made.append(" ".join([verb, *(f'"{texts[one] if one in labels else one}"' for one in said)]))
        else:
            lines.append(f"{name}: {'; '.join(made)}")
    return tuple(lines)


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())
