"""The steps of a task in Jarvis's own browser: those for any window, and what only a browser can do."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from jarvis.browser.downloads import DownloadFailed
from jarvis.browser.prompts import web_tools
from jarvis.errors import ToolFailed
from jarvis.hands.cards import app_name, step_in_words
from jarvis.hands.rules import RESULTS, is_private_text, is_search_field, judge_address, names_of
from jarvis.hands.scene import News, Scene
from jarvis.hands.steps import LABELS, PAGE, REFUSED, NotDone, Steps
from jarvis.hands.view import PRIVATE
from jarvis.language import words_of
from jarvis.lines import Line
from jarvis.safety.approvals import make_card
from jarvis.safety.files import PathRefused, judge_read, resolve
from jarvis.safety.levels import ALLOWED, Level, strictest
from jarvis.safety.orders import has_only_their_words, is_mentioned, is_named
from jarvis.safety.urls import CARRIES, LONG, judge_url, values_in
from jarvis.tools.apps import address_card
from jarvis.tools.paths import must_exist, shown

if TYPE_CHECKING:
    from pathlib import Path

    from jarvis.browser.downloads import Coming
    from jarvis.browser.hand import PageHand
    from jarvis.hands.account import Taken
    from jarvis.hands.cards import Words
    from jarvis.hands.link import AppWindow, Control, Done, Expected, View
    from jarvis.safety.approvals import Card
    from jarvis.safety.levels import Ruling
    from jarvis.tools.registry import Services

NO_PAGE = "No page is open in Jarvis's browser yet. Give an address to begin with."
WENT = "Went to {address}."
NOTHING_BEFORE = "There is no page before this one."
ATTACHED = "Put {file} into line {n}."
CAME = "Saved: {path}"
COMING = "Still coming: {path}. It goes on by itself."
NO_DOWNLOAD = "Line {n} points to no file that can be saved."
# So long the owner waits for a file at the end of a task. Longer ones come by themselves.
LAST_WAIT_SECONDS = 45.0
PAUSES = (0.0, 0.7)
DOWNLOAD_SECONDS = 150.0

ATTACH = Line("{file} for {site}. Shall I hand it over?", "{file}, {site} को दे दूँ?")

ABOUT_COOKIES = {"cookie", "cookies", "कुकी", "कुकीज़", "कुकीज"}
# What the buttons of a cookie notice say, and nothing else.
COOKIE_ANSWERS = set(
    "accept agree allow consent enable all cookies cookie and the to i we continue proceed close ok okay got it only "
    "necessary essential required selected selection optional reject decline deny refuse save my choices preferences "
    "settings confirm use of yes no thanks understand understood स्वीकार करें सभी कुकी कुकीज़ कुकीज सहमत ठीक है".split()
)


@dataclass(frozen=True)
class Agreed:
    """A message that the owner has agreed to before the work began, word for word, and to whom it goes."""

    name: str
    text: str
    # What the page may say in the same line behind the name
    behind: re.Pattern[str] | None = None

    def is_to(self, shown: str) -> bool:
        """Whether this line of the page is the one it goes to. With any other word behind it, it is another name."""
        name, shown = " ".join(self.name.split()), " ".join(shown.split())
        if _flat(shown) == _flat(name):
            return True
        behind = shown.removeprefix(f"{name} ")
        return bool(name and behind != shown and self.behind and self.behind.fullmatch(behind))


class WebScene(Scene):
    """The page in Jarvis's own window. Nobody has to look for it, and by asking the owner has agreed to its use."""

    _hand: PageHand

    def _find(self, asked: str) -> AppWindow:
        return self._hand.windows()[0]

    def _ask_for_it(self, view: View) -> None:
        pass

    def pause(self, seconds: float) -> None:
        """A page says by itself when it is ready."""
        super().pause(seconds)
        self._hand.settle()


