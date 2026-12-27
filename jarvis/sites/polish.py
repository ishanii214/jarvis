"""Looks a site over when the owner can use it already. That goes on beside them, ends at once when they want something
else, and is made up for after that."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from jarvis import log
from jarvis.cancel import Cancelled, CancelToken
from jarvis.sites.checker import Problem
from jarvis.sites.edge import Hidden
from jarvis.sites.mend import Mender

if TYPE_CHECKING:
    from jarvis.sites.build import Tools
    from jarvis.sites.draft import Draft
    from jarvis.sites.edge import Browser
    from jarvis.sites.study import Original

# The owner hears that a site is ready after this at the latest, even if something small is still being put right.
LONGEST_SILENCE = 75.0


@dataclass(frozen=True)
class Finished:
    """A site that is on the disk. common: the block with which all calls about it begin. names: those of others that
    must not stand in it. original: the site that it has to look like, which is the owner's own when is_theirs."""

    draft: Draft
    root: Path
    common: dict
    names: tuple[str, ...]
    original: Original | None = None
    is_theirs: bool = False


class Polish:
    """What follows one task. left: the sites whose look-over had to give way. is_open: False in a trial run, where no
    hidden browser starts."""

    def __init__(self, tools: Tools, profile: Path, left: set[Path], is_open: bool) -> None:
        self._tools = tools
        self._left = left
        self._is_open = is_open
        self._token = CancelToken()
        self._forget = tools.token.on_cancel(self._token.cancel)
        self._hidden = Hidden(profile, self._token)

    def warm_up(self) -> None:
        """Starts the browser beforehand, because that takes long on a weak PC."""
        if self._is_open:
            self._hidden.begin()

    def give_way(self) -> None:
        """The owner wants something else. May be called from any thread."""
        self._token.cancel()

    def close(self) -> None:
        self._forget()
        self._hidden.close()

    def look_over(self, site: Finished, on_judged: Callable[[], None] = lambda: None) -> None:
        """Judges every page by its pictures and puts right what is wrong. on_judged runs once: when the first round is
        through, when this has to give way, or when it takes too long. Not when the owner has stopped the task."""
        judged = _once(on_judged)
        self._left.add(site.root)
        timer = threading.Timer(LONGEST_SILENCE, judged)
        timer.name, timer.daemon = "site-ready", True
        timer.start()
        try:
            if self._do(site, True, lambda mender, browser: mender.look_over(browser, judged)):
                self._left.discard(site.root)
        finally:
            timer.cancel()
        judged()

    def look_after(self, site: Finished, is_large: bool) -> None:
        """A quiet look at whether a change has broken something."""
        if site.root in self._left:
            self.look_over(site)
        else:
            self._do(site, is_large, lambda mender, browser: mender.look_after(browser, []))

    def _do(self, site: Finished, wants_browser: bool, work: Callable[[Mender, Browser], object]) -> bool:
        """Returns whether it got to the end."""
        tools = self._tools
        stage = tools.preview.stage(site.root.name)
        address = tools.preview.address(site.root.name)
        crew = tools.crew.with_token(self._token)
        mender = Mender(
            site.draft, site.root, address, crew, site.common, site.names, stage.look_now, site.original, site.is_theirs
        )
        stage.is_patient = True
        try:
            self._token.check()
            browser = self._hidden.take() if wants_browser and self._is_open else None
            if browser:
                work(mender, browser)
            else:
                mender.look_after(None, [Problem(text) for text in stage.complaints(self._token)])
            return True
        except Cancelled:
            # Perhaps not only this is over, but the whole task.
            tools.token.check()
        except Exception:
            # The site is there, and what couldn't be looked over is no reason to say that it isn't.
            log.error("site-look-over")
        return False


def _once(work: Callable[[], None]) -> Callable[[], None]:
    lock = threading.Lock()

    def run() -> None:
        if lock.acquire(blocking=False):
            work()

    return run
