"""A site as Jarvis works on it: its plan, its look and the code of its parts. The files are made from that, and it
can be read from the files again, with whatever the owner has changed in them."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from jarvis.sites import assemble, icons
from jarvis.sites.assemble import SHARED, Credit
from jarvis.sites.look import Look, look_of
from jarvis.sites.pieces import Piece
from jarvis.sites.plan import Plan, read_plan

if TYPE_CHECKING:
    from jarvis.sites.shelf import Notes

BASE = Path(__file__).parent / "base"
INDEX, CREDITS = "index.html", "credits.html"
STYLE, SCRIPT, DATA = "css/style.css", "js/site.js", "js/data.js"


@dataclass
class Draft:
    """faces: the rules for its typefaces. pieces: by the id of the part, of the data job, or "shared"."""

    plan: Plan
    look: Look
    pieces: dict[str, Piece] = field(default_factory=dict)
    credits: list[Credit] = field(default_factory=list)
    faces: str = ""

    def files(self) -> dict[str, str | bytes]:
        """All files but the pictures and the typefaces."""
        plan, look, pieces = self.plan, self.look, self.pieces
        code = [text for piece in pieces.values() for text in (piece.html, piece.js)]
        return {
            INDEX: assemble.index_page(plan, look, pieces),
            CREDITS: assemble.credits_page(plan, look, self.credits),
            "css/base.css": (BASE / "base.css").read_bytes(),
            "css/icons.css": icons.stylesheet(icons.used_in(code)),
            "css/icons-licence.txt": (BASE / "icons-LICENSE.txt").read_bytes(),
            STYLE: assemble.style_sheet(plan, look, self.faces, pieces),
            "js/base.js": (BASE / "base.js").read_bytes(),
            DATA: assemble.data_script(plan, pieces),
            SCRIPT: assemble.site_script(plan, pieces),
            "images/icon.svg": assemble.mark_picture(plan, look),
        }

    def ids(self) -> list[str]:
        """Everything that has code of its own, in the order in which the scripts run."""
        plan = self.plan
        shared = [SHARED] if plan.has_shared or SHARED in self.pieces else []
        return [*(job.id for job in plan.data_jobs), *shared, *(part.id for part in plan.parts)]

    def missing(self) -> list[str]:
        """What the plan wants and nobody has written yet."""
        return [id_ for id_ in self.ids() if id_ not in self.pieces or self.pieces[id_].is_empty]

    def about(self, notes: Notes) -> Notes:
        """The notes, brought up to how the site is now."""
        notes.title = self.plan.name
        notes.plan = self.plan.text
        notes.language = self.plan.language
        notes.credits = [asdict(credit) for credit in self.credits]
        return notes


def read_draft(root: Path, notes: Notes) -> Draft | None:
    """A site from its folder. None when it isn't one that Jarvis has built, or no longer looks like one."""
    plan = read_plan(notes.plan)
    if not plan.is_usable:
        return None
    try:
        files = (INDEX, STYLE, SCRIPT, DATA)
        texts = {name: (root / name).read_text(encoding="utf-8", errors="replace") for name in files}
    except OSError:
        return None
    pieces = {job.id: Piece(js=assemble.data_in(texts[DATA], job.id), is_whole=True) for job in plan.data_jobs}
    html = {part.id: assemble.html_in(texts[INDEX], part) for part in plan.parts}
    for id_ in (SHARED, *html):
        css, js = assemble.css_in(texts[STYLE], id_), assemble.script_in(texts[SCRIPT], id_)
        piece = Piece(css=css, html=html.get(id_, ""), js=js, is_whole=True)
        if not piece.is_empty:
            pieces[id_] = piece
    if not any(piece.html for piece in pieces.values()):
        return None
    return Draft(
        plan=plan, look=look_of(plan.look, plan.language), pieces=pieces, credits=_credits(notes.credits),
        faces=assemble.css_in(texts[STYLE], assemble.FONTS),
    )


def _credits(kept: list[dict[str, str]]) -> list[Credit]:
    names = Credit.__dataclass_fields__
    return [Credit(**{name: str(one[name]) for name in names if name in one}) for one in kept if one.get("key")]


def as_text(pieces: Mapping[str, Piece], ids: list[str]) -> str:
    """The code of some parts as Claude gets to see it, with the names that it uses for changes."""
    blocks = []
    for id_ in ids:
        piece = pieces.get(id_, Piece())
        for kind in ("css", "html", "js"):
            code = getattr(piece, kind)
            if code:
                blocks.append(f'<code part="{id_}" kind="{kind}">\n{code}\n</code>')
    return "\n\n".join(blocks)
