"""Puts the files of a site together from its plan and what the writers have written, and finds a part in them again.

Each part stands between marks: <!-- part hero --> … <!-- /part hero --> in the page, and a comment of its own in the
stylesheet and the script. They tell a person where to look, and Jarvis which lines to change."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from html import escape

from jarvis.sites.icons import shape_of
from jarvis.sites.look import Look
from jarvis.sites.pieces import Piece, outer_elements
from jarvis.sites.plan import EVERYWHERE, Part, Plan

ATTRIBUTE = re.compile(r"""([\w:-]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s>"']+))?""")
SHARED = "shared"
FONTS, LOOK = "fonts", "look"
WORDS = {
    "en": {
        "skip": "Skip to content", "credits": "Credits", "missing": "This page doesn't exist.", "home": "To the start",
        "pictures": "Pictures", "by": "by", "typefaces": "Typefaces", "back": "Back to the site",
        "drawn": "Drawn for this site", "icons": "Icons",
        "changed": "The pictures were made smaller, some were cropped, and their contrast was adjusted.",
    },
    "hi": {
        "skip": "सीधे मुख्य भाग पर जाएँ", "credits": "आभार", "missing": "यह पेज मौजूद नहीं है।",
        "home": "शुरुआत पर जाएँ", "pictures": "तस्वीरें", "by": "—", "typefaces": "फ़ॉन्ट", "back": "साइट पर वापस",
        "drawn": "इस साइट के लिए बनाई गई", "icons": "आइकन",
        "changed": "तस्वीरें छोटी की गई हैं, कुछ काटी गई हैं और उनका कंट्रास्ट ठीक किया गया है।",
    },
}


@dataclass(frozen=True)
class Credit:
    """Where a picture comes from. Without an address it was drawn by Jarvis."""

    key: str
    title: str
    author: str = ""
    licence: str = ""
    licence_address: str = ""
    address: str = ""


def words_of(plan: Plan) -> dict[str, str]:
    return WORDS.get(plan.language.lower().split("-")[0], WORDS["en"])


def index_page(plan: Plan, look: Look, pieces: Mapping[str, Piece]) -> str:
    words = words_of(plan)
    before, after, dialogs = _everywhere(plan.parts)
    pages = [_page(plan, index, pieces) for index in range(len(plan.pages))]
    if all(page.name != "missing" for page in plan.pages):
        pages.append(
            '<div data-page="missing" data-path="/missing" hidden>\n<div class="wrap section empty">\n'
            f'<h1>{words["missing"]}</h1>\n<a class="btn" href="#/">{words["home"]}</a>\n</div>\n</div>'
        )
    locale = plan.site.get("locale") or plan.language
    head = (
        f'<!doctype html>\n<html lang="{escape(plan.language)}" data-site="{escape(site_id(plan.name))}" '
        f'data-name="{escape(plan.name)}" data-locale="{escape(locale)}" '
        f'data-currency="{escape(plan.site.get("currency") or "INR")}">\n'
    )
    return (
        f"{head}{_head_of(plan, look)}<body>\n"
        f'<a class="skip" href="#content">{words["skip"]}</a>\n\n'
        f"{_join(before, pieces)}"
        f'<main id="content">\n' + "\n".join(pages) + "\n</main>\n\n"
        f"{_join(after, pieces)}{_join(dialogs, pieces)}"
        '<script src="js/base.js"></script>\n<script src="js/data.js"></script>\n<script src="js/site.js"></script>\n'
        "</body>\n</html>\n"
    )


def _head_of(plan: Plan, look: Look) -> str:
    return (
        '<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        f"<title>{escape(plan.name)}</title>\n"
        f'<meta name="description" content="{escape(plan.site.get("tagline", ""))}">\n'
        f'<meta name="theme-color" content="{look.values["bg"]}">\n'
        '<link rel="icon" href="images/icon.svg" type="image/svg+xml">\n'
        '<link rel="stylesheet" href="css/base.css">\n<link rel="stylesheet" href="css/icons.css">\n'
        '<link rel="stylesheet" href="css/style.css">\n</head>\n'
    )


def _everywhere(parts: Sequence[Part]) -> tuple[list[Part], list[Part], list[Part]]:
    """The parts that stand on every page: before the pages, after them, and what opens above them."""
    own = [part for part in parts if part.page == EVERYWHERE]
    footer = next((index for index, part in enumerate(own) if part.tag == "footer"), len(own))
    dialogs = [part for part in own if part.tag == "dialog"]
    return (
        [part for part in own[:footer] if part.tag != "dialog"],
        [part for part in own[footer:] if part.tag != "dialog"],
        dialogs,
    )


