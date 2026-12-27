"""Opening and closing apps, and opening web pages and files for the owner."""

from __future__ import annotations

import contextlib
import difflib
import re
import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TypeVar

from jarvis.errors import ToolFailed
from jarvis.lines import OPEN_DRAFT, OPEN_WEBSITE
from jarvis.pc.base import PcProblem
from jarvis.safety.approvals import Block, make_card
from jarvis.safety.files import judge_open, resolve
from jarvis.safety.urls import DRAFTS, GMAIL, LONGEST_ADDRESS, WHATSAPP, draft_in, host_of, judge_url, sent_along
from jarvis.tools.paths import check_again, must_exist, not_blocked, shown

if TYPE_CHECKING:
    from jarvis.pc.base import AppEntry, Pc, WindowInfo
    from jarvis.safety.approvals import Card
    from jarvis.safety.levels import Level, Ruling
    from jarvis.safety.urls import Draft
    from jarvis.tools.registry import Services

T = TypeVar("T")

LIST_IS_OLD_AFTER = 60.0
SIMILAR = 0.8
MOST_CLOSEST = 5
MOST_MATCHES = 8
# How the title of a browser's window ends, behind that of the page in front. A web app that is installed has no such end.
BROWSERS = {
    "chrome.exe": "google chrome",
    "msedge.exe": "microsoft edge",
    "firefox.exe": "mozilla firefox",
    "brave.exe": "brave",
    "opera.exe": "opera",
}
CLOSING_SECONDS = 3.0
LOOK_EVERY = 0.2
TOO_LONG = (
    f"This draft is too long for a web address, which can have {LONGEST_ADDRESS} characters. Shorten it. Or save the "
    "text as a file, open that for the owner, and leave it out of the address."
)


class AppList:
    """The installed apps. Asking Windows takes seconds, so the answer is kept."""

    def __init__(self) -> None:
        self._apps: list[AppEntry] | None = None
        self._read_at = 0.0
        self._lock = threading.Lock()

    def prepare(self, pc: Pc) -> None:
        """Reads the list before anybody needs it. If that fails, whoever needs it first tries again."""
        with self._lock, contextlib.suppress(PcProblem):
            if self._apps is None:
                self._read(pc)

    def find(self, name: str, pc: Pc) -> list[AppEntry]:
        """The apps that match best. An old list is read again before the answer is that there is none."""
        with self._lock:
            if self._apps is None:
                self._read(pc)
            found = _best_matches(name, self._apps, lambda app: [app.name])
            if not found and time.monotonic() - self._read_at > LIST_IS_OLD_AFTER:
                self._read(pc)
                found = _best_matches(name, self._apps, lambda app: [app.name])
            return found

    def closest(self, name: str) -> list[str]:
        names = {app.name for app in self._apps or []}
        return sorted(names, key=lambda known: _likeness(name, known), reverse=True)[:MOST_CLOSEST]

    def _read(self, pc: Pc) -> None:
        self._apps = pc.installed_apps()
        self._read_at = time.monotonic()


def tools(s: Services) -> list[Any]:
    from anthropic import beta_tool

    @beta_tool(eager_input_streaming=True)
    def open_app(name: str) -> str:
        """Open an app that is installed on this PC, by the name the owner would use for it.

        It opens the app and nothing else. To open a file use open_file, and for a web page use open_website. If several apps match, nothing is opened and the result lists them.

        Args:
            name: The app's name, such as "Spotify" or "Word".
        """
        found = s.apps.find(name, s.pc)
        if not found:
            raise ToolFailed(
                f'No installed app matches "{name}". The closest names are: {", ".join(s.apps.closest(name))}.'
            )
        names = list(dict.fromkeys(app.name for app in found))
        if len({_plain(known) for known in names}) > 1:
            raise ToolFailed(
                f'Several apps match "{name}": {", ".join(names[:MOST_MATCHES])}. '
                "Ask the owner which one, or use the full name."
            )
        s.token.check()
        s.pc.open_app(found[0])
        return f"Opened {found[0].name}."

    @beta_tool(eager_input_streaming=True)
    def close_app(name: str) -> str:
        """Ask an open app to close, like clicking the X on its windows. It is never forced, so the app may first ask the owner to save their work.

        Args:
            name: The app's name, or part of the title of its window.
        """
        windows = s.pc.windows()
        by_program = _best_matches(name, windows, _program_names)
        found = by_program or _with_title(name, windows)
        programs = _programs(found)
        if not found:
            if _plain(name) == "jarvis":
                raise ToolFailed("Jarvis can't close itself. The owner can close its window.")
            open_now = ", ".join(_programs(windows)) or "nothing"
            raise ToolFailed(f'No open window matches "{name}". Open now: {open_now}.')
        if len(programs) > 1:
            raise ToolFailed(f'Several open apps match "{name}": {", ".join(programs)}.')
        if not by_program and any(_has_tabs(window) for window in found):
            raise ToolFailed(
                f'"{name}" is a page in {programs[0]}. Jarvis can\'t close one tab, and closing {programs[0]} would close '
                "all of them, so nothing was closed. Ask the owner whether to close it all."
            )
        s.token.check()
        handles = {window.handle for window in found}
        for handle in handles:
            s.pc.close_window(handle)
        if _are_closed(s, handles):
            return f"Closed {programs[0]}."
        return f"Asked {programs[0]} to close, but it is still open. It may be asking the owner to save something."

    @beta_tool(eager_input_streaming=True)
    def open_website(url: str) -> str:
        """Open a web page in the owner's browser, for the owner to look at. To read a page yourself, use web_fetch.

        Args:
            url: The full address, starting with https:// or http://.
        """
        ruling, address = judge_url(url)
        if len(address) > LONGEST_ADDRESS and host_of(address) in (GMAIL, WHATSAPP):
            raise ToolFailed(TOO_LONG)
        s.require(ruling, lambda level: _card(address, ruling, level))
        s.pc.open_url(address)
        return f"Opened {address} in the owner's browser."

    @beta_tool(eager_input_streaming=True)
    def open_file(path: str) -> str:
        """Open a file or folder with the app Windows normally uses for it, so that the owner can see or hear it. To read a file yourself, use read_file.

        Args:
            path: The full path, or one that starts with Desktop, Documents, Downloads, Pictures, Music or Videos.
        """
        target = resolve(path, s.paths)
        ruling = not_blocked(judge_open(target, s.paths, is_own=s.own_files.has(target.path)))
        must_exist(target)
        s.require(
            ruling,
            lambda level: make_card(
                tool="open_file",
                level=level,
                title="Open this file?",
                rows=[("File", shown(target.path, s.paths)), ("Warning", ruling.reason)],
                yes="Yes, open it",
            ),
        )
        check_again(s, {path: target})
        s.pc.open_path(target.path)
        return f"Opened {target.path}."

    return [open_app, close_app, open_website, open_file]


