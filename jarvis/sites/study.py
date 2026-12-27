"""Looks at another site in the hidden browser, the way a visitor and a designer with a ruler would, so that a new one can
have the same arrangement, sizes and colours. The browser has no sign-ins and knows nothing of the owner. What a site
doesn't show to it stays unseen: no block and no question whether it is a robot is ever got round."""

from __future__ import annotations

import base64
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from jarvis import log
from jarvis.safety.untrusted import untrusted
from jarvis.sites.checker import LARGE, PHONE, SCALES, SIZES
from jarvis.sites.edge import BrowserGone, PageError
from jarvis.sites.ruler import lay_on, measured
from jarvis.sites.web import is_public

if TYPE_CHECKING:
    from jarvis.sites.edge import Browser

MOST_PAGES = 3
# From then on no further page is opened, because the owner is waiting.
LONGEST = 45.0
SETTLE_SECONDS = 9
LONGEST_WORDS = 9_000
LARGEST_LOGO = 2.0
# What a page says instead of its content. Only when it says little else.
SHORT = 1_500
REFUSES = re.compile(
    r"access denied|just a moment|verify (that )?you are (a )?human|are you (a )?(robot|human)|captcha|unusual traffic|"
    r"pardon our interruption|checking your browser|request (was )?blocked|enable javascript and cookies|forbidden",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Seen:
    """One page. large, phone: pictures of all of it, or None. measures: its blocks with their sizes and colours."""

    address: str
    large: bytes
    measures: str
    phone: bytes | None = None
    words: str = ""


@dataclass(frozen=True)
class Original:
    """What a site looks like that a new one should look like. pictures: addresses of those on its first page, each with
    what it says about them. logo: a picture of it. Both are only taken from the owner's own site."""

    address: str
    pages: tuple[Seen, ...]
    pictures: tuple[tuple[str, str], ...] = ()
    logo: bytes | None = field(default=None, repr=False)

    @property
    def shots(self) -> list[bytes]:
        """In the order in which measures() names them."""
        return [shot for page in self.pages for shot in (page.large, page.phone) if shot]

    def measures(self) -> str:
        parts = []
        for number, page in enumerate(self.pages, 1):
            sizes = f"a large screen{' and then on a phone' if page.phone else ''}"
            what = "its first page" if number == 1 else "another page of it"
            parts.append(f"Page {number}, {what}, {page.address}, pictured on {sizes}:\n{page.measures}")
        return untrusted(self.address, "\n\n".join(parts))

    def words(self) -> str:
        """What a visitor can read on it."""
        return untrusted(self.address, "\n\n".join(f"{page.address}\n{page.words}" for page in self.pages if page.words))


def name_of(like: str) -> str:
    """What people call a site: "Zomato" for https://www.zomato.com/pune. A name stays as it is."""
    text = like.strip()
    if "." not in text or " " in text:
        return text
    host = (urlsplit(text if "://" in text else f"https://{text}").hostname or "").removeprefix("www.")
    steps = host.split(".")
    if len(steps) < 2:
        return text
    # The name stands before the ending, which has two steps in addresses such as bbc.co.uk.
    is_double = len(steps) > 2 and len(steps[-1]) == 2 and steps[-2] in ("co", "com", "org", "net", "gov", "ac")
    name = steps[-3 if is_double else -2]
    return name if any(sign.isdigit() for sign in name) else name.capitalize()


def study(
    address: str, browser: Browser, is_theirs: bool, tell: Callable[[str], None] = lambda _: None
) -> Original | None:
    """None when the site can't be reached or doesn't want to be looked at."""
    start = address.strip() if "://" in address else f"https://{address.strip()}"
    began = time.monotonic()
    try:
        browser.call("Browser.setDownloadBehavior", behavior="deny")
        browser.call("Network.clearBrowserCookies")
        first = _seen(browser, start, is_theirs, with_phone=False)
        if not first:
            log.event("site-study", end="refused")
            return None
        links = browser.run("jarvisStudy.links(4)")
        pictures = tuple((place, about) for place, about in browser.run("jarvisStudy.pictures()")) if is_theirs else ()
        logo = _logo(browser) if is_theirs else None
        tell(f"Measuring {name_of(address)}")
        first = _with_phone(browser, first)
        pages = [first]
        for link in links:
            if len(pages) == MOST_PAGES or time.monotonic() - began > LONGEST:
                break
            page = _seen(browser, link, is_theirs, with_phone=False)
            if page:
                pages.append(page)
    except (BrowserGone, PageError) as failed:
        log.event("site-study", end=type(failed).__name__)
        return None
    log.event("site-study", pages=len(pages), seconds=round(time.monotonic() - began, 1))
    return Original(start, tuple(pages), pictures, logo)


def _seen(browser: Browser, address: str, wants_words: bool, with_phone: bool) -> Seen | None:
    if not _may_open(address):
        return None
    before = len(browser.events)
    browser.resize(*SIZES[LARGE], is_phone=False)
    browser.go(address)
    where = browser.run("location.href")
    # A site may point somewhere else, but never to this PC or to other devices at the owner's.
    if not _may_open(where) or _status(browser.events[before:]) >= 400:
        return None
    _arrive(browser)
    text = browser.run("jarvisStudy.words(20000)")
    if not text or (len(text) < SHORT and REFUSES.search(f"{browser.run('document.title')} {text}")):
        return None
    page = Seen(
        where.partition("?")[0], browser.picture(SCALES[LARGE], whole=True), measured(browser),
        words=text[:LONGEST_WORDS] if wants_words else "",
    )
    return _with_phone(browser, page) if with_phone else page


def _with_phone(browser: Browser, page: Seen) -> Seen:
    """The same page as a phone shows it."""
    browser.resize(*SIZES[PHONE], is_phone=True)
    browser.reload()
    _arrive(browser)
    shot = browser.picture(SCALES[PHONE], whole=True)
    return Seen(page.address, page.large, page.measures, shot, page.words)


def _arrive(browser: Browser) -> None:
    lay_on(browser)
    browser.run("s => jarvisStudy.settle(s)", SETTLE_SECONDS)
    browser.run("jarvisStudy.uncover()")


def _logo(browser: Browser) -> bytes | None:
    place = browser.run("jarvisStudy.logo()")
    if not place:
        return None
    clip = {**place, "scale": LARGEST_LOGO}
    answer = browser.call(
        "Page.captureScreenshot", 30, format="jpeg", quality=92, clip=clip, captureBeyondViewport=True
    )
    return base64.b64decode(answer["data"])


def _may_open(address: str) -> bool:
    parts = urlsplit(address)
    return parts.scheme in ("http", "https") and is_public(parts.hostname or "")


def _status(events: list[dict[str, Any]]) -> int:
    """With what the site has answered to the last page that was asked for."""
    answers = [
        event["params"]["response"]["status"] for event in events
        if event["method"] == "Network.responseReceived" and event["params"].get("type") == "Document"
        and event["params"].get("requestId") == event["params"].get("loaderId")
    ]
    return int(answers[-1]) if answers else 0