def _page(plan: Plan, index: int, pieces: Mapping[str, Piece]) -> str:
    page = plan.pages[index]
    parts = [part for part in plan.parts if part.page == page.name]
    hidden = " hidden" if index else ""
    return (
        f'<div data-page="{page.name}" data-path="{escape(page.path)}" data-title="{escape(page.title)}"{hidden}>\n'
        f"{_join(parts, pieces)}</div>"
    )


def _join(parts: Sequence[Part], pieces: Mapping[str, Piece]) -> str:
    return "".join(part_in_page(part, pieces.get(part.id, Piece()).html) + "\n\n" for part in parts)


def part_in_page(part: Part, html: str) -> str:
    """A part with its root element. If the writer has written that too, what they say about it counts."""
    said, inside = rooted(part, html)
    tag, more = part.tag, ""
    if tag == "dialog" and holds_dialogs(inside):
        # A dialog inside of one that is closed would never be seen.
        tag, more = "div", ' style="display:contents"'
        name, classes = "", [part.id]
    else:
        id_ = said.pop("id", "") or (part.id if tag == "dialog" else part.anchor)
        name = f' id="{id_}"' if id_ and not re.search(rf"""\bid=["']?{re.escape(id_)}["'\s>]""", inside) else ""
        classes = list(dict.fromkeys([part.id, *said.pop("class", "").split()]))
        if tag == "dialog" and not {"modal", "drawer"} & set(classes):
            classes += _kind_of(part)
        said.pop("data-part", None)
        more = "".join(f' {name_}="{value}"' if value else f" {name_}" for name_, value in said.items())
    return (
        f'<!-- part {part.id} -->\n<{tag}{name} class="{" ".join(classes)}" data-part="{part.id}"{more}>\n'
        f"{inside}\n</{tag}>\n<!-- /part {part.id} -->"
    )


def _kind_of(part: Part) -> list[str]:
    """How a dialog opens, from what the plan says about it."""
    kind = ["modal" if re.search(r"\bmodal\b|\bpop-?up\b", part.about, re.IGNORECASE) else "drawer"]
    return kind + (["sheet"] if re.search(r"\bsheet\b", part.about, re.IGNORECASE) else [])


def rooted(part: Part, html: str) -> tuple[dict[str, str], str]:
    """The attributes of the root element, if the writer has written that too, and what is inside of it."""
    outer = outer_elements(html)
    if len(outer) != 1 or outer[0].tag != part.tag:
        return {}, html
    root = outer[0]
    said = {name.lower(): value.strip("\"'") for name, value in ATTRIBUTE.findall(root.start[1 + len(root.tag) : -1])}
    is_root = part.tag in ("dialog", "header", "footer") or part.id in (said.get("data-part"), said.get("id"))
    if not is_root and part.id not in said.get("class", "").split():
        return {}, html
    return said, root.inside.strip()


def holds_dialogs(html: str) -> bool:
    return any(element.tag == "dialog" for element in outer_elements(html))


def style_sheet(plan: Plan, look: Look, faces: str, pieces: Mapping[str, Piece]) -> str:
    blocks = [style_block(FONTS, faces), style_block(LOOK, look.stylesheet())]
    ids = [SHARED, *(part.id for part in plan.parts)]
    blocks += [style_block(id_, pieces[id_].css) for id_ in ids if id_ in pieces and pieces[id_].css]
    return "\n".join(blocks)


def style_block(id_: str, css: str) -> str:
    return f"/* ==== part {id_} ==== */\n{css.strip()}\n"


def site_script(plan: Plan, pieces: Mapping[str, Piece]) -> str:
    ids = [SHARED, *(part.id for part in plan.parts)]
    blocks = [script_block(id_, pieces[id_].js) for id_ in ids if id_ in pieces and pieces[id_].js]
    return "\n".join(['"use strict";\n', *blocks])


def script_block(id_: str, js: str) -> str:
    call = "shared(() => {" if id_ == SHARED else f'part("{id_}", (root) => {{'
    return f"/* ==== part {id_} ==== */\n{call}\n{js.strip()}\n}});\n"


def data_script(plan: Plan, pieces: Mapping[str, Piece]) -> str:
    blocks = [data_block(job.id, pieces[job.id].js) for job in plan.data_jobs if job.id in pieces]
    return "\n".join(["const DATA = {};\n", *blocks])


