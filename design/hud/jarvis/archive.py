"""The owner's conversations with Jarvis, kept on this PC, so that they can be found and carried on later.

Every conversation is a file of its own. Only the words are kept: what the owner said and what Jarvis answered, never
the results of tools.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from jarvis import log
from jarvis.store import SaveError, read_bytes, write_json

if TYPE_CHECKING:
    from pathlib import Path

    from jarvis.events import Event

Who = Literal["owner", "jarvis"]

ID = re.compile(r"\d{8}-\d{6}(?:-\d{1,3})?")
LONGEST_TITLE = 80
AROUND = 60


@dataclass
class Turn:
    who: Who
    text: str
    time: str
    spoken: bool = False
    planned: bool = False


@dataclass
class Talk:
    """began and changed: local times, as in 2026-12-27T14:03:00."""

    id: str
    began: str
    changed: str
    turns: list[Turn] = field(default_factory=list)

    @property
    def title(self) -> str:
        words = " ".join(next((turn.text for turn in self.turns if turn.who == "owner"), "").split())
        return words if len(words) <= LONGEST_TITLE else f"{words[:LONGEST_TITLE].rstrip()}…"


@dataclass(frozen=True)
class Found:
    """about: the words around what was looked for, or how Jarvis answered first."""

    id: str
    title: str
    changed: str
    about: str


@dataclass(frozen=True)
class _Known:
    """What stays in memory of a file, so that not all of them have to be read at every search."""

    stamp: tuple[int, int]
    title: str
    changed: str
    text: str


class Archive:
    def __init__(
        self,
        folder: Path,
        later: Callable[[Callable[[], None]], None] = lambda job: job(),
        now: Callable[[], datetime] = datetime.now,
        is_on: bool = True,
    ) -> None:
        """later: does a job on another thread, one after the other."""
        self.is_on = is_on
        self.on_save_error: Callable[[str], None] = lambda text: None
        self._folder = folder
        self._later = later
        self._now = now
        self._lock = threading.Lock()
        self._talk: Talk | None = None
        self._reply: Turn | None = None
        self._known: dict[str, _Known] = {}
        self._deleted: set[str] = set()
        self._looking = threading.Lock()

    @property
    def current(self) -> str:
        """The id of the conversation that is going on, or ""."""
        talk = self._talk
        return talk.id if talk else ""

    def listen(self, event: Event) -> None:
        """Takes what goes over the bus. Nothing is written here, only on the thread of `later`."""
        kind = event["type"]
        if kind in ("cleared", "recalled"):
            with self._lock:
                self._talk = self.read(event["id"]) if kind == "recalled" else None
                if self._talk:
                    # The owner has taken it back out of the Recycle Bin.
                    self._deleted.discard(self._talk.id)
                self._reply = None
        elif kind == "user":
            names = f"[Attached: {', '.join(event['files'])}]" if event.get("files") else ""
            text = "\n".join(filter(None, (event["text"], names)))
            self._begin(Turn("owner", text, event["time"], event["spoken"], event.get("planned", False)))
        elif kind == "reply_open":
            self._reply = Turn("jarvis", "", event["time"])
            self._begin(self._reply)
        elif reply := self._reply:
            if kind == "reply_text":
                reply.text += event["text"]
            elif kind in ("reply_break", "reply_note"):
                reply.text = reply.text.rstrip() + "\n\n" if reply.text.strip() else ""
            elif kind == "reply_close":
                self._reply = None
                self._save()
            elif kind == "reply_drop":
                self._reply = None
                self._take_out(reply)

    def forget_last(self) -> None:
        """A safety check has stopped the last request, and Claude's conversation holds nothing of it any more."""
        with self._lock:
            asked = [turn for turn in self._talk.turns if turn.who == "owner"] if self._talk else []
        if asked:
            self._take_out(asked[-1])

    def read(self, talk_id: str) -> Talk | None:
        path = self._path(talk_id)
        if not path:
            return None
        try:
            return _parse(json.loads(read_bytes(path).decode("utf-8")), talk_id)
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            log.event("conversation-unreadable")
            return None

    def find(self, words: str = "", most: int = 100, leave_out: str = "") -> tuple[list[Found], int]:
        """The newest first, and how many there are in all. Every one of the words has to be in it."""
        wanted = words.casefold().split()
        with self._looking:
            self._look()
            hits = [
                (talk_id, known)
                for talk_id, known in self._known.items()
                if talk_id != leave_out and all(word in known.text.casefold() for word in wanted)
            ]
        hits.sort(key=lambda hit: (hit[1].changed, hit[0]), reverse=True)
        shown = [
            Found(talk_id, known.title, known.changed, _around(known.text, wanted[0] if wanted else ""))
            for talk_id, known in hits[:most]
        ]
        return shown, len(hits)

    def delete(self, talk_id: str, recycle: Callable[[Path], None]) -> bool:
        """False: there is none with this id. What is said from now on in a deleted conversation begins a new one."""
        path = self._path(talk_id)
        if not path or not path.exists():
            return False
        # A save that is still waiting mustn't bring it back.
        self._deleted.add(talk_id)
        try:
            recycle(path)
        except Exception:
            self._deleted.discard(talk_id)
            raise
        with self._lock:
            if self._talk and self._talk.id == talk_id:
                self._talk = self._reply = None
        return True

    def _begin(self, turn: Turn) -> None:
        with self._lock:
            if not self._talk:
                now = self._now()
                self._talk = Talk(self._unused_id(now), _stamp(now), _stamp(now))
            self._talk.turns.append(turn)
        if turn.who == "owner":
            self._save()

    def _take_out(self, turn: Turn) -> None:
        with self._lock:
            if self._talk:
                self._talk.turns = [other for other in self._talk.turns if other is not turn]
        self._save()

    def _save(self) -> None:
        with self._lock:
            talk = self._talk
            if not talk or not self.is_on:
                return
            talk.changed = _stamp(self._now())
            turns = [asdict(turn) for turn in talk.turns if turn.text.strip()]
            path = self._folder / f"{talk.id}.json"
            value = {"format": 1, "began": talk.began, "changed": talk.changed, "turns": turns}

        def write() -> None:
            if talk.id in self._deleted:
                return
            try:
                if turns:
                    self._folder.mkdir(parents=True, exist_ok=True)
                    write_json(path, value)
                else:
                    path.unlink(missing_ok=True)
            except (SaveError, OSError) as failed:
                self.on_save_error(str(failed))

        self._later(write)

    def _unused_id(self, now: datetime) -> str:
        name, number = f"{now:%Y%m%d-%H%M%S}", 2
        talk_id = name
        while talk_id in self._deleted or (self._folder / f"{talk_id}.json").exists():
            talk_id, number = f"{name}-{number}", number + 1
        return talk_id

    def _path(self, talk_id: str) -> Path | None:
        return self._folder / f"{talk_id}.json" if ID.fullmatch(talk_id) else None

    def _look(self) -> None:
        """Reads the files that are new or have changed."""
        found: dict[str, _Known] = {}
        for path in self._folder.glob("*.json") if self._folder.is_dir() else ():
            if not ID.fullmatch(path.stem):
                continue
            try:
                about = path.stat()
            except OSError:
                continue
            stamp = (about.st_mtime_ns, about.st_size)
            known = self._known.get(path.stem)
            if not known or known.stamp != stamp:
                talk = self.read(path.stem)
                if not talk or not talk.turns:
                    continue
                text = "\n".join(turn.text for turn in talk.turns)
                known = _Known(stamp, talk.title, talk.changed, text)
            found[path.stem] = known
        self._known = found


