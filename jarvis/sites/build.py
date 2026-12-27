"""Builds one site: a plan, and all its parts at the same time, each shown while it is written.

As soon as the plan says enough for something, that begins: the folder, the typefaces, the photos, the writers of the
data and, one after another, those of the parts. When the plan is finished, the page appears. Until everything is there,
it is made of a frame and of what the writers have told so far. Then the whole site is written to the disk.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING

from jarvis import log
from jarvis.cancel import Cancelled
from jarvis.errors import ToolFailed
from jarvis.sites import assemble, fonts, guard, prompts, things
from jarvis.sites.assemble import SHARED
from jarvis.sites.crew import Throttle, said, shown
from jarvis.sites.draft import INDEX, Draft
from jarvis.sites.look import Look, look_of
from jarvis.sites.mend import folded
from jarvis.sites.photos import Photos, colours_for, fill_in
from jarvis.sites.pieces import Piece
from jarvis.sites.plan import EVERYWHERE, Plan, read_plan
from jarvis.sites.shelf import Notes, write_files
from jarvis.sites.taken import Taken, put_down
from jarvis.sites.writers import Writers, job_for
from jarvis.store import remove_folder

if TYPE_CHECKING:
    from jarvis.cancel import CancelToken
    from jarvis.sites.assemble import Credit
    from jarvis.sites.crew import Crew
    from jarvis.sites.plan import Wanted
    from jarvis.sites.preview import Preview, Stage
    from jarvis.sites.shelf import Shelf
    from jarvis.sites.study import Original
    from jarvis.sites.web import Web

PLAN_EFFORT = "low"
CHOOSE_EFFORT = "low"
SHOW_EVERY = 0.35
TRIES = 2
# What the window says while a section of the plan is being written.
STEPS = {
    "site": "Finding a name", "look": "Choosing colours and type", "menu": "Planning the pages",
    "pictures": "Looking for pictures", "data": "Making up what is on offer", "shared": "Working out how it works",
    "parts": "Laying out the pages", "tries": "Thinking like a visitor",
}


@dataclass(frozen=True)
class Order:
    """What the owner wants. like: the site that it should be modelled on, as they have named it. language: what they
    speak at the moment. seen: what Jarvis has found out about that site. pictures: those of their own site. original:
    how that site looks, when the new one is to look the same. is_theirs: it is the owner's own."""

    wish: str
    like: str = ""
    language: str = "English"
    seen: str = ""
    pictures: tuple[Taken, ...] = ()
    original: Original | None = None
    is_theirs: bool = False


@dataclass(frozen=True)
class Tools:
    """What the work on a site is done with."""

    shelf: Shelf
    preview: Preview
    crew: Crew
    web: Web
    token: CancelToken