def data_block(id_: str, js: str) -> str:
    """In braces, so that a helper of one block doesn't meet one with the same name in another."""
    return f"/* ==== part {id_} ==== */\n{{\n{js.strip()}\n}}\n"


def credits_page(plan: Plan, look: Look, credits: Sequence[Credit]) -> str:
    words = words_of(plan)
    lines = []
    for credit in credits:
        title = escape(credit.title)
        if not credit.address:
            lines.append(f"<li>{title}: {words['drawn']}</li>")
            continue
        licence = escape(credit.licence)
        if credit.licence_address:
            licence = f'<a href="{escape(credit.licence_address)}" rel="noopener">{licence}</a>'
        author = f" {words['by']} {escape(credit.author)}" if credit.author else ""
        lines.append(f'<li><a href="{escape(credit.address)}" rel="noopener">{title}</a>{author}, {licence}</li>')
    fonts = " · ".join(dict.fromkeys((look.display.name, look.body.name)))
    pictures = ""
    if lines:
        pictures = f"<h2>{words['pictures']}</h2>\n<ul>\n" + "\n".join(lines) + f"\n</ul>\n<p>{words['changed']}</p>\n"
    return (
        f'<!doctype html>\n<html lang="{escape(plan.language)}">\n'
        f"{_head_of(plan, look).replace('</title>', f' · {words['credits']}</title>')}"
        f'<body>\n<main class="wrap narrow section prose">\n<p><a href="index.html">← {words["back"]}</a></p>\n'
        f"<h1>{words['credits']}</h1>\n{pictures}"
        f"<h2>{words['typefaces']}</h2>\n<p>{escape(fonts)} (SIL Open Font License, fontsource.org)</p>\n"
        f"<h2>{words['icons']}</h2>\n<p>Lucide (ISC License, lucide.dev)</p>\n</main>\n</body>\n</html>\n"
    )


def site_id(name: str) -> str:
    """A name for the storage of the browser. Hindi names have no Latin letters, so they become a number."""
    plain = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return plain or f"site-{sum(ord(sign) * (index + 1) for index, sign in enumerate(name))}"


def mark_picture(plan: Plan, look: Look) -> str:
    """The small sign for the tab of the browser."""
    values = look.values
    radius = 9 if values["radius"] != "0px" else 0
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
        f'<rect width="40" height="40" rx="{radius}" fill="{values["brand"]}"/>'
        f'<g transform="translate(8 8)" fill="none" stroke="{values["on-brand"]}" stroke-width="2.2" '
        f'stroke-linecap="round" stroke-linejoin="round">{shape_of(plan.site.get("mark") or "sparkles")}</g></svg>\n'
    )


# ---- finding a part again ----


def _place(text: str, id_: str) -> tuple[int, int] | None:
    """Where the block of a part begins and ends in a page, a stylesheet or a script."""
    page = re.search(rf"<!-- part {re.escape(id_)} -->\n.*?\n<!-- /part {re.escape(id_)} -->", text, re.DOTALL)
    if page:
        return page.span()
    begins = rf"^/\* ==== part {re.escape(id_)} ==== \*/\n"
    block = re.search(rf"{begins}.*?(?=^/\* ==== part |\Z)", text, re.DOTALL | re.MULTILINE)
    return block.span() if block else None


def html_in(index: str, part: Part) -> str:
    """What stands inside the root element of a part, and that element too if there is something special about it."""
    place = _place(index, part.id)
    if not place:
        return ""
    block = index[place[0] : place[1]]
    whole = block.partition("-->\n")[2].rpartition("\n<!-- /part")[0]
    inside = whole.partition(">\n")[2].rpartition("\n</")[0].strip()
    return inside if part_in_page(part, inside) == block else whole


def css_in(style: str, id_: str) -> str:
    place = _place(style, id_)
    return style[place[0] : place[1]].partition("*/\n")[2].strip() if place else ""


def script_in(script: str, id_: str) -> str:
    """The script of a part without the function around it."""
    return css_in(script, id_).partition("=> {\n")[2].removesuffix("});").strip()


def data_in(data: str, id_: str) -> str:
    return css_in(data, id_).removeprefix("{").removesuffix("}").strip()


def part_at(text: str, line: int) -> str:
    """The part to which a line of a file belongs."""
    before = "\n".join(text.split("\n")[:line])
    marks = re.findall(r"(?:/\* ==== part|<!-- part) ([a-z0-9-]+) (?:====|-->)", before)
    return marks[-1] if marks else ""
