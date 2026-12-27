"""Changes a finished site: small things as edits that are there at once, larger ones by several writers at the same
time."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from jarvis import log
from jarvis.errors import ToolFailed
from jarvis.sites import guard, prompts
from jarvis.sites.build import Tools, get_fonts, get_photos, photo_finder
from jarvis.sites.crew import said
from jarvis.sites.draft import Draft, as_text, read_draft
from jarvis.sites.edits import Changes, apply, merged_plan, read_changes
from jarvis.sites.look import look_of
from jarvis.sites.plan import Plan, read_plan
from jarvis.sites.shelf import write_files
from jarvis.sites.translate import translated, tries_in
from jarvis.sites.writers import DATA, PART, SHARED, Job, Writers, job_for

if TYPE_CHECKING:
    from jarvis.sites.look import Look
    from jarvis.sites.preview import Stage
    from jarvis.sites.shelf import Notes

EFFORT = "low"
# One of them may be needed to ask for the code of more parts.
TRIES = 3


class Change:
    """One wish of the owner about a site that is there. After run(), say is a sentence about what is different, and
    is_large tells whether much of it is new."""

    def __init__(self, wish: str, language: str, root: Path, stage: Stage, tools: Tools) -> None:
        self.wish = wish
        self.say = ""
        self.is_large = False
        self._language = language
        self.root = root
        self._stage = stage
        self._tools = tools
        self.notes: Notes = tools.shelf.notes(root)
        draft = read_draft(root, self.notes)
        if not draft:
            raise ToolFailed("Jarvis hasn't built this website itself, or its files no longer fit together.")
        self.draft: Draft = draft

    @property
    def common(self) -> dict:
        """The block with which all requests about this site begin."""
        return said(prompts.common_message(self.notes.wish, self.draft.plan.text), stays=True)

    def run(self) -> None:
        self._stage.tell("phase", phase="changing", text="Changing your website")
        changes = self._asked()
        # Not before: when Claude's answer can't be used, there is nothing to take back.
        self._tools.shelf.keep_version(self.root)
        self.say = changes.say
        before = self.draft.plan
        rewrite = dict(changes.rewrite)
        if changes.plan:
            self._take_plan(changes)
        self.draft.pieces, failed = apply(self.draft.pieces, changes.edits)
        for edit in failed:
            # What couldn't be found is written anew with the whole wish in view.
            if edit.part in self.draft.pieces:
                rewrite.setdefault(edit.part, self.wish)
        self._write(rewrite, {id_ for id_ in self.draft.missing()})
        if changes.translate:
            self._translate(changes.translate, "tries" in changes.plan)
        log.event("site-change", edits=len(changes.edits), missed=len(failed), rewritten=len(rewrite))
        self.is_large = bool(rewrite or changes.translate) or before.parts != self.draft.plan.parts
        self.save()
        self._visit([edit.part for edit in changes.edits] + list(rewrite), before)

    def _asked(self) -> Changes:
        """What Claude wants to change. All of the code of a large site would be slow and dear, so it only gets to see
        the parts that the wish names, and those that it asks for."""
        draft = self.draft
        known = _named(draft.plan, self.wish)
        for _ in range(TRIES):
            code = as_text(draft.pieces, [id_ for id_ in draft.ids() if id_ in known])
            message = prompts.change_message(self.wish, self._language, code)
            changes = read_changes(self._tools.crew.ask([self.common, said(message)], EFFORT))
            more = (set(changes.show) | {edit.part for edit in changes.edits}) & set(draft.pieces) - known
            if more:
                known |= more
            elif changes.is_whole and not changes.is_empty:
                return changes
            elif changes.say:
                raise ToolFailed(changes.say)
        raise ToolFailed("The change came out unusable.")

    def _take_plan(self, changes: Changes) -> None:
        """The new plan, and what follows from it: colours, typefaces, photos, and parts that are gone."""
        draft, tools = self.draft, self._tools
        plan = read_plan(merged_plan(draft.plan.text, changes.plan))
        if not plan.is_usable:
            raise ToolFailed("The change of the plan came out unusable.")
        old = draft.plan
        look = look_of(plan.look, plan.language)
        if _type_of(look, plan) != _type_of(draft.look, old):
            draft.faces = get_fonts(look, plan.language, self.root, tools)
        draft.plan, draft.look = plan, look
        there = {picture.key for picture in old.pictures}
        new = tuple(picture for picture in plan.pictures if picture.key not in there)
        if new:
            searches = tuple(words for words in plan.searches if words not in old.searches) or plan.searches
            sought = replace(plan, searches=searches)
            found = get_photos(photo_finder(tools), sought, new, look, self.root, self._stage)
            draft.credits = [*draft.credits, *found]
        ids = set(draft.ids())
        draft.pieces = {id_: piece for id_, piece in draft.pieces.items() if id_ in ids}

    def _write(self, rewrite: dict[str, str], missing: set[str]) -> None:
        draft = self.draft
        known = {id_: task for id_, task in rewrite.items() if id_ in draft.pieces and id_ not in missing}
        jobs = [self._again(id_, task) for id_, task in known.items()] + [job_for(draft, id_) for id_ in missing]
        if not jobs:
            return
        before = dict(draft.pieces)
        # What is written now is for parts that the page may not have yet, so it has to know them first.
        if missing:
            write_files(self.root, draft.files())
            self._stage.reload()
            place = next((part.id for part in draft.plan.parts if part.id in missing), "")
            if place:
                self._stage.tell("visit", part=place, at=round(time.time(), 2))

        def on_done(done: int, of: int) -> None:
            text = f"Changing: {done} of {of} parts are done"
            self._stage.tell("phase", phase="changing", text=text, share=done / max(of, 1))

        names = tuple(self.notes.others)
        common = said(prompts.common_message(self.notes.wish, draft.plan.text), stays=True)
        writers = Writers(
            draft, self._stage, self._tools.crew, names, on_done, self._tools.token, common, is_new=False
        )
        writers.write(jobs)
        for id_ in known:
            # Rather the old one than half of a new one.
            if not draft.pieces[id_].is_whole:
                draft.pieces[id_] = before[id_]

    def _translate(self, language: str, has_tries: bool) -> None:
        """All texts in the code, and the ways through the site, which name the labels."""
        draft, tools = self.draft, self._tools

        def ask(code: str, on_start: Callable[[], None]) -> str:
            text = prompts.TRANSLATE_PROMPT.format(language=language, code=code)
            return tools.crew.ask([self.common, said(text)], EFFORT, on_start=on_start)

        def on_done(done: int, of: int) -> None:
            text = f"Translating: {done} of {of} stretches are done"
            self._stage.tell("phase", phase="changing", text=text, share=done / of)

        draft.pieces, texts = translated(draft.pieces, ask, tools.token.check, on_done)
        if not has_tries:
            ways = tries_in(draft.plan.tries, texts)
            draft.plan = read_plan(merged_plan(draft.plan.text, {"tries": ways}))

    def _visit(self, changed: list[str], before: Plan) -> None:
        """Lets the page go to what is new or different, unless it is seen already."""
        old = {part.id for part in before.parts}
        new = [part.id for part in self.draft.plan.parts if part.id not in old]
        places = [id_ for id_ in [*new, *changed] if id_ in {part.id for part in self.draft.plan.parts}]
        if places:
            self._stage.tell("visit", part=places[0], at=round(time.time(), 2))

    def _again(self, id_: str, task: str) -> Job:
        draft = self.draft
        kind = SHARED if id_ == SHARED else DATA if any(job.id == id_ for job in draft.plan.data_jobs) else PART
        message = prompts.rewrite_message(id_, as_text(draft.pieces, [id_]), task, self.wish)
        return Job(id_, kind, message, is_first=True)

    def save(self) -> None:
        names = tuple(self.notes.others)
        pieces = {id_: guard.cleaned(piece.sound(), names) for id_, piece in self.draft.pieces.items()}
        self.draft.pieces = guard.completed(self.draft.plan, pieces)
        write_files(self.root, self.draft.files())
        notes = self.draft.about(self.notes)
        notes.changes = [*notes.changes, self.wish][-30:]
        self._tools.shelf.save_notes(self.root, notes)
        self._stage.take_problems()
        self._stage.reload()


def _named(plan: Plan, wish: str) -> set[str]:
    """The parts that a wish names by their id or their anchor, and those of a page that it names."""
    words = set(re.findall(r"\w+", wish.lower()))
    return {part.id for part in plan.parts if {part.id, part.anchor, part.page} & words}


def _type_of(look: Look, plan: Plan) -> tuple[str, ...]:
    """What decides which files of typefaces a site needs."""
    return look.display.id, look.body.id, look.values["display-weight"], plan.language