def _stamp(moment: datetime) -> str:
    return moment.replace(tzinfo=None).isoformat(timespec="seconds")


def _around(text: str, word: str) -> str:
    at = text.casefold().find(word) if word else -1
    start = max(0, at - AROUND) if at >= 0 else 0
    piece = " ".join(text[start : start + 2 * AROUND + len(word)].split())
    before, after = "…" if start else "", "…" if start + 2 * AROUND + len(word) < len(text) else ""
    return f"{before}{piece}{after}"


def _parse(value: Any, talk_id: str) -> Talk:
    if not isinstance(value, dict) or value.get("format") != 1 or not isinstance(value.get("turns"), list):
        raise ValueError("not a conversation")
    if not all(isinstance(value.get(name), str) for name in ("began", "changed")):
        raise ValueError("a conversation needs its times")
    times = [datetime.fromisoformat(value[name]).isoformat() for name in ("began", "changed")]
    return Talk(talk_id, times[0], times[1], list(_parse_turns(value["turns"])))


def _parse_turns(items: Iterable[Any]) -> Iterable[Turn]:
    for item in items:
        if not isinstance(item, dict) or item.get("who") not in ("owner", "jarvis"):
            raise ValueError("a turn needs somebody who speaks")
        if not isinstance(item.get("text"), str) or not isinstance(item.get("time"), str):
            raise ValueError("a turn needs a text and a time")
        yield Turn(item["who"], item["text"], item["time"], bool(item.get("spoken")), bool(item.get("planned")))
