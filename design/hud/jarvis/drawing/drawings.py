"""Makes the drawings, one after the other: Claude writes the page, and a hidden browser turns it into a file."""

from __future__ import annotations

import threading
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from jarvis import log
from jarvis.drawing.artist import Artist
from jarvis.drawing.canvas import Canvas
from jarvis.drawing.notes import Portfolio
from jarvis.drawing.page import about, framed
from jarvis.drawing.typefaces import faces_for
from jarvis.errors import ToolFailed
from jarvis.sites.edge import BrowserGone, Hidden, PageError, find_browser
from jarvis.sites.web import Web

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from jarvis.cancel import CancelToken
    from jarvis.drawing.sizes import Size
    from jarvis.insets import Inset
    from jarvis.paths import Paths

TRIAL = "Nothing can be drawn in a trial run."
NO_BROWSER = "Microsoft Edge isn't on this PC, and Jarvis needs it to turn a drawing into a picture."
NO_MEMORY = (
    "The drawing is written, but the PC has too little free memory at the moment to turn it into a picture. After some "
    "apps or browser tabs are closed, the same call finishes it at once."
)
BROKE_DOWN = "The drawing is written, but turning it into a picture broke down. The same call tries only that again."


@dataclass(frozen=True)
class Order:
    """What is to be drawn. before: the page it begins with. is_change: only what the wish says becomes different;
    otherwise it is a new drawing, or another version of an old one. Without a wish, the page stays as it is."""

    wish: str
    size: Size
    ending: str
    insets: tuple[Inset, ...] = ()
    before: str = ""
    is_change: bool = False


@dataclass(frozen=True)
class Drawn:
    """data: the finished file. page: what Claude has written. about: what can be seen, in one sentence."""

    data: bytes
    page: str
    about: str


class Drawings:
    def __init__(self, paths: Paths, *, is_trial: bool = False, **mind: Any) -> None:
        """mind: what the artist needs to ask Claude. In a trial run no browser starts and nothing is fetched."""
        own = paths.data / "drawings"
        self.portfolio = Portfolio(own / "pages")
        self._profile = own / "browser"
        # The websites use the same ones.
        self._typefaces = paths.data / "sites" / "fonts"
        self._mind = mind
        self._is_trial = is_trial
        self._one_at_a_time = threading.Lock()
        # Pages that have been written, and paid for, and couldn't be turned into a file yet.
        self._waiting: dict[Order, tuple[str, list[str]]] = {}

    def make(self, order: Order, token: CancelToken, tell: Callable[[str], None]) -> Drawn:
        """tell: gets a few words about what is going on. Raises ToolFailed or Cancelled."""
        if self._is_trial:
            raise ToolFailed(TRIAL)
        if not find_browser():
            raise ToolFailed(NO_BROWSER)
        artist = Artist(**self._mind, token=token, tell=tell)
        with self._alone(token), closing(Hidden(self._profile, token)) as hidden, closing(Web(token)) as web:
            # It takes a while to start, and Claude takes longer.
            hidden.begin()
            page, failed = self._waiting.pop(order, None) or _written(artist, order)
            browser = hidden.take()
            if not browser:
                self._waiting[order] = page, failed
                raise ToolFailed(NO_MEMORY)

            def show(page: str) -> tuple[list[str], list[str]]:
                faces, missing = faces_for(page, self._typefaces, web.get)
                return canvas.show(framed(page, order.size, faces, order.insets)), missing

            try:
                canvas = Canvas(browser, order.size)
                if order.wish:
                    page = artist.look_over(page, failed, show, canvas.look)
                else:
                    show(page)
                tell("saving it")
                data = canvas.save(order.ending)
            except (BrowserGone, PageError) as broken:
                token.check()
                log.event("drawing", broken=type(broken).__name__)
                self._waiting[order] = page, failed
                raise ToolFailed(BROKE_DOWN) from broken
        return Drawn(data, page, about(page))

    @contextmanager
    def _alone(self, token: CancelToken) -> Iterator[None]:
        while not self._one_at_a_time.acquire(timeout=0.2):
            token.check()
        try:
            yield
        finally:
            self._one_at_a_time.release()


def _written(artist: Artist, order: Order) -> tuple[str, list[str]]:
    if not order.wish:
        return order.before, []
    if order.is_change:
        return artist.change(order.wish, order.size, order.insets, order.before)
    return artist.draw(order.wish, order.size, order.ending, order.insets, order.before), []
