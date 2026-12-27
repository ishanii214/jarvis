"""Jarvis's browser as a hand: what a task sees of the page, and the steps that it takes there.

The rules, the cards and the loop for the windows of other apps work here just as they do there.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from jarvis.browser.page import Covered, Dialog, NotThere, PageProblem
from jarvis.browser.window import NoWindow
from jarvis.browser.wire import WireProblem
from jarvis.errors import ToolFailed
from jarvis.hands.link import (
    OWN_BROWSER,
    AppWindow,
    Control,
    Done,
    HandProblem,
    StepFailed,
    View,
    as_value,
    without_counts,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from jarvis.browser.browser import Browser
    from jarvis.browser.page import Page, Reading
    from jarvis.cancel import CancelToken
    from jarvis.hands.link import Doing, Expected, State

# Small things that pages like to draw themselves, over the one that takes the click
SMALL = {"tick box", "option", "switch"}
SAYS = "This page says"
# Not the title of the page. Pages can call themselves anything, such as "Private Browsing".
WINDOW = "Jarvis's browser"
LEAVING = "Leave this page? What was typed in there is lost."


@dataclass(frozen=True)
class Question:
    """A question of the page in a small window of the browser, with the numbers of its controls."""

    dialog: Dialog
    window: int
    message: int
    field: int
    yes: int
    no: int


class PageHand:
    """The Hand of link.py, for the page in Jarvis's own window."""

    def __init__(self, browser: Browser, token: CancelToken) -> None:
        self.on_doing: Callable[[Doing], None] = lambda doing: None
        self.browser = browser
        self._token = token
        self._question: Question | None = None
        self._answer = ""
        self._reading: Reading | None = None
        self._is_ended = threading.Event()

    # What only this hand can do

    @property
    def has_page(self) -> bool:
        """Whether something is open that one can go on with."""
        with _as_problems():
            return self.browser.window.is_open and self._page.address.startswith("http")

    def settle(self) -> None:
        """Waits until the page is ready, but no longer than a moment."""
        with _as_problems():
            self._page.wait_until_quiet(self._token)

    def links_to(self, address: str) -> bool:
        """Whether the page has a link to exactly this address."""
        with _as_problems():
            return self._page.has_link(address)

    def save(self, number: int, expected: Expected) -> bool:
        """Saves what a link, picture or video points to. False: it points to nothing."""
        self._check(expected, number)
        with _as_problems():
            try:
                return self._page.save(number, self.browser.downloads, self._token)
            except NotThere as gone:
                raise StepFailed("gone", number) from gone

    def go(self, address: str) -> None:
        """Raises ToolFailed when the page can't be opened."""
        with _as_problems():
            try:
                self._page.go(address, self._token)
            except PageProblem as problem:
                raise ToolFailed(str(problem)) from problem

    def back(self) -> bool:
        with _as_problems():
            return self._page.back(self._token)

    def text(self) -> str:
        with _as_problems():
            return self._page.text()

    def attach(self, number: int, file: Path, expected: Expected) -> Done:
        self._check(expected)
        with _as_problems():
            try:
                self._page.attach(number, [file])
            except NotThere as gone:
                raise StepFailed("no file", number) from gone
            except Covered as covered:
                raise StepFailed("covered", number, (str(covered),)) from covered
        return Done()

    # What every hand can do

    def windows(self) -> list[AppWindow]:
        return [self._window]

    def take(self, window: AppWindow) -> AppWindow:
        return window

    def read(self) -> View | None:
        if self._is_ended.is_set():
            raise HandProblem("ended")
        with _as_problems():
            page = self._page
            if not page.dialog:
                try:
                    self._reading = page.read()
                except WireProblem as problem:
                    if problem.kind != "dialog":
                        raise
            return self._with_question(page.dialog) if page.dialog else self._view()

    def press(self, number: int, expected: Expected) -> Done:
        control = self._check(expected, number)
        if self._question:
            self._press_answer(number)
            return Done()
        with _as_problems():
            try:
                self._page.press(number)
            except NotThere as gone:
                raise StepFailed("gone", number) from gone
            except Covered as covered:
                if control.kind not in SMALL:
                    raise StepFailed("covered", number, (str(covered),)) from covered
                self._page.press_by_script(number)
            if self._page.asks_for_file:
                raise StepFailed("wants a file", number)
        return Done()

    def choose(self, number: int, option: str, expected: Expected) -> Done:
        control = self._check(expected, number)
        if control.kind == "slider":
            try:
                option = f"{float(option.strip().rstrip('%')):g}"
            except ValueError:
                raise StepFailed("no number", number) from None
        with _as_problems():
            try:
                options = self._page.choose(number, option)
            except NotThere as gone:
                raise StepFailed("gone", number) from gone
        if options:
            raise StepFailed("no option", number, tuple(options))
        return Done()

    def fill(self, number: int, text: str, add: bool, by_keys: bool, expected: Expected) -> Done:
        self._check(expected, number)
        if self._question:
            self._answer = f"{self._answer}{text}" if add else text
            return Done()
        with _as_problems():
            try:
                self._page.fill(number, text, add, by_keys)
            except NotThere as gone:
                raise StepFailed("gone", number) from gone
            except Covered as covered:
                raise StepFailed("no cursor", number) from covered
        return Done(typed=len(text) if by_keys else None)

    def key(self, number: int, key: str, expected: Expected) -> Done:
        self._check(expected, number)
        if self._question:
            if key in ("Enter", "Escape"):
                self._press_answer(self._question.yes if key == "Enter" else self._question.no)
            return Done()
        with _as_problems():
            try:
                if number:
                    self._page.focus(number)
                self._page.key(key, self._page.session_of(number))
            except NotThere as gone:
                raise StepFailed("gone", number) from gone
            except Covered as covered:
                raise StepFailed("no cursor", number) from covered
        return Done()

    def scroll(self, number: int, to: str) -> Done:
        with _as_problems():
            try:
                self._page.scroll(number, to)
            except NotThere as gone:
                raise StepFailed("gone", number) from gone
        return Done()

    def end(self) -> None:
        self._is_ended.set()
        self.browser.interrupt()

    @property
    def _page(self) -> Page:
        return self.browser.page()

    @property
    def _window(self) -> AppWindow:
        return AppWindow(self.browser.window.handle, WINDOW, OWN_BROWSER, WINDOW, "", elevated=False)

    def _view(self) -> View:
        self._question = None
        now = self._reading
        texts: dict[int, list[str]] = {}
        for one in now.controls:
            if one.dialog and one.kind in ("text", "heading"):
                texts.setdefault(one.dialog, []).append(one.name)
        controls = tuple(
            replace(one, value=as_value(texts.get(one.number, []))) if one.kind == "dialog" else one
            for one in now.controls
        )
        return View(self._window, now.title, now.address, controls)

    def _with_question(self, dialog: Dialog) -> View:
        """While it is open, nothing else on the page can be used, and it can't be read either."""
        if self._question is None or self._question.dialog is not dialog:
            first = self._page.new_numbers(5)
            self._question = Question(dialog, *range(first, first + 5))
            self._answer = dialog.text
        asked, now = self._question, self._reading
        address = now.address if now else self.browser.window.address
        message = LEAVING if dialog.kind == "beforeunload" else dialog.message

        def control(number: int, kind: str, name: str, value: str = "", can: tuple[str, ...] = ()) -> Control:
            depth, inside = (0, 0) if kind == "dialog" else (1, asked.window)
            return Control(number, depth, kind, name, value, dialog=inside, address=address, can=can)

        controls = [control(asked.window, "dialog", SAYS, as_value([message])), control(asked.message, "text", message)]
        if dialog.kind == "prompt":
            field = control(asked.field, "field", message or "Answer", self._answer, ("fill",))
            controls.append(replace(field, is_one_line=True))
        yes = "Leave" if dialog.kind == "beforeunload" else "OK"
        controls.append(control(asked.yes, "button", yes, can=("press",)))
        if dialog.kind != "alert":
            stays = "Stay" if dialog.kind == "beforeunload" else "Cancel"
            controls.append(control(asked.no, "button", stays, can=("press",)))
        return View(self._window, now.title if now else "", address, tuple(controls))

    def _press_answer(self, number: int) -> None:
        asked, self._question = self._question, None
        with _as_problems():
            self._page.answer_dialog(number == asked.yes, self._answer)

    def _check(self, expected: Expected, number: int = 0) -> Control | None:
        """Reads the page once more. Nothing that the step rests on may have changed since Claude has decided on it."""
        view = self.read()
        if view is None:
            raise HandProblem("closed")
        there = {one.number: one for one in view.controls}
        for other, state in expected.items():
            if other == 0:
                title, address, _ = state
                is_same = title is None or without_counts(title) == without_counts(view.title)
                if not is_same or (address is not None and _bare(address) != _bare(view.address)):
                    raise StepFailed("changed", 0)
            elif other not in there:
                raise StepFailed("gone", other)
            elif not _is_as_it_was(there[other], state):
                raise StepFailed("changed", other)
        return there.get(number)


def _is_as_it_was(control: Control, state: State) -> bool:
    return all(wanted is None or wanted == there for wanted, there in zip(state, control.state, strict=True))


def _bare(address: str) -> str:
    """Without the part behind the #, which many pages change while one scrolls."""
    return address.partition("#")[0]


@contextmanager
def _as_problems() -> Iterator[None]:
    """What goes wrong on the way to the page, in the words of a hand."""
    try:
        yield
    except WireProblem as problem:
        # Nobody can tell whether the page has got the step.
        kinds = {"gone": "closed", "stopped": "ended"}
        raise HandProblem(kinds.get(problem.kind, "silent"), is_sure=False) from problem
    except NoWindow as problem:
        raise ToolFailed(str(problem)) from problem
