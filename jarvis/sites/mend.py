"""Looks a finished site over and puts right what is wrong: the hidden browser finds what doesn't work and takes
pictures, Claude judges each page by them and by its code, and its changes are written to the disk at once."""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from jarvis import log
from jarvis.errors import ToolFailed
from jarvis.sites import guard, prompts
from jarvis.sites.assemble import SHARED
from jarvis.sites.checker import EVERYTHING, LOOKS, WAYS, Checker, Problem, Report, loose_ends
from jarvis.sites.crew import said, shown
from jarvis.sites.draft import Draft, as_text
from jarvis.sites.edits import apply, read_changes
from jarvis.sites.photos import colours_for, fill_in
from jarvis.sites.plan import EVERYWHERE
from jarvis.sites.shelf import write_files

if TYPE_CHECKING:
    from jarvis.sites.crew import Crew
    from jarvis.sites.edge import Browser
    from jarvis.sites.study import Original

REVIEW_EFFORT = "low"
MEND_EFFORT = "medium"
AT_ONCE = 8
MOST_TOLD = 24
# Claude sees pictures that are longer than this smaller, and then can't read them any more.
TALLEST, GAP = 1_900, 24


class Mender:
    """on_change: runs after the files on the disk have changed. ask_first: the block that all calls about this site
    begin with. original: the site that this one has to look like."""

    def __init__(
        self, draft: Draft, root: Path, address: str, crew: Crew, ask_first: dict, names: tuple[str, ...],
        on_change: Callable[[], None], original: Original | None = None, is_theirs: bool = False,
    ) -> None:
        self.draft = draft
        self._root = root
        self._address = address
        self._crew = crew
        self._ask_first = ask_first
        self._names = names
        self._on_change = on_change
        self._original = original
        self._is_theirs = is_theirs
        self._lock = threading.Lock()

    def look_over(self, browser: Browser, on_judged: Callable[[], None] = lambda: None) -> Report:
        """The whole of it: a look at every page and the repairs, then a look at whether they have worked. on_judged
        runs between the two. Returns what is still wrong."""
        changed, report = self._reviewed(browser)
        if self._unreadable(report):
            # Without its scripts, the site shows nothing that could be judged.
            self._mend(report.problems)
            changed, report = self._reviewed(browser)
        changed |= self._mend([problem for problem in report.problems if self._is_nobodys(problem)])
        on_judged()
        if changed and self._original:
            # What is large hides what is small. The second look at the original finds the rest.
            again, report = self._reviewed(browser)
            changed |= again
        if changed:
            report = self._checked(browser, (WAYS, LOOKS), self._pages_of(changed))
            if report.problems and self._mend(report.problems):
                report = self._checked(browser, (WAYS,))
        log.event("site", left=len(report.problems))
        return report

    def look_after(self, browser: Browser | None, complaints: list[Problem]) -> None:
        """Puts right what the page has complained about and what the code shows, and with a browser also what a walk
        through the site finds."""
        if not browser:
            complaints = [*complaints, *loose_ends(self.draft)]
        else:
            complaints = self._checked(browser, (WAYS, LOOKS)).problems
            if self._mend(complaints):
                complaints = self._checked(browser, (WAYS,)).problems
        self._mend(complaints)

    def _reviewed(self, browser: Browser) -> tuple[set[str], Report]:
        """Goes through the whole site, while each page that has been seen is judged already. Returns what has
        changed."""
        first = self._first()
        reviews: list[Future[set[str]]] = []
        with ThreadPoolExecutor(AT_ONCE, "site-editor") as pool:
            def on_page(page: str, report: Report) -> None:
                reviews.append(pool.submit(self._review_page, page, report, first))

            report = self._checked(browser, on_page=on_page)
            return set().union(*(review.result() for review in reviews)), report

    def _checked(
        self, browser: Browser, what: tuple[str, ...] = EVERYTHING, pages: set[str] | None = None,
        on_page: Callable[[str, Report], None] | None = None,
    ) -> Report:
        """With on_page also takes pictures."""
        checker = Checker(browser, self._address, self.draft, on_page or (lambda *_: None))
        report = checker.run(what, pages, with_shots=on_page is not None)
        if report.missing:
            fill_in(report.missing, self._root / "images", colours_for(self.draft.look))
        return report

    def _unreadable(self, report: Report) -> bool:
        return any("can't be read" in problem.text for problem in report.problems)

    def _is_nobodys(self, problem: Problem) -> bool:
        """Whether no reviewer of a page gets to see it."""
        return problem.part not in {part.id for part in self.draft.plan.parts}

    # ---- the pages, by their pictures ----

    def _parts_of(self, page: str) -> list[str]:
        """What the reviewer of a page may change. What stands on every page belongs to the first one."""
        plan = self.draft.plan
        own = [part.id for part in plan.parts if part.page == page]
        everywhere = [part.id for part in plan.parts if part.page == EVERYWHERE]
        return [*everywhere, *own] if page == plan.pages[0].name else own

    def _pages_of(self, parts: set[str]) -> set[str] | None:
        """The pages on which these parts stand, or None for all of them."""
        pages = {part.id: part.page for part in self.draft.plan.parts}
        found = {pages.get(id_, EVERYWHERE) for id_ in parts}
        return None if EVERYWHERE in found else found

    def _first(self) -> list[dict]:
        """What all calls of a round begin with, so that it comes from the cache: the plan, and the code that all parts
        use."""
        code = as_text(self.draft.pieces, [SHARED])
        return [self._ask_first, said(f"What all parts share:\n\n{code}", stays=True)] if code else [self._ask_first]

    def _review_page(self, page: str, report: Report, first: list[dict]) -> set[str]:
        parts = self._parts_of(page)
        if not parts:
            return set()
        text = prompts.REVIEW_PROMPT.format(
            page=page, parts=", ".join(parts), found=_list_of(report.of(set(parts))),
            code=as_text(self.draft.pieces, parts), form=prompts.EDIT_FORMAT,
        )
        shots = [shown(folded(shot.jpeg)) for shot in report.shots if shot.page == page]
        if self._original:
            text = self._compared(page, report.measures.get(page, "")) + text
            shots = [*(shown(folded(shot)) for shot in self._shots_of_original(page)), *shots]
        try:
            answer = self._crew.ask([*first, *shots, said(text)], REVIEW_EFFORT)
        except ToolFailed:
            return set()
        return self._put_in(answer, set(parts))

    def _shots_of_original(self, page: str) -> list[bytes]:
        """For the first page its counterpart, for the others all that Jarvis has seen of the others."""
        assert self._original
        first, *others = self._original.pages
        if page == self.draft.plan.pages[0].name or not others:
            return [shot for shot in (first.large, first.phone) if shot]
        return [other.large for other in others]

    def _compared(self, page: str, ours: str) -> str:
        """What the reviewer of a page is told about the original."""
        assert self._original
        first, *others = self._original.pages
        is_first = page == self.draft.plan.pages[0].name or not others
        if is_first:
            shown_ = "its first page on a large screen and on a phone"
        else:
            shown_ = (
                f"other pages of it ({', '.join(other.address for other in others)}); take the one that is of the same "
                "kind as ours, and if none is, what they have in common"
            )
        whose = "The owner's own texts and pictures are in both" if self._is_theirs else (
            "Its name, mark, texts and photos are others on purpose"
        )
        return prompts.COMPARE_PROMPT.format(
            count=len(self._shots_of_original(page)), shown=shown_, whose=whose, original=self._original.measures(),
            ours=f"And these are those of our page now:\n{ours}\n\n" if ours else "",
        )

    # ---- what doesn't work ----

    def _mend(self, problems: list[Problem]) -> set[str]:
        """One call for all parts that have problems, because one cause often shows in several of them."""
        if not problems:
            return set()
        there = self.draft.pieces
        parts = [id_ for id_ in self.draft.ids() if any(problem.part == id_ for problem in problems)]
        known = [id_ for id_ in dict.fromkeys([*parts, SHARED]) if id_ in there] or list(there)
        code = as_text(there, [id_ for id_ in known if id_ != SHARED])
        text = prompts.MEND_PROMPT.format(
            found=_list_of(problems), parts=", ".join(known), code=code, form=prompts.EDIT_FORMAT
        )
        try:
            answer = self._crew.ask([*self._first(), said(text)], MEND_EFFORT)
        except ToolFailed:
            return set()
        return self._put_in(answer, set(known))

    def _put_in(self, answer: str, allowed: set[str]) -> set[str]:
        """Takes over the changes of an answer, and returns the parts that are different now."""
        edits = tuple(edit for edit in read_changes(answer).edits if edit.part in allowed)
        with self._lock:
            made, failed = apply(self.draft.pieces, edits)
            changed = {id_ for id_, piece in made.items() if piece != self.draft.pieces.get(id_)}
            log.event("site-mended", edits=len(edits), missed=len(failed), parts=len(changed))
            if not changed:
                return set()
            for id_ in changed:
                made[id_] = guard.cleaned(made[id_].sound(), self._names)
            self.draft.pieces = guard.completed(self.draft.plan, made)
            write_files(self._root, self.draft.files())
        self._on_change()
        return changed


def folded(jpeg: bytes) -> bytes:
    """A long page as columns next to each other."""
    from PIL import Image

    page = Image.open(BytesIO(jpeg))
    if page.height <= TALLEST:
        return jpeg
    columns = -(-page.height // TALLEST)
    sheet = Image.new("RGB", (columns * (page.width + GAP) - GAP, TALLEST), "#808080")
    for column in range(columns):
        top = column * TALLEST
        piece = page.crop((0, top, page.width, min(top + TALLEST, page.height)))
        sheet.paste(piece, (column * (page.width + GAP), 0))
    file = BytesIO()
    sheet.save(file, "JPEG", quality=76)
    return file.getvalue()


def _list_of(problems: list[Problem]) -> str:
    if not problems:
        return "The machine has found nothing."
    lines = [f"- {f'{problem.part}: ' if problem.part else ''}{problem.told()}" for problem in problems[:MOST_TOLD]]
    return "What the machine has found:\n" + "\n".join(lines)