class Build:
    """One site while it is made. name: that of its stage until it has its own. on_half: runs when about half of the
    parts are written. After run(), root is its folder and draft what is in it."""

    def __init__(self, order: Order, name: str, tools: Tools, on_half: Callable[[], None] = lambda: None) -> None:
        self.order = order
        self.plan = Plan()
        self.look: Look | None = None
        self.root: Path | None = None
        self.draft: Draft | None = None
        self.times: dict[str, float] = {}
        self._tools = tools
        self._on_half = on_half
        self._name = name
        self._stage: Stage = tools.preview.stage(name)
        self._began = time.monotonic()
        self._lock = threading.Lock()
        self._beside: dict[str, Future[None]] = {}
        self._helpers = ThreadPoolExecutor(3, "site-helper")
        self._photos = photo_finder(tools)
        self._writers: Writers | None = None
        self._knows_parts = False
        self._has_frame = False
        self._faces = ""
        self._credits: list[Credit] = []
        original = order.original
        self._before = [shown(folded(shot)) for shot in original.shots] if original else []

    def run(self) -> Draft:
        """Returns when all files are on the disk."""
        self._stage.files = {"index.html": BLANK}
        self._stage.tell("phase", phase="planning", text="Planning your website")
        try:
            self._make_plan()
            self._show_frame()
            self._write()
            assert self.draft
            self._wait_for_what_runs_beside()
            self._save(self.draft)
            return self.draft
        except BaseException:
            self._clear_away()
            raise
        finally:
            self._helpers.shutdown(wait=False, cancel_futures=True)
            if self._writers:
                self._writers.close()

    def _wait_for_what_runs_beside(self) -> None:
        for task in self._beside.values():
            try:
                task.result()
            except Cancelled:
                raise
            except Exception:
                # A site without its photos or typefaces is still a site. What is missing gets drawn later.
                log.error("site-beside")

    def _clear_away(self) -> None:
        """A folder with a few pictures and no page would only be in the owner's way."""
        self._helpers.shutdown(cancel_futures=True)
        if self.root and not (self.root / INDEX).exists():
            remove_folder(self.root)

    # ---- the plan, and what can begin while it is written ----

    def _make_plan(self) -> None:
        due = Throttle(SHOW_EVERY)

        def on_text(text: str) -> None:
            self.note("first words")
            if due.is_due():
                self._go_on(read_plan(text, is_whole=False))

        order = self.order
        blocks = [*self._before, said(prompts.plan_message(order.wish, order.language, order.like, order.seen))]
        for _ in range(TRIES):
            plan = read_plan(self._tools.crew.ask(blocks, PLAN_EFFORT, on_text))
            if plan.is_usable:
                break
            # What has begun from this plan leads nowhere.
            self._writers = self.draft = None
        else:
            raise ToolFailed("The plan for the website came out unusable.")
        self.look = self.look or look_of(plan.look, plan.language)
        self._go_on(plan)
        self._give_out(is_whole=True)
        self.note("plan")

    def _go_on(self, plan: Plan) -> None:
        """Begins with everything that the plan already says enough for."""
        if plan.now != self.plan.now and plan.now in STEPS:
            self._stage.tell("phase", phase="planning", text=STEPS[plan.now])
        self.plan = plan
        self._tell_plan(plan)
        if self.root is None and plan.name and "site" in plan.done:
            self.root = self._tools.shelf.new_folder(plan.name)
            self._tools.preview.move(self._name, self.root.name, self.root)
        if self.look is None and "look" in plan.done:
            self.look = look_of(plan.look, plan.language)
            self._stage.tell("css", assemble.LOOK, css=self.look.stylesheet(), order=-1)
            self.note("look")
            self._do_beside("fonts", self._get_fonts)
        if plan.pictures and "pictures" in plan.done and self.look:
            self._do_beside("photos", self._get_photos)
        if self.look and {"data", "shared"} <= plan.done:
            self._give_out()

    def _do_beside(self, name: str, work: Callable[[], None]) -> None:
        if name not in self._beside:
            self._beside[name] = self._helpers.submit(work)

    def _tell_plan(self, plan: Plan) -> None:
        if not plan.name:
            return
        colours = [plan.look[name] for name in ("bg", "surface", "brand", "accent", "ink") if name in plan.look]
        titles = {part.id: _title(part.id) for part in plan.parts}
        pages = [
            {"name": page.name, "title": page.title, "parts": [titles[p.id] for p in plan.parts if p.page == page.name]}
            for page in plan.pages
        ]
        everywhere = [titles[part.id] for part in plan.parts if part.page == EVERYWHERE]
        if everywhere:
            pages.append({"name": "everywhere", "title": "On every page", "parts": everywhere})
        self._stage.tell(
            "plan", name=plan.name, tagline=plan.site.get("tagline", ""), idea=plan.look.get("idea", ""),
            colours=colours, pages=pages, titles=titles, is_own=self.look is not None,
        )

    def _get_fonts(self) -> None:
        assert self.look and self.root
        self._faces = get_fonts(self.look, self.plan.language, self.root, self._tools)
        self._stage.tell("css", assemble.FONTS, css=self._faces.replace("../fonts/", "fonts/"), order=-2)
        self.note("fonts")

    def _get_photos(self) -> None:
        assert self.look and self.root
        own = self.order.pictures
        put_down(own, self.root / "images", lambda key: self._stage.tell("picture", key))
        there = {picture.key for picture in own}
        wanted = tuple(want for want in self.plan.pictures if want.key not in there)
        if wanted:
            self._credits = get_photos(self._photos, self.plan, wanted, self.look, self.root, self._stage)
        self.note("photos")

    def _give_things_photos(self) -> None:
        """When the data is written and the photos of the plan are there."""
        assert self.draft and self.root
        if "photos" not in self._beside:
            return
        self._beside["photos"].result()
        data = {job.id: self.draft.pieces[job.id] for job in self.plan.data_jobs if job.id in self.draft.pieces}
        taken = {picture.key for picture in self.plan.pictures}
        data, credits = things.give_photos(data, self._photos, self.root / "images", taken)
        self.draft.pieces |= data
        self._credits += credits
        self.note("things")

    def _show_frame(self) -> None:
        assert self.look
        header = next((part for part in self.plan.parts if part.tag == "header"), None)
        pieces = {header.id: Piece(html=_first_header(self.plan))} if header else {}
        files = Draft(self.plan, self.look, pieces, faces=self._faces).files()
        self._stage.files = {name: _as_bytes(content) for name, content in files.items()}
        self._stage.reload()
        self._has_frame = True
        self.note("frame")
        assert self._writers
        self._writers.show()

    # ---- the parts ----

    def _give_out(self, is_whole: bool = False) -> None:
        """Gives everything that is decided so far to a writer, and nothing twice. is_whole: the plan is finished."""
        assert self.look
        plan = self.plan
        if self._writers is None:
            self.draft = Draft(plan, self.look)
            text = plan.text if is_whole else plan.without_parts
            self._knows_parts = is_whole
            self._writers = Writers(
                self.draft, self._stage, self._tools.crew, self.names_to_avoid, self._on_done, self._tools.token,
                said(prompts.common_message(self.order.wish, text), stays=True), is_new=True,
                before=[*self._before, said(prompts.writers_original(self.order.is_theirs))] if self._before else [],
            )
        assert self.draft
        self.draft.plan = plan
        first = (plan.pages[0].name, EVERYWHERE)
        seen = {part.id for part in plan.parts if part.page in first and part.tag != "dialog"}
        for id_ in self.draft.ids():
            if id_ not in self._writers.jobs:
                self._writers.add(job_for(self.draft, id_, id_ in seen, knows_parts=self._knows_parts))

    def _write(self) -> None:
        """Waits for all writers, and lets those whose part didn't come off write once more."""
        assert self.draft and self._writers
        self._writers.finish()
        for id_ in self.draft.missing():
            self._writers.add(job_for(self.draft, id_, knows_parts=self._knows_parts))
        self._writers.finish()
        self.note("written")

    def _on_done(self, done: int, of: int) -> None:
        data = {job.id for job in self.plan.data_jobs}
        if data and self._writers and data <= self._writers.finished and "data" in self.plan.done:
            self._do_beside("things", self._give_things_photos)
        if not self._has_frame:
            return
        if done:
            self.note("first part")
        if done * 2 >= of:
            self._on_half()
        text = f"Writing: {done} of {of} parts are done"
        self._stage.tell("phase", phase="writing", text=text, share=done / max(of, 1))

    @property
    def common(self) -> dict:
        """The block with which all requests about this site begin."""
        return said(prompts.common_message(self.order.wish, self.plan.text), stays=True)

    @property
    def names_to_avoid(self) -> tuple[str, ...]:
        return guard.names_of(self.plan.others, self.order.like, self.plan.name)

    def _save(self, draft: Draft) -> None:
        """Writes the site and what Jarvis knows about it. From then on the preview shows the files."""
        assert self.root
        draft.faces, draft.credits = self._faces, self._credits
        fill_in((picture.key for picture in draft.plan.pictures), self.root / "images", colours_for(draft.look))
        draft.pieces = guard.completed(draft.plan, draft.pieces)
        write_files(self.root, draft.files())
        notes = draft.about(Notes(wish=self.order.wish, others=list(self.names_to_avoid)))
        self._tools.shelf.save_notes(self.root, notes)
        # What the page complained about while it was half written doesn't count.
        self._stage.take_problems()
        self._stage.finish()
        self.note("saved")

    def note(self, what: str) -> None:
        """Remembers how long something took from the beginning, the first time that it happens."""
        with self._lock:
            if what not in self.times:
                self.times[what] = round(time.monotonic() - self._began, 1)
                log.event("site", step=what, seconds=self.times[what])