class WebSteps(Steps):
    _hand: PageHand

    scene = WebScene
    labels = LABELS | {
        "go": "Opening a page",
        "back": "Going back",
        "read_page": "Reading the page",
        "attach": "Attaching a file",
        "download": "Downloading",
    }

    def __init__(
        self, hand: PageHand, services: Services, asked: str, task: str, agreed: Agreed | None = None
    ) -> None:
        super().__init__(hand, services, asked, task)
        self._agreed_before = agreed
        self._downloads = hand.browser.downloads
        self._seen_files = len(self._downloads.files)
        self.files: list[Coming] = []

    def start(self) -> str:
        """Opens the address if there is one, and returns the first message."""
        if self._asked:
            self._go(self._asked)
        elif not self._hand.has_page:
            raise ToolFailed(NO_PAGE)
        return super().start()

    def finish(self, done: bool, report: str) -> str:
        """The owner asked for files, so they hear that they are there and not that they are coming."""
        said = super().finish(done, report)
        self._note_files()
        for coming in self.files:
            self._downloads.wait(coming, self._s.token, LAST_WAIT_SECONDS)
        return said

    # The tools

    def go(self, address: str) -> str:
        words = replace(step_in_words("press", self.app, None), short=f"go to {address}", doing="opening a page")
        taken = self.account.begin(words.short)
        gone_to = self._go(address, words, taken)
        return self._with_files(self._scene.told(WENT.format(address=gone_to), self._scene.news(0.0)))

    def back(self) -> str:
        self._owner.see("going back")
        if not self._hand.back():
            raise NotDone(NOTHING_BEFORE)
        return self._scene.told("Went back.", self._scene.news(0.0))

    def read_page(self) -> str:
        said = self._scene.read()
        if self._scene.why_over:
            raise NotDone(said)
        return self._scene.told(said, News(), without_private(self._hand.text()))

    def attach(self, number: int, file: str, shows: list[int]) -> str:
        control = self._scene.control(number)
        words = replace(step_in_words("press", self.app, None), short=f"attach {file}", doing="attaching a file")
        taken = self.account.begin(words.short)
        try:
            target = resolve(file, self._s.paths)
        except PathRefused as refused:
            raise NotDone(str(refused)) from refused
        ruling = judge_read(target, self._s.paths)
        if ruling.level == Level.BLOCK:
            raise NotDone(REFUSED.format(reason=ruling.reason))
        must_exist(target)
        # Whoever names the file and the site, and says that it goes there, needn't be asked.
        order = "attach" if self._is_named_with_site(target.path) else ""
        ruling = strictest(replace(RESULTS["send"], order=order), ruling)
        self._ask(taken, self._file_card(target.path, ruling), ruling)
        expected = self._as_it_is(control)
        done, news = self._take(words, taken, lambda: self._hand.attach(number, target.path, expected))
        self._answers[number] = target.path.name
        return self._told(ATTACHED.format(file=target.path.name, n=number), done, news, control)

    def download(self, number: int) -> str:
        control = self._scene.control(number)
        self._owner.see("saving a file")
        with self._downloads.expect() as catch:
            if not self._hand.save(number, self._as_it_is(control)):
                raise NotDone(NO_DOWNLOAD.format(n=number))
            try:
                catch.wait(self._s.token, LAST_WAIT_SECONDS, DOWNLOAD_SECONDS)
            except DownloadFailed as failed:
                if failed.kind != "late":
                    raise NotDone(NO_DOWNLOAD.format(n=number)) from failed
        self._s.has_acted.set()
        return self._with_files(f"Line {number} is saved.")

    # What is different here

    def _own_tools(self) -> list[Any]:
        return web_tools(self)

    @property
    def _pauses(self) -> tuple[float, ...]:
        """The page is asked whether it is ready, so there is little to wait for."""
        return PAUSES

    def _agreed(
        self,
        words: Words,
        taken: Taken,
        control: Control,
        judged: tuple[str, Ruling],
        shows: list[int],
        does: str = "",
        option: str = "",
    ) -> Expected:
        """For a notice about cookies nobody asks the owner, nor for a message that they have agreed to already."""
        result, ruling = judged
        if result in ("account", "save", "unknown") and is_cookie_notice(control, self._scene.view):
            judged = "change", ALLOWED
        elif result == "send" and ruling.level != Level.BLOCK and self._is_agreed_before(shows):
            # This one message, once.
            self._agreed_before = None
            judged = result, ALLOWED
        return super()._agreed(words, taken, control, judged, shows, does, option)

    def _is_agreed_before(self, shows: list[int]) -> bool:
        """Whether the page holds exactly the message that the owner has agreed to, and shows to whom it goes."""
        if not self._agreed_before or not self._prove_something(shows, PAGE, is_needed=True):
            return False
        shown = [self._scene.controls[number] for number in shows if number]
        # In the search field stands whom Jarvis has looked for, and that isn't sent with it.
        fields = [one for one in self._scene.view.controls if one.kind == "field" and not is_search_field(one)]
        written = [_flat(one.value) for one in fields if _flat(one.value)]
        return written == [_flat(self._agreed_before.text)] and any(self._agreed_before.is_to(one.name) for one in shown)

    def _told(self, said: str, done: Done, news: News, control: Control | None = None) -> str:
        return self._with_files(super()._told(said, done, news, control))

    def _go(self, address: str, words: Words | None = None, taken: Taken | None = None) -> str:
        """Goes there if the rules or the owner allow it. Returns the whole address."""
        ruling, whole = judge_url(address)
        if ruling in (CARRIES, LONG) and self._hand.links_to(whole):
            # The page has such a link itself. Then the site learns nothing that it doesn't know.
            ruling = ALLOWED
        elif ruling == CARRIES and has_only_their_words(values_in(whole), self._s.said()):
            ruling = ALLOWED
        for judged in (ruling, judge_address(whole, in_browser=True)):
            if judged.level == Level.BLOCK:
                raise (NotDone if words else ToolFailed)(REFUSED.format(reason=judged.reason))
        if not taken:
            self._s.require(ruling, lambda level: address_card(whole, ruling, level, tool="use_browser"))
        elif ruling.level == Level.ASK:
            # By now it can also be a page that has given Claude the idea. So no order covers it.
            card = address_card(whole, ruling, ruling.level, tool="use_browser")
            self._ask(taken, card, replace(ruling, order=""))
        self._s.has_acted.set()
        if words:
            self._owner.see(words.doing)
        try:
            self._hand.go(whole)
        except ToolFailed as failed:
            if words:
                raise NotDone(str(failed)) from failed
            raise
        if taken:
            taken.outcome = "done"
        return whole

    def _is_named_with_site(self, file: Path) -> bool:
        view, said = self._scene.view, self._s.said()
        return is_named(file.stem, said) and is_mentioned(names_of(view.window, view.address), said)

    def _file_card(self, file: Path, ruling: Ruling) -> Card:
        site = app_name(self._scene.view.window, self._scene.view.address)
        question = ATTACH.filled(file=file.name, site=site)
        return make_card(
            tool="use_browser",
            level=ruling.level,
            title=f"Give this file to {site}?",
            rows=[("File", shown(file, self._s.paths)), ("Site", site), ("Why you're asked", ruling.reason)],
            yes="Yes, hand it over",
            spoken=question.en,
            spoken_hindi=question.hi,
        )

    def _note_files(self) -> list[Coming]:
        new = self._downloads.files[self._seen_files :]
        self._seen_files += len(new)
        self.files += new
        return new

    def _with_files(self, told: str) -> str:
        """What has come from the page since the last step, with where it is."""
        lines = []
        for coming in self._note_files():
            self._downloads.wait(coming, self._s.token, 2.0)
            lines.append((CAME if coming.state == "done" else COMING).format(path=coming.path))
        return "\n".join([*lines, told])


def _flat(text: str) -> str:
    return re.sub(r"\s+", "", text)


def is_cookie_notice(control: Control, view: View) -> bool:
    """Whether it is an answer to a notice about cookies, and says nothing else than that."""
    words = set(words_of(control.name.lower()))
    if not words or not words <= COOKIE_ANSWERS:
        return False
    place = next((place for place, other in enumerate(view.controls) if other.number == control.number), 0)
    if control.dialog:
        near = [other for other in view.controls if control.dialog in (other.number, other.dialog)]
    else:
        near = list(view.controls[max(place - 8, 0) : place + 8])
    texts = [other for other in near if other.kind in ("text", "heading", "dialog", "link", "part")]
    said = " ".join(f"{other.name} {other.value}" for other in texts)
    return bool(ABOUT_COOKIES & set(words_of(f"{control.name} {said}".lower())))


def without_private(text: str) -> str:
    """The text of a page line by line, without those that hold a password or a code."""
    lines = re.sub(r"[ \t]+", " ", text).split("\n")
    return "\n".join(PRIVATE if is_private_text(line) else line for line in lines)
