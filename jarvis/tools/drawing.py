"""Drawing pictures: posters, invitations, cards, logos and diagrams. How that is done is in jarvis\\drawing."""

from __future__ import annotations

import itertools
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Literal

from jarvis import log
from jarvis.brain.tool import tool
from jarvis.drawing.drawings import Order
from jarvis.drawing.notes import Notes, digest_of
from jarvis.drawing.sizes import size_of
from jarvis.errors import ToolFailed
from jarvis.safety.files import ending, resolve
from jarvis.store import SaveError
from jarvis.tools.documents import file_card, new_file, opened, save
from jarvis.tools.files import pictures_of_owner
from jarvis.tools.paths import size_text

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from jarvis.drawing.drawings import Drawings, Drawn
    from jarvis.insets import Inset
    from jarvis.tools.documents import NewFile
    from jarvis.tools.registry import Services

KINDS = {".png": "picture", ".jpg": "picture", ".jpeg": "picture", ".pdf": "PDF"}
WRONG_ENDING = "The path has to end in .png, .jpg or .pdf."
MOST_PICTURES = 6

numbers = itertools.count(1)


def tools(s: Services) -> list[Any]:
    @tool
    def draw_picture(
        wish: str,
        path: str,
        size: str = "",
        like: str = "",
        pictures: list[str] = [],
        replace: bool = False,
        show: bool = True,
    ) -> str:
        """Draw a picture and open it for the owner: a poster, invitation, greeting card, logo, sticker, banner, sign, certificate, menu, visiting card, infographic, diagram or illustration. It comes out as a design with drawn shapes and real letters in any language, never like a photo. That takes a few minutes, so first say in a few words that you are on it.

        Args:
            wish: What it is for, every word, name, date, place and number that has to be on it, and what the owner has said about style, colours and language. The artist knows nothing else of this conversation.
            path: The full path, or one that starts with Desktop, Documents, Downloads, Pictures, Music or Videos. Take Pictures if the owner names no place. The ending says the kind: .png for most, .jpg for a small file, .pdf for printing.
            size: portrait for an invitation or a post on the phone, story for a status, square, wide, a4, a4_wide, card for a visiting card, logo for one with nothing behind it, or pixels such as 1500x500. Empty is portrait, or with like the size of that one.
            like: The path of a picture that you have drawn, for another version of it, such as in another size, in another language or for somebody else. wish then says only what is different.
            pictures: Paths of pictures that have to be in it, such as a photo or a logo of the owner's.
            replace: true to put it in the place of a file that is there. A backup is kept.
            show: false if it needn't be opened, such as when several are made at once.
        """
        drawings = _drawings(s)
        if not wish.strip():
            raise ToolFailed("What is to be drawn? Say it in wish.")
        model = _known(s, drawings, like) if like.strip() else None
        chosen = size_of(size.strip() or (model.size if model else "portrait"))
        new = new_file(s, path, KINDS, WRONG_ENDING, replace)
        insets = _insets(s, [*(model.pictures if model else ()), *pictures])
        _ask(s, "draw_picture", new, wish)
        order = Order(wish, chosen, ending(new.target.path), insets, model.pages[-1] if model else "")
        return _finish(s, drawings, new, order, [], show)

    @tool
    def change_drawing(
        change: str, path: str = "", pictures: list[str] = [], kind: Literal["change", "take_back"] = "change"
    ) -> str:
        """Change a picture that you have drawn: its words, colours, drawing or arrangement. Everything else stays as it is, and the new version takes the place of the old one, which is kept as a backup. For another size or a second version use draw_picture with like.

        Args:
            change: What should be different, with everything the owner has said about it. Empty for take_back.
            path: The file. Leave it out for the picture that was drawn last.
            pictures: Paths of more pictures that have to be in it.
            kind: take_back puts it back as it was before the last change.
        """
        drawings = _drawings(s)
        known = _known(s, drawings, path)
        takes_back = kind == "take_back"
        if takes_back and len(known.pages) < 2:
            raise ToolFailed("There is no change of this drawing to take back.")
        if not takes_back and not change.strip():
            raise ToolFailed("What should be different? Say it in change.")
        file = path.strip() or known.path
        target = resolve(file, s.paths).path
        if digest_of(target) == known.digest:
            # Nobody has touched it since, so nothing of the owner's is lost.
            s.own_files.note(target, target.read_bytes())
        new = new_file(s, file, KINDS, WRONG_ENDING, True)
        insets = _insets(s, [*known.pictures, *pictures])
        _ask(s, "change_drawing", new, change or "As it was before the last change")
        before = known.pages[-2 if takes_back else -1]
        order = Order("" if takes_back else change, size_of(known.size), ending(target), insets, before, True)
        return _finish(s, drawings, new, order, known.pages[:-2] if takes_back else known.pages, True)

    return [draw_picture, change_drawing]


