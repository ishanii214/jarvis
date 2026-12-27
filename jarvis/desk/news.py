"""The headlines of the owner's country, from the feeds of Google News, which are free for personal use."""

from __future__ import annotations

import ctypes
import xml.etree.ElementTree as ElementTree
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any, Literal

from jarvis.desk.web import WebProblem, fetch

FEED = "https://news.google.com/rss"
Language = Literal["en", "hi"]
TOPICS = {
    "top": "",
    "world": "WORLD",
    "business": "BUSINESS",
    "tech": "TECHNOLOGY",
    "sport": "SPORTS",
    "films": "ENTERTAINMENT",
    "science": "SCIENCE",
    "health": "HEALTH",
}
MOST_HEADLINES = 30
LONGEST_HEADLINE = 300
GEOCLASS_NATION = 16


def headlines(topic: str, language: Language) -> list[dict[str, Any]]:
    """Newest news of a topic. What comes back was written by strangers, so it only ever becomes text."""
    section = TOPICS[topic]
    address = f"{FEED}/headlines/section/topic/{section}" if section else FEED
    country = "IN" if language == "hi" else country_of_this_pc()
    spoken = "hi" if language == "hi" else f"en-{country}"
    feed = fetch(address, {"hl": spoken, "gl": country, "ceid": f"{country}:{language}"})
    try:
        items = list(ElementTree.fromstring(feed).iter("item"))
    except ElementTree.ParseError as strange:
        raise WebProblem("The news can't be read.") from strange
    found = [_headline(item) for item in items[:MOST_HEADLINES]]
    return [headline for headline in found if headline["title"] and headline["url"].startswith("https://")]


def country_of_this_pc() -> str:
    """The two letters of the country that is set in Windows, such as IN."""
    name = ctypes.create_unicode_buffer(10)
    ctypes.windll.kernel32.GetUserDefaultGeoName(name, len(name))
    return name.value if len(name.value) == 2 and name.value.isalpha() else "US"


def _headline(item: ElementTree.Element) -> dict[str, Any]:
    source = (item.findtext("source") or "").strip()
    title = " ".join((item.findtext("title") or "").split())
    return {
        "title": title.removesuffix(f" - {source}")[:LONGEST_HEADLINE],
        "source": source[:LONGEST_HEADLINE],
        "url": (item.findtext("link") or "").strip(),
        "at": _seconds(item.findtext("pubDate")),
    }


def _seconds(written: str | None) -> int:
    """Since 1970. 0 when the feed doesn't say it."""
    try:
        moment: datetime = parsedate_to_datetime(written or "")
        return round(moment.timestamp())
    except (ValueError, TypeError):
        return 0