def get_fonts(look: Look, language: str, root: Path, tools: Tools) -> str:
    """Loads the typefaces of a look into the folder of the site, and returns the rules for them."""
    is_english = language.lower().startswith("en")
    parts = ("latin", "latin-ext") if is_english or not look.body.devanagari else ("latin", "latin-ext", "devanagari")
    files = fonts.files_for([look.display], (int(float(look.values["display-weight"])),), parts)
    files += [file for file in fonts.files_for([look.body], (400, 700), parts) if file not in files]
    return fonts.faces(fonts.fetch(files, tools.shelf.fonts, root / "fonts", tools.web.get))


def photo_finder(tools: Tools) -> Photos:
    def choose(prompt: str, text: str, sheets: list[bytes]) -> str:
        return tools.crew.ask([*(shown(sheet) for sheet in sheets), said(f"{prompt}\n\n{text}")], CHOOSE_EFFORT)

    return Photos(tools.web, choose, tools.shelf.photos, tools.token)


def get_photos(
    photos: Photos, plan: Plan, wanted: tuple[Wanted, ...], look: Look, root: Path, stage: Stage
) -> list[Credit]:
    """Puts a picture for each of these keys into the folder of the site."""
    return photos.fetch(
        plan.searches, wanted, root / "images", colours_for(look), lambda key: stage.tell("picture", key)
    )


BLANK = (
    b'<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
    b'<meta name="viewport" content="width=device-width, initial-scale=1"><title>A new website</title>'
    b'<link rel="icon" href="data:,"><style>body { margin: 0; background: #050b16; }</style></head><body></body></html>'
)


def _first_header(plan: Plan) -> str:
    """What stands at the top until the writer of the header has something."""
    links = "".join(f'<a href="{escape(address)}">{escape(label)}</a>' for label, address in plan.menu)
    return (
        f'<div class="wrap between" style="padding-block:18px"><b style="font:var(--display-weight) var(--text-l) '
        f'var(--font-display)">{escape(plan.name)}</b><nav class="row" style="--gap:20px">{links}</nav></div>'
    )


def _title(id_: str) -> str:
    return id_.replace("-", " ").capitalize()


def _as_bytes(content: str | bytes) -> bytes:
    return content.encode("utf-8", "replace") if isinstance(content, str) else content
