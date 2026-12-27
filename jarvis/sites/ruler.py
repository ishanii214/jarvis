"""The ruler that Jarvis lays on a page: study.js, for the site of others and for its own alike."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from jarvis.sites.edge import Browser

SCRIPT = Path(__file__).with_name("study.js")
LONGEST = 9_000


def lay_on(browser: Browser) -> None:
    """Puts study.js into the page that is open now."""
    browser.run(SCRIPT.read_text(encoding="utf-8"))


def measured(browser: Browser) -> str:
    """The blocks of the page that is open now, with their sizes, spaces, colours and letters."""
    lay_on(browser)
    return str(browser.run("jarvisStudy.measure()"))[:LONGEST]
