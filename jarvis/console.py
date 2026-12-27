"""A chat in the console, without voice. The lines can also come through a pipe."""

from __future__ import annotations

import queue
import re
import sys
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from jarvis import log

if TYPE_CHECKING:
    from jarvis.app import App
    from jarvis.events import Event

NEEDS_KEY = "Jarvis needs your Claude key first. Start it with Start Jarvis.bat and paste the key there."
NO_KEY_CODE = 2
OWNER, CARD, JARVIS = "You: ", "Yes or no? ", "Jarvis: "
LOOK_AGAIN_SECONDS = 0.05


def run_console(app: App) -> int:
    screen = _Screen(app)
    app.bus.subscribe(screen.put)
    app.start()
    while True:
        try:
            while not screen.is_owners_turn():
                time.sleep(LOOK_AGAIN_SECONDS)
            if screen.needs_key:
                screen.say(NEEDS_KEY)
                return NO_KEY_CODE
            line = screen.read_line()
        except KeyboardInterrupt:
            if not app.busy:
                return 0
            app.stop_everything()
            continue
        words = line.strip()
        if not line or words.lower() in ("quit", "exit"):
            return 0
        if words == "/new":
            app.new_conversation()
        else:
            app.send_text(words, spoken=False)


class _Screen:
    """Prints what happens, one thing after the other. The thread `console` does it, so that a reminder also appears
    while a line is being typed.
    """

    def __init__(self, app: App) -> None:
        self.needs_key = False
        self._app = app
        self._things: queue.SimpleQueue[Event | Callable[[], None]] = queue.SimpleQueue()
        self._open_card = ""
        self._card_at_prompt = ""
        self._is_reading = False
        self._prompt_stands = False
        self._is_new_line = True
        self._is_reply_new = False
        self._steps: set[str] = set()
        threading.Thread(target=self._run, name="console", daemon=True).start()

    # Called by the main thread

    def put(self, event: Event) -> None:
        self._things.put(event)

    def is_owners_turn(self) -> bool:
        """Whether a line is wanted, once everything that has happened until now is on the screen."""
        is_ready = self._app.ready
        self._wait_for(lambda: None)
        return is_ready or bool(self._open_card) or self.needs_key

    def read_line(self) -> str:
        self._wait_for(self._start_reading)
        line = ""
        try:
            line = sys.stdin.readline()
            return line
        finally:
            self._wait_for(lambda: self._stop_reading(was_typed=bool(line) and sys.stdin.isatty()))

    def say(self, text: str) -> None:
        self._wait_for(lambda: self._print_line(text))

    def _wait_for(self, action: Callable[[], None]) -> None:
        """Does something on the thread of the screen, after all that waits there already."""
        done = threading.Event()

        def act() -> None:
            action()
            done.set()

        self._things.put(act)
        # On Windows, Ctrl+C gets through only between two waits.
        while not done.wait(LOOK_AGAIN_SECONDS):
            pass

    # Everything below runs on the thread `console`.

    def _run(self) -> None:
        while True:
            thing = self._things.get()
            try:
                if callable(thing):
                    thing()
                else:
                    self._show(thing)
                if self._is_reading and not self._prompt_stands and (self._open_card or self._app.ready):
                    self._show_prompt()
            except Exception:
                log.error("console")

    def _show_prompt(self) -> None:
        self._start_line()
        self._write(CARD if self._open_card else OWNER)
        self._prompt_stands = True
        self._card_at_prompt = self._open_card

    def _start_reading(self) -> None:
        self._is_reading = True

    def _stop_reading(self, was_typed: bool) -> None:
        self._is_reading = self._prompt_stands = False
        # The Enter key has moved the cursor already.
        self._is_new_line = self._is_new_line or was_typed

    def _show(self, event: Event) -> None:
        kind = event["type"]
        if kind == "reply_open":
            self._is_reply_new = True
        elif kind == "reply_text":
            if self._is_reply_new:
                self._start_line()
                self._write(JARVIS)
            self._is_reply_new = False
            self._write(event["text"])
        elif kind == "reply_break":
            self._start_line()
        elif kind == "reply_note":
            self._print_line(event["text"])
        elif kind == "reply_close":
            self._start_line()
            if event["note"]:
                self._print_line(f"({event['note']})")
        elif kind == "reply_drop":
            self._print_line("(Claude has taken that back.)")
        elif kind == "sources":
            for source in event["items"]:
                self._print_line(f"Source: {source['title']}, {source['url']}")
        elif kind == "step":
            self._show_step(event)
        elif kind in ("notice", "problem"):
            link = f" {event['link']}" if event["link"] else ""
            self._print_line(f"! {event['text']}{link}")
        elif kind in ("hint", "reminder"):
            self._print_line(f"! {event['text']}")
        elif kind == "countdown":
            if event["at"]:
                self._print_line(f"! {event['text']} at {event['at']}. Ask me to cancel it if you don't want that.")
            else:
                self._print_line(f"! {event['text']} in {event['seconds']} seconds. Type stop to stop it.")
        elif kind == "card":
            self._show_card(event)
        elif kind == "card_close" or (kind == "accepted" and self._open_card == self._card_at_prompt):
            # An answer that was accepted counts at once. The next card may be here before the old one is reported closed.
            self._open_card = ""
        elif kind == "key_panel":
            self.needs_key = event["open"]

    def _show_step(self, event: Event) -> None:
        if event["id"] not in self._steps and event["status"] == "running":
            self._steps.add(event["id"])
            self._print_line(f"[{event['label']}] {event['detail']}".rstrip())

    def _show_card(self, event: Event) -> None:
        self._open_card = event["id"]
        self._print_line(f"--- {event['title']}")
        for label, text in event["rows"]:
            self._print_line(f"{label}: {text}")
        for block in event["blocks"]:
            self._print_line(f"{block['label']}:\n{block['text']}")
        self._print_line(f"--- No answer within {round(event['seconds'] / 60)} minutes counts as no.")

    def _print_line(self, text: str) -> None:
        """Whatever a text contains, only its first line starts at the edge. So nothing that Claude has written can pass
        for a line of Jarvis's own.
        """
        self._start_line()
        self._write(text.replace("\n", "\n  | ") + "\n")

    def _start_line(self) -> None:
        if not self._is_new_line:
            self._write("\n")

    def _write(self, text: str) -> None:
        if self._prompt_stands:
            self._prompt_stands = False
            self._write("\n")
        # Control characters could move the cursor and write over a card.
        text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)
        if text:
            sys.stdout.write(text)
            sys.stdout.flush()
            self._is_new_line = text.endswith("\n")
