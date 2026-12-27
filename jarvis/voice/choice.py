"""Which of the voices in an ElevenLabs account suits Jarvis best."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

# ElevenLabs ends many of the voices that come with every account on this day.
PREMADE_END = date(2026, 12, 31)
MAY_STOP = "may stop on 31 December"
HINDI = "Hindi"
LONGEST_NAME = 40
LONGEST_ABOUT = 60
UNNAMED = "Unnamed voice"

BRITISH = {"british", "uk", "gb"}
FITTING = {"calm", "deep"}


@dataclass(frozen=True)
class Candidate:
    """A voice that Jarvis can speak with. about says in a few words what it is like."""

    id: str
    name: str
    about: str


def best_voices(found: list[Any], today: date, hindi: bool = False) -> list[Candidate]:
    """Those that can be used, the best first. What ElevenLabs sends can have any shape, and none is an error.

    hindi: Jarvis speaks that too, so it matters which voices are known to do it well.
    """
    usable = {}
    for voice in found:
        if isinstance(voice, dict) and _can_be_used(voice, today):
            usable.setdefault(voice["voice_id"], voice)
    # Equal ones keep their order.
    ranked = sorted(usable.values(), key=lambda voice: _answers(voice, today, hindi), reverse=True)
    return [Candidate(voice["voice_id"], _name(voice), _about(voice, today, hindi)) for voice in ranked]


def _can_be_used(voice: dict[str, Any], today: date) -> bool:
    voice_id = voice.get("voice_id")
    if not isinstance(voice_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", voice_id):
        return False
    sharing = voice.get("sharing")
    ends = sharing.get("disable_at_unix") if isinstance(sharing, dict) else None
    is_time = isinstance(ends, (int, float)) and not isinstance(ends, bool) and ends > 0
    return not is_time or ends >= datetime.combine(today, time.min).timestamp()


def _answers(voice: dict[str, Any], today: date, hindi: bool) -> tuple[bool, ...]:
    """The answers to six questions. The first counts most."""
    labels = _labels(voice)
    is_male = _words(labels.get("gender")) == ["male"]
    will_last = today > PREMADE_END or not _is_premade(voice)
    is_british = not BRITISH.isdisjoint(_words(labels.get("accent")))
    description = voice.get("description")
    about_it = (labels.get("description"), description, voice.get("name"))
    is_fitting = any(not FITTING.isdisjoint(_words(text)) for text in about_it)
    is_for_talking = any("conversational" in _words(text) for text in (labels.get("use_case"), description))
    return is_male, will_last, is_british, hindi and _speaks_hindi(voice), is_fitting, is_for_talking


def _speaks_hindi(voice: dict[str, Any]) -> bool:
    verified = voice.get("verified_languages")
    entries = verified if isinstance(verified, list) else []
    return any(isinstance(entry, dict) and entry.get("language") == "hi" for entry in entries)


def _is_premade(voice: dict[str, Any]) -> bool:
    return voice.get("category") == "premade"


def _name(voice: dict[str, Any]) -> str:
    name = voice.get("name")
    if not isinstance(name, str):
        return UNNAMED
    return _printable(re.split(" [-–] ", name)[0])[:LONGEST_NAME].strip() or UNNAMED


def _about(voice: dict[str, Any], today: date, hindi: bool) -> str:
    labels = _labels(voice)
    known = [labels.get(name) for name in ("gender", "accent", "description")]
    about = [", ".join(_printable(text) for text in known if isinstance(text, str) and _printable(text))[:LONGEST_ABOUT]]
    if hindi and _speaks_hindi(voice):
        about.append(HINDI)
    if _is_premade(voice) and today <= PREMADE_END:
        about.append(MAY_STOP)
    return ", ".join(filter(None, about))


def _labels(voice: dict[str, Any]) -> dict[str, Any]:
    labels = voice.get("labels")
    return labels if isinstance(labels, dict) else {}


def _words(text: Any) -> list[str]:
    return re.sub(r"[_-]", " ", text).lower().split() if isinstance(text, str) else []


def _printable(text: str) -> str:
    return " ".join("".join(letter if letter.isprintable() else " " for letter in text).split())
