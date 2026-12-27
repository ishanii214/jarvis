"""One request as the owner sees and hears it: Jarvis's turn in the conversation, and the steps in the activity list."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from jarvis.lines import ONE_MOMENT, Line

if TYPE_CHECKING:
    from datetime import datetime

    from jarvis.events import Event
    from jarvis.language import Language
    from jarvis.voice.text import SpeechFeed

# After any tool Claude has to be asked again, so more than a second goes by in any case.
MOMENT_SECONDS = 0.8


class Turn:
    """The text of one request, on screen and aloud.

    A stretch is text with nothing in between. Each one starts a new paragraph, and its beginning is read aloud.
    """

    def __init__(self, emit: Callable[[Event], None], speech: SpeechFeed, now: Callable[[], datetime]) -> None:
        self._emit = emit
        self._speech = speech
        self._now = now
        self.is_open = False
        self._stretch_has_text = False
        self._needs_break = False

    def start_request(self) -> None:
        self.is_open = self._stretch_has_text = self._needs_break = False
        self._speech.start_request()
        self._speech.begin()

    def add(self, text: str) -> None:
        if text:
            self._show(text)
            self._speech.add(text)

    def _show(self, text: str) -> None:
        self._open()
        if self._needs_break:
            self._emit({"type": "reply_break"})
        self._needs_break = False
        self._stretch_has_text = True
        self._emit({"type": "reply_text", "text": text})

    def start_stretch(self) -> None:
        self._speech.end()
        self._speech.begin()
        self._needs_break = self._needs_break or self._stretch_has_text
        self._stretch_has_text = False

    def add_note(self, text: str) -> None:
        """Shows what Claude says about its work. The page itself starts a new paragraph after it."""
        self.start_stretch()
        self._open()
        self._needs_break = False
        self._emit({"type": "reply_note", "text": text})
        self._speech.note(text)

    def add_own(self, line: Line, language: Language, is_said: bool = True) -> None:
        """Shows and says something that comes from Jarvis itself, just like a reply. Of what Claude writes in
        another language than English, the built-in voice says nothing, but of this it knows the English."""
        self.start_stretch()
        if not is_said:
            self._show(line.said_in(language))
        elif language != "en":
            self._show(line.said_in(language))
            self._speech.say_line(line, language)
        else:
            self.add(line.en)
            self._speech.end()

    def close(self, note: str = "") -> None:
        """Ends the turn. What is on screen stays, but an unfinished sentence isn't read aloud."""
        self._speech.drop()
        if self.is_open:
            self._emit({"type": "reply_close", "note": note})
        self.is_open = False

    def take_back(self) -> None:
        self._speech.drop()
        if self.is_open:
            self._emit({"type": "reply_drop"})
        self.is_open = False

    def _open(self) -> None:
        if not self.is_open:
            self.is_open = True
            self._emit({"type": "reply_open", "time": f"{self._now():%H:%M}"})


@dataclass
class _Step:
    id: str
    label: str
    detail: str
    since: float
    moment: threading.Timer


class Steps:
    """A line in the activity list for every tool call, also for the web searches that run at Claude's."""

    def __init__(self, emit: Callable[[Event], None], speech: SpeechFeed) -> None:
        self._emit = emit
        self._speech = speech
        self._open: dict[str, _Step] = {}

    def start(self, step_id: str, label: str, detail: str) -> None:
        moment = threading.Timer(MOMENT_SECONDS, self._ask_for_patience)
        moment.name, moment.daemon = "moment", True
        step = _Step(step_id, label, detail, time.monotonic(), moment)
        self._open[step_id] = step
        self._show(step, "running")
        moment.start()

    def end(self, step_id: str, status: str) -> None:
        step = self._open.pop(step_id, None)
        if step:
            step.moment.cancel()
            self._show(step, status)

    def end_all(self, status: str) -> None:
        for step_id in list(self._open):
            self.end(step_id, status)

    def skip(self, step_id: str, label: str, detail: str) -> None:
        """Lists a call that isn't run at all."""
        self._emit({"type": "step", "id": step_id, "label": label, "detail": detail, "status": "not_run", "seconds": 0})

    def show_waiting(self, waits: bool) -> None:
        """Marks what is running as waiting for the owner, or as running again."""
        for step in list(self._open.values()):
            self._show(step, "waiting" if waits else "running")

    def _show(self, step: _Step, status: str) -> None:
        event: dict[str, Any] = {"type": "step", "id": step.id, "label": step.label, "detail": step.detail}
        self._emit(event | {"status": status, "seconds": round(time.monotonic() - step.since, 1)})

    def _ask_for_patience(self) -> None:
        if not self._speech.said_something:
            self._speech.say_line(ONE_MOMENT)