def _card(address: str, ruling: Ruling, level: Level) -> Card:
    if ruling in DRAFTS.values() and (draft := draft_in(address)):
        return _draft_card(draft, ruling, level)
    blocks = [Block("Full address", "text", address)]
    if sent := sent_along(address):
        blocks.insert(0, Block("What goes to the site", "text", sent))
    return make_card(
        tool="open_website",
        level=level,
        title="Open this web page?",
        rows=[("Site", host_of(address)), ("Why you're asked", ruling.reason)],
        blocks=blocks,
        yes="Yes, open it",
        spoken=OPEN_WEBSITE.en,
        spoken_hindi=OPEN_WEBSITE.hi,
    )


def _draft_card(draft: Draft, ruling: Ruling, level: Level) -> Card:
    is_mail = draft.app == "Gmail"
    copies = [(label, people) for label, people in (("Cc", draft.cc), ("Bcc", draft.bcc)) if people]
    return make_card(
        tool="open_website",
        level=level,
        title="Open this email draft?" if is_mail else "Open this WhatsApp draft?",
        rows=[
            ("To", draft.to or f"You choose in {draft.app}"),
            *copies,
            *([("Subject", draft.subject or "None")] if is_mail else []),
            ("Why you're asked", ruling.reason),
            ("What happens", "Jarvis doesn't send it. You press Send yourself."),
        ],
        blocks=[Block("Text" if is_mail else "Message", "text", draft.text)] if draft.text else [],
        yes="Yes, open it",
        spoken=OPEN_DRAFT.en,
        spoken_hindi=OPEN_DRAFT.hi,
    )


def _best_matches(asked: str, things: list[T], names_of: Callable[[T], list[str]]) -> list[T]:
    """The things whose name fits what was asked for, but only those that fit best."""
    wanted = _plain(asked)
    if not wanted:
        return []
    fits: tuple[Callable[[str], bool], ...] = (
        lambda name: name == wanted,
        lambda name: name.startswith(wanted) or wanted.startswith(f"{name} "),
        lambda name: set(wanted.split()) <= set(name.split()),
        lambda name: difflib.SequenceMatcher(None, wanted, name).ratio() >= SIMILAR,
    )
    for fit in fits:
        found = [thing for thing in things if any(fit(_plain(name)) for name in names_of(thing) if _plain(name))]
        if found:
            return found
    return []


def _plain(name: str) -> str:
    """Small letters and digits only, with single spaces between the words."""
    return " ".join(re.sub(r"[\W_]+", " ", name.lower()).split())


def _likeness(asked: str, name: str) -> float:
    return difflib.SequenceMatcher(None, _plain(asked), _plain(name)).ratio()


def _program_names(window: WindowInfo) -> list[str]:
    return [window.program.rpartition(".")[0] or window.program, window.description]


def _with_title(asked: str, windows: list[WindowInfo]) -> list[WindowInfo]:
    wanted = _plain(asked)
    return [window for window in windows if wanted and wanted in _plain(window.title)]


def _has_tabs(window: WindowInfo) -> bool:
    end = BROWSERS.get(window.program.lower())
    return end is not None and _plain(window.title).endswith(end)


def _programs(windows: list[WindowInfo]) -> list[str]:
    return list(dict.fromkeys(window.description or window.program for window in windows))


def _are_closed(s: Services, handles: set[int]) -> bool:
    until = time.monotonic() + CLOSING_SECONDS
    while handles & {window.handle for window in s.pc.windows()}:
        if time.monotonic() >= until or s.token.wait(LOOK_EVERY):
            return False
    return True
