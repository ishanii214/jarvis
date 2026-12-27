"""Times and parts of a video as Claude writes them: "0:10-0:45", "first 30", "last 10"."""

from __future__ import annotations

import re

from jarvis.errors import ToolFailed

UNITS = re.compile(r"(?:(\d+)\s*h\w*)?\s*(?:(\d+)\s*m\w*)?\s*(?:(\d+(?:\.\d+)?)\s*s\w*)?", re.IGNORECASE)
CLOCK = re.compile(r"(?:(?:(\d+):)?(\d+):)?(\d+(?:\.\d+)?)")
FROM_AN_END = re.compile(r"(first|last)\s+(.+)", re.IGNORECASE)
SHORTEST = 0.05

NOT_A_TIME = '"{text}" isn\'t a time. Write seconds, or minutes and seconds such as 1:05.'
NOT_A_PART = '"{text}" isn\'t a part of a video. Write it like "0:10-0:45", "0:10-", "first 30" or "last 10".'
TOO_LATE = "The video is only {length} long, so there is no part {text} in it."
NOTHING_LEFT = "Nothing of the video would be left."

Span = tuple[float, float]


def seconds_of(text: str) -> float:
    """12.5, 1:05 or 1:02:05, and "1m 5s" as well."""
    text = text.strip()
    if found := CLOCK.fullmatch(text):
        hours, minutes, seconds = (float(part or 0) for part in found.groups())
        return hours * 3600 + minutes * 60 + seconds
    found = UNITS.fullmatch(text)
    if text and found and any(found.groups()):
        hours, minutes, seconds = (float(part or 0) for part in found.groups())
        return hours * 3600 + minutes * 60 + seconds
    raise ToolFailed(NOT_A_TIME.format(text=text))


def spans_of(text: str, length: float) -> list[Span]:
    """The parts that are named, in the order in which they stand there."""
    found = []
    for part in filter(None, (one.strip() for one in re.split(r"[,;]", text))):
        if from_an_end := FROM_AN_END.fullmatch(part):
            seconds = min(seconds_of(from_an_end[2]), length)
            start, end = (0.0, seconds) if from_an_end[1].lower() == "first" else (length - seconds, length)
        elif len(ends := re.split(r"\s*(?:-|–|to)\s*", part)) == 2 and any(ends):
            start = seconds_of(ends[0]) if ends[0] else 0.0
            end = length if ends[1].lower() in ("", "end") else min(seconds_of(ends[1]), length)
        else:
            raise ToolFailed(NOT_A_PART.format(text=part))
        if end - start < SHORTEST:
            raise ToolFailed(
                TOO_LATE.format(length=clock(length), text=part) if start >= length else NOT_A_PART.format(text=part)
            )
        found.append((start, end))
    return found


def what_stays(length: float, keep: str, remove: str) -> list[Span]:
    """The parts of a video of this length that are left. Of what is kept, what is to go is taken away."""
    stays = spans_of(keep, length) or [(0.0, length)]
    for gone_from, gone_to in spans_of(remove, length):
        stays = [
            (start, end)
            for left, right in stays
            for start, end in ((left, min(right, gone_from)), (max(left, gone_to), right))
            if end - start >= SHORTEST
        ]
    if not stays:
        raise ToolFailed(NOTHING_LEFT)
    return stays


def clock(seconds: float) -> str:
    """0:42, 12:05 or 1:02:05."""
    whole = round(seconds)
    minutes = f"{whole // 60 % 60}:{whole % 60:02}"
    return f"{whole // 3600}:{minutes.zfill(5)}" if whole >= 3600 else minutes
