"""Several writers at once, each with one part of a site. What they write is shown while they write."""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from jarvis import log
from jarvis.errors import ToolFailed
from jarvis.sites import assemble, guard, icons, prompts
from jarvis.sites.assemble import SHARED
from jarvis.sites.crew import Throttle, said
from jarvis.sites.pieces import Piece, read_piece

if TYPE_CHECKING:
    from jarvis.cancel import CancelToken
    from jarvis.sites.crew import Crew
    from jarvis.sites.draft import Draft
    from jarvis.sites.plan import Part
    from jarvis.sites.preview import Stage

EFFORT = "low"
AT_ONCE = 20
SHOW_EVERY = 0.35
SHOW_HIDDEN_EVERY = 2.0
TRIES = 2
DATA, PART = "data", "part"


@dataclass(frozen=True)
class Job:
    """What one writer does. kind: data, shared or part. task: what they are told. is_first: it is seen at once."""

    id: str
    kind: str
    task: str
    is_first: bool = False


class Writers:
    """The writers of one site. add() lets one begin, also while the plan is still being written, and finish() waits for
    all of them.

    on_done: runs after each job, with how many are finished and how many there are. common: the block that all requests
    begin with. before: what stands even before that. is_new: the page doesn't know the parts yet. Then nothing is shown before show(), and each script runs
    in the page as soon as what it needs is there."""

    def __init__(
        self, draft: Draft, stage: Stage, crew: Crew, names: tuple[str, ...], on_done: Callable[[int, int], None],
        token: CancelToken, common: dict[str, Any], is_new: bool, before: Sequence[dict[str, Any]] = (),
    ) -> None:
        self._draft = draft
        self._stage = stage
        self._crew = crew
        self._names = names
        self._on_done = on_done
        self._token = token
        self._common = [*before, common]
        self._is_new = is_new
        self._is_shown = not is_new
        self._lock = threading.RLock()
        self._pool = ThreadPoolExecutor(AT_ONCE, "site-writer")
        self._tasks: list[Future[None]] = []
        self._begun = threading.Event()
        self._icons = set(icons.NEEDED)
        self._ran: set[str] = set()
        self._finished: dict[str, None] = {}
        self.jobs: dict[str, Job] = {}

    def add(self, job: Job) -> None:
        is_first = not self.jobs
        self.jobs[job.id] = job
        self._tasks.append(self._pool.submit(self._do, job, is_first))

    @property
    def finished(self) -> set[str]:
        return set(self._finished)

    def finish(self) -> None:
        """Returns when everything is written."""
        while self._tasks:
            self._tasks.pop(0).result()

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    def write(self, jobs: Sequence[Job]) -> None:
        """All of it in one go."""
        self._on_done(0, len(jobs))
        try:
            for job in jobs:
                self.add(job)
            self.finish()
        finally:
            self.close()

    def _do(self, job: Job, is_first: bool) -> None:
        # The others can only take the common beginning from the cache once the first answer has begun.
        while not (is_first or self._begun.wait(0.1)):
            self._token.check()
        try:
            piece = self._written(job, self._begun.set if is_first else None)
        finally:
            self._begun.set()
        with self._lock:
            self._draft.pieces[job.id] = piece
            self._finished[job.id] = None
            self._show(job, piece, is_whole=True)
            self._run_scripts()
            self._on_done(len(self._finished), len(self.jobs))

    def _written(self, job: Job, on_start: Callable[[], None] | None) -> Piece:
        due = Throttle(SHOW_EVERY if job.is_first else SHOW_HIDDEN_EVERY)

        def on_text(text: str) -> None:
            if job.kind != DATA and self._is_shown and due.is_due():
                self._show(job, read_piece(text, is_whole=False).sound())

        piece = Piece()
        for number in range(1, TRIES + 1):
            try:
                piece = read_piece(self._crew.ask([*self._common, said(job.task)], EFFORT, on_text, on_start))
            except ToolFailed:
                # One part that is missing can be written later. When nothing works at all, the first one says so.
                if number == TRIES and not self._finished:
                    raise
                continue
            if piece.is_whole and not piece.is_empty:
                break
        else:
            log.event("site", unfinished=job.kind)
        return guard.cleaned(piece.sound(), self._names)

    # ---- showing it ----

    def show(self) -> None:
        """The page has a place for every part now. It gets what is finished at once, and the rest as it comes."""
        with self._lock:
            self._is_shown = True
            for id_ in self._finished:
                self._show(self.jobs[id_], self._draft.pieces[id_], is_whole=True)
            self._run_scripts()
            self._on_done(len(self._finished), len(self.jobs))

    def _show(self, job: Job, piece: Piece, is_whole: bool = False) -> None:
        if not self._is_shown:
            return
        new = set(icons.used_in([piece.html, piece.js])) - self._icons
        if new:
            with self._lock:
                self._icons |= new
                self._stage.tell("icons", css=icons.stylesheet(sorted(self._icons)))
        if piece.css:
            self._stage.tell("css", job.id, css=piece.css, order=self._place_of(job.id))
        if job.kind == PART and (piece.html or is_whole):
            inside = assemble.rooted(self._part(job.id), piece.html)[1]
            self._stage.tell("html", job.id, html=inside, whole=is_whole)

    def _run_scripts(self) -> None:
        """Lets the scripts that are finished run in the page. Those of the parts need the data and what is shared."""
        if not (self._is_new and self._is_shown):
            return
        jobs = self.jobs.values()
        first = [job for kind in (DATA, SHARED) for job in jobs if job.kind == kind]
        if any(job.id not in self._finished for job in first):
            return
        for job in [*first, *(job for job in jobs if job.kind == PART)]:
            code = self._draft.pieces[job.id].js if job.id in self._finished else ""
            if code and job.id not in self._ran:
                self._ran.add(job.id)
                block = assemble.data_block if job.kind == DATA else assemble.script_block
                self._stage.tell("script", job.id, code=block(job.id, code))

    def _place_of(self, id_: str) -> int:
        """Where the CSS of a part stands among that of the others."""
        return 0 if id_ == SHARED else 1 + [part.id for part in self._draft.plan.parts].index(id_)

    def _part(self, id_: str) -> Part:
        return next(part for part in self._draft.plan.parts if part.id == id_)


def job_for(draft: Draft, id_: str, is_first: bool = False, knows_parts: bool = True) -> Job:
    """The job of writing something for the first time. knows_parts: what the plan says about the parts stands in the
    block that all writers have in common."""
    if id_ == SHARED:
        return Job(id_, SHARED, prompts.SHARED_MESSAGE)
    if any(job.id == id_ for job in draft.plan.data_jobs):
        return Job(id_, DATA, prompts.data_message(id_))
    parts = "" if knows_parts else draft.plan.parts_for(id_)
    return Job(id_, PART, prompts.part_message(id_, parts), is_first)