def _drawings(s: Services) -> Drawings:
    if s.drawings is None:
        raise ToolFailed("Nothing can be drawn in this run.")
    return s.drawings


def _known(s: Services, drawings: Drawings, path: str) -> Notes:
    """What is known of a drawing, or of the last one without a path."""
    if not path.strip():
        if last := drawings.portfolio.last():
            return last
        raise ToolFailed("You haven't drawn anything yet. draw_picture does that.")
    target = resolve(path, s.paths)
    if found := drawings.portfolio.find(target.path):
        return found
    raise ToolFailed(
        f"{target.path} isn't one of your drawings, or it is too long ago. edit_picture can cut, turn and write on any "
        "picture. draw_picture makes a new one, and can put this one into it."
    )


def _insets(s: Services, paths: list[str]) -> tuple[Inset, ...]:
    """The owner's pictures, after the rules or the owner have allowed that Claude sees them."""
    paths = list(dict.fromkeys(paths))
    if len(paths) > MOST_PICTURES:
        raise ToolFailed(f"Only {MOST_PICTURES} pictures fit into one drawing.")
    return tuple(pictures_of_owner(s, "draw_picture", paths))


def _ask(s: Services, tool_name: str, new: NewFile, wish: str) -> None:
    """Before it is drawn, because that takes a while and costs something."""
    kind = KINDS[ending(new.target.path)]
    s.require(new.ruling, lambda level: file_card(s, tool_name, level, new, kind, "What is drawn", wish))


def _finish(s: Services, drawings: Drawings, new: NewFile, order: Order, before: list[str], show: bool) -> str:
    """before: the pages of the drawing so far."""
    with _stages(s, new.target.path.name) as tell:
        drawn = drawings.make(order, s.token, tell)
        done = save(s, new, drawn.data)
    _keep(drawings, new, order, drawn, before)
    points = f"{order.size.across} x {order.size.down} pixels, " if order.ending != ".pdf" else ""
    lines = [f"{done} ({points}{size_text(len(drawn.data))})"]
    if show:
        lines.append(opened(s, new.target))
    # Words from the owner's pictures could stand in it, and nothing marks them there.
    if drawn.about and not order.insets:
        lines.append(f"What can be seen on it: {drawn.about}")
    return " ".join(lines)


def _keep(drawings: Drawings, new: NewFile, order: Order, drawn: Drawn, before: list[str]) -> None:
    pages = [*before, drawn.page]
    pictures = [inset.path for inset in order.insets]
    path = new.target.path
    try:
        drawings.portfolio.keep(Notes(str(path), digest_of(path), order.size.name, pages, pictures))
    except (SaveError, OSError):
        # The picture itself is there. Only a later change won't work.
        log.event("drawing", kept=False)


@contextmanager
def _stages(s: Services, name: str) -> Iterator[Callable[[str], None]]:
    """A line in the activity list that says what is going on."""
    line = {"type": "step", "id": f"drawing-{next(numbers)}", "label": "Drawing"}
    began, status, stage = time.monotonic(), "failed", ""

    def show(detail: str, status: str) -> None:
        s.emit(line | {"detail": detail, "status": status, "seconds": round(time.monotonic() - began, 1)})

    def tell(now: str) -> None:
        nonlocal stage
        stage = now
        show(f"{name}: {now}", "running")

    try:
        yield tell
        status = "done"
    finally:
        if s.token.is_set:
            status = "stopped"
        show(name if status == "done" else f"{name}: {stage}", status)
