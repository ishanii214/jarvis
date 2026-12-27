"""One page of the browser: opening an address, reading what is on it, and using it as a person would.

page.js reads it. It runs in a world of its own inside every page, which the page itself can't see.
"""

from __future__ import annotations

import base64
import json
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jarvis.browser.downloads import mark_as_from_the_web, name_of_file
from jarvis.browser.wire import ANSWER_SECONDS, Sent, WireProblem
from jarvis.hands.link import Control

if TYPE_CHECKING:
    from collections.abc import Iterable

    from jarvis.browser.downloads import Coming, Downloads
    from jarvis.browser.wire import Wire
    from jarvis.cancel import CancelToken

READER = Path(__file__).with_name("page.js")
WORLD = "jarvis"
BLANK = "about:blank"
OPEN_SECONDS = 40.0
# A page is quiet when nothing has been added to it for this long.
STILL_SECONDS, LONGEST_LOADING = 0.4, 12.0
LOOK_EVERY = 0.08
# Pages that go on loading advertisements for ever have been readable for long by then.
READABLE_SECONDS = 3.0
MOST_FRAMES, DEEPEST_FRAME = 12, 3
# The first time a page is read after a rest, Windows may have to bring back its memory from the disk.
READ_SECONDS = 25.0
CLICK_SECONDS = 6.0
PICTURE_SECONDS = 10.0
PIECE = 2**20

VISIBLE, SEARCH, PASSWORD, ONE_LINE = 1, 2, 4, 8
WAYS = {"p": "press", "c": "choose", "f": "fill", "t": "type", "s": "scroll", "a": "attach"}
IS_FRAME = "F"
# What a page has written itself belongs to it.
WRITTEN_BY_THE_PAGE = ("about:", "blob:", "data:")
# The fields of a control that hold numbers of controls
LINKED = ("number", "dialog", "heading")
# Fields that take a value as a whole, and no typing
SET_AT_ONCE = {"date", "time", "datetime-local", "month", "week", "color", "range"}
EDITOR = "editor"
SHIFT = 8

# name: what the page calls the key, its code, its number, and the text that it types
KEYS = {
    "Enter": ("Enter", "Enter", 13, "\r"),
    "Escape": ("Escape", "Escape", 27, ""),
    "Tab": ("Tab", "Tab", 9, ""),
    "Up": ("ArrowUp", "ArrowUp", 38, ""),
    "Down": ("ArrowDown", "ArrowDown", 40, ""),
    "Left": ("ArrowLeft", "ArrowLeft", 37, ""),
    "Right": ("ArrowRight", "ArrowRight", 39, ""),
    "Page Up": ("PageUp", "PageUp", 33, ""),
    "Page Down": ("PageDown", "PageDown", 34, ""),
    "Home": ("Home", "Home", 36, ""),
    "End": ("End", "End", 35, ""),
    "Backspace": ("Backspace", "Backspace", 8, ""),
    "Delete": ("Delete", "Delete", 46, ""),
}

NOT_REACHED = "That page can't be reached: {why}."
REASONS = {
    "ERR_NAME_NOT_RESOLVED": "there is no such site, or the PC has no internet connection",
    "ERR_INTERNET_DISCONNECTED": "the PC has no internet connection",
    "ERR_CONNECTION_REFUSED": "the site doesn't answer",
    "ERR_CONNECTION_TIMED_OUT": "the site doesn't answer",
    "ERR_TIMED_OUT": "the site doesn't answer",
    "ERR_ADDRESS_UNREACHABLE": "the site doesn't answer",
    "ERR_CERT_DATE_INVALID": "its security certificate has run out",
    "ERR_CERT_AUTHORITY_INVALID": "its security certificate isn't valid",
    "ERR_CERT_COMMON_NAME_INVALID": "its security certificate belongs to another site",
    "ERR_BLOCKED_BY_CLIENT": "the browser has blocked it",
}


class PageProblem(Exception):
    """The page can't be opened or used. The message is one plain sentence."""


class NotThere(Exception):
    """What was to be used isn't on the page any more."""


class Covered(Exception):
    """Something lies over what was to be pressed. The text says what."""


@dataclass
class Dialog:
    """A question that the page asks in a small window of the browser. Nothing on the page moves until it is answered.

    kind: alert, confirm, prompt or beforeunload.
    """

    kind: str
    message: str
    text: str
    session: str


@dataclass(frozen=True)
class Reading:
    """The page as it was at that moment. scroll: how far down it is, its whole length, and how much is in view."""

    title: str
    address: str
    controls: tuple[Control, ...]
    scroll: tuple[int, int, int] = (0, 0, 0)


@dataclass(eq=False)
class Frame:
    """A page, or a page inside a page. holder: the number that page.js of the outer page has given it."""

    session: str
    id: str
    outer: Frame | None = None
    holder: int = 0
    world: int = 0
    document: str = ""
    address: str = ""
    title: str = ""
    inner: dict[tuple[str, int], Frame] = field(default_factory=dict)

    @property
    def level(self) -> int:
        return self.outer.level + 1 if self.outer else 0


class Page:
    def __init__(self, wire: Wire) -> None:
        self._wire = wire
        self._script = READER.read_text(encoding="utf-8")
        self._lock = threading.RLock()
        self._now: Sent | None = None
        self.dialog: Dialog | None = None
        self._chooser: dict[str, Any] | None = None
        self._loading: set[str] = set()
        self._sessions: dict[str, str] = {}
        self._prepared: set[str] = set()
        self._numbers: dict[tuple[str, int], int] = {}
        self._places: dict[int, tuple[Frame, int]] = {}
        self._known_as: dict[int, tuple[str, str, str]] = {}
        self._last_number = 0
        wire.listen("Page.javascriptDialogOpening", self._dialog_opens)
        wire.listen("Page.javascriptDialogClosed", self._dialog_closes)
        wire.listen("Page.fileChooserOpened", self._chooser_opens)
        wire.listen("Page.frameStartedLoading", self._loading_begins)
        wire.listen("Page.frameStoppedLoading", self._loading_ends)
        wire.listen("Target.attachedToTarget", self._target_comes)
        wire.listen("Target.detachedFromTarget", self._target_goes)
        self._prepare("")
        self._main = Frame("", self.call("Page.getFrameTree")["frameTree"]["frame"]["id"])

    # The line

    def call(self, method: str, seconds: float = ANSWER_SECONDS, session: str = "", **params: Any) -> dict[str, Any]:
        """Raises WireProblem, with the kind "dialog" when the page asks something and waits for the answer."""
        with self._lock:
            self._now = sent = self._wire.send(method, params, session)
            if self.dialog and method != "Page.handleJavaScriptDialog":
                sent.answer(WireProblem("dialog"))
            try:
                return sent.wait(seconds)
            finally:
                self._now = None

    def interrupt(self) -> None:
        """Whoever waits for an answer gets none any more. Can be called from any thread."""
        if now := self._now:
            now.answer(WireProblem("stopped"))

    def _dialog_opens(self, said: dict[str, Any], session: str) -> None:
        self.dialog = Dialog(said["type"], said.get("message", ""), said.get("defaultPrompt", ""), session)
        if now := self._now:
            now.answer(WireProblem("dialog"))

    def _dialog_closes(self, said: dict[str, Any], session: str) -> None:
        self.dialog = None

    def _chooser_opens(self, said: dict[str, Any], session: str) -> None:
        self._chooser = said | {"session": session}

    def _loading_begins(self, said: dict[str, Any], session: str) -> None:
        self._loading.add(said["frameId"])

    def _loading_ends(self, said: dict[str, Any], session: str) -> None:
        self._loading.discard(said["frameId"])

    def _target_comes(self, said: dict[str, Any], session: str) -> None:
        if said["targetInfo"]["type"] == "iframe":
            self._sessions[said["targetInfo"]["targetId"]] = said["sessionId"]

    def _target_goes(self, said: dict[str, Any], session: str) -> None:
        gone = said.get("sessionId")
        self._sessions = {target: other for target, other in self._sessions.items() if other != gone}

    def _prepare(self, session: str) -> None:
        """What a page needs before Jarvis works in it. Later ones in the same place get it by themselves."""
        self.call("Page.enable", session=session)
        self.call(
            "Page.addScriptToEvaluateOnNewDocument",
            session=session,
            source=self._script,
            worldName=WORLD,
            runImmediately=True,
        )
        self.call(
            "Target.setAutoAttach", session=session, autoAttach=True, waitForDebuggerOnStart=False, flatten=True
        )
        if not session:
            # Otherwise a page only takes a cursor while its window is the one in front.
            self.call("Emulation.setFocusEmulationEnabled", enabled=True)
        self._prepared.add(session)

    def _run(self, frame: Frame, script: str, seconds: float = ANSWER_SECONDS, by_value: bool = True) -> Any:
        """The value of an expression in Jarvis's world of that page."""
        if frame.session not in self._prepared:
            self._prepare(frame.session)
        for is_last in (False, False, True):
            try:
                if not frame.world:
                    made = self.call(
                        "Page.createIsolatedWorld", session=frame.session, frameId=frame.id, worldName=WORLD
                    )
                    frame.world = made["executionContextId"]
                    self._evaluate(frame, self._script, seconds, by_value=True)
                return self._evaluate(frame, script, seconds, by_value)
            except WireProblem as problem:
                # The page has just been replaced by another one.
                if problem.kind != "refused" or is_last:
                    raise
                frame.world = 0
                time.sleep(LOOK_EVERY)
        raise AssertionError("unreachable")

    def _evaluate(self, frame: Frame, script: str, seconds: float, by_value: bool) -> Any:
        answer = self.call(
            "Runtime.evaluate",
            seconds,
            frame.session,
            expression=script,
            contextId=frame.world,
            returnByValue=by_value,
            awaitPromise=True,
            userGesture=True,
        )
        if "exceptionDetails" in answer:
            details = answer["exceptionDetails"]
            raise WireProblem("refused", details.get("exception", {}).get("description") or details.get("text", ""))
        return answer["result"].get("value") if by_value else answer["result"].get("objectId")

    def run(self, script: str, seconds: float = ANSWER_SECONDS) -> Any:
        """For the parts of Jarvis that know a site: the value of an expression on the outer page."""
        return self._run(self._main, script, seconds)

    def known(self, local: int) -> int:
        """For them too: the number of a control of the outer page that page.js has given this number."""
        self._main.document = self.run("jarvis.document")
        return self._number(self._main, local)

    # Opening

    def go(self, address: str, token: CancelToken) -> None:
        """Opens an address and waits until there is something to read."""
        self._answer_whether_to_leave()
        self._main.inner.clear()
        try:
            answer = self.call("Page.navigate", OPEN_SECONDS, url=address)
        except WireProblem as problem:
            if problem.kind == "dialog":
                # The page that is left behind asks whether that is all right.
                self._answer_whether_to_leave()
            elif problem.kind == "late":
                raise PageProblem(NOT_REACHED.format(why="the site doesn't answer")) from problem
            else:
                raise
            answer = {}
        failed = answer.get("errorText", "").removeprefix("net::")
        if failed and failed != "ERR_ABORTED":
            raise PageProblem(NOT_REACHED.format(why=REASONS.get(failed, failed.lower().replace("_", " "))))
        self.wait_until_quiet(token)

    def begin_to_go(self, address: str) -> None:
        """Opens an address and doesn't wait for it."""
        self._answer_whether_to_leave()
        self._main.inner.clear()
        self._wire.send("Page.navigate", {"url": address})

    def back(self, token: CancelToken) -> bool:
        history = self.call("Page.getNavigationHistory")
        place = history["currentIndex"] - 1
        if place < 0 or history["entries"][place]["url"] == BLANK:
            return False
        self.call("Page.navigateToHistoryEntry", entryId=history["entries"][place]["id"])
        self.wait_until_quiet(token)
        return True

    def wait_until_quiet(self, token: CancelToken, seconds: float = LONGEST_LOADING) -> None:
        """Returns when the page has loaded and nothing is being added to it, or when the time is over."""
        began = time.monotonic()
        token.wait(LOOK_EVERY)
        while time.monotonic() - began < seconds:
            token.check()
            try:
                now = self.run("jarvis.quiet()", seconds=5)
            except WireProblem as problem:
                if problem.kind in ("gone", "dialog"):
                    return
                now = {"ready": "loading", "still": 0, "hasBody": False}
            is_loading = self._main.id in self._loading
            has_loaded = now["ready"] == "complete" and not is_loading
            is_readable = now["ready"] != "loading" and time.monotonic() - began > READABLE_SECONDS
            if now["hasBody"] and (has_loaded or is_readable) and now["still"] > STILL_SECONDS * 1000:
                return
            token.wait(LOOK_EVERY)
        token.check()

    @property
    def address(self) -> str:
        return self._as_address(self.run("location.href"))

    def _as_address(self, said: str) -> str:
        """The browser's own page about a site that doesn't answer stands for that site."""
        if not said.startswith("chrome-error:"):
            return said
        history = self.call("Page.getNavigationHistory")
        return history["entries"][history["currentIndex"]]["url"]

    def _answer_whether_to_leave(self) -> None:
        if self.dialog and self.dialog.kind == "beforeunload":
            self.answer_dialog(True)

    def answer_dialog(self, is_yes: bool, text: str = "") -> None:
        dialog = self.dialog
        if dialog:
            self.call("Page.handleJavaScriptDialog", session=dialog.session, accept=is_yes, promptText=text)
            self.dialog = None

    # Reading

    def read(self) -> Reading:
        """Raises WireProblem, with the kind "dialog" when the page asks something and waits for the answer."""
        said = self._run(self._main, "jarvis.read()", READ_SECONDS)
        self._main.document, self._main.address = said["document"], self._as_address(said["address"])
        controls = self._controls_of(self._main, said, 0, [MOST_FRAMES])
        return Reading(said["title"], self._main.address, tuple(self._keep_numbers(controls)), tuple(said["scroll"]))

    def text(self) -> str:
        """What stands on the page, for reading rather than for using it."""
        return self._run(self._main, "jarvis.text()", READ_SECONDS)

    def picture(self) -> bytes:
        """The part that is in view, as a JPEG."""
        return base64.b64decode(self.call("Page.captureScreenshot", PICTURE_SECONDS, format="jpeg", quality=75)["data"])

    def _controls_of(self, frame: Frame, said: dict[str, Any], depth: int, room: list[int]) -> list[Control]:
        """room: how many more pages inside the page are read."""
        found: list[Control] = []
        for local, level, kind, name, value, states, dialog, heading, flags, ways in said["controls"]:
            control = Control(
                number=self._number(frame, local),
                depth=depth + level,
                kind=kind,
                name=name,
                value=value,
                states=tuple(states),
                dialog=self._number(frame, dialog) if dialog else 0,
                heading=self._number(frame, heading) if heading else 0,
                address=frame.address,
                frame=frame.title if frame.outer else "",
                can=tuple(WAYS[way] for way in ways if way in WAYS),
                is_visible=bool(flags & VISIBLE),
                is_search=bool(flags & SEARCH),
                is_password=bool(flags & PASSWORD),
                is_one_line=bool(flags & ONE_LINE),
            )
            if ways != IS_FRAME:
                found.append(control)
            elif control.is_visible and frame.level < DEEPEST_FRAME and room[0]:
                room[0] -= 1
                found += self._inner_page(frame, local, control, room)
        return found

    def _inner_page(self, outer: Frame, holder: int, control: Control, room: list[int]) -> list[Control]:
        """The part that a page inside the page has, and everything in it."""
        try:
            frame = outer.inner.get((outer.document, holder)) or self._find_frame(outer, holder)
            said = self._run(frame, "jarvis.read()", READ_SECONDS)
        except WireProblem as problem:
            if problem.kind in ("gone", "dialog"):
                raise
            return []
        frame.document, frame.address, frame.title = said["document"], said["address"], said["title"]
        if frame.address.startswith(WRITTEN_BY_THE_PAGE):
            frame.address = outer.address
        inside = self._controls_of(frame, said, control.depth + 1, room)
        name = control.name or said["title"]
        return [replace(control, name=name, address=frame.address, frame=frame.title), *inside] if inside else []

    def _find_frame(self, outer: Frame, holder: int) -> Frame:
        node = self._run(outer, f"jarvis.nodeOf({holder})", by_value=False)
        if not node:
            raise WireProblem("refused", "the frame has gone")
        about = self.call("DOM.describeNode", session=outer.session, objectId=node)["node"]
        frame_id = about["frameId"]
        frame = Frame(self._sessions.get(frame_id, outer.session), frame_id, outer, holder)
        outer.inner[outer.document, holder] = frame
        return frame

    def new_numbers(self, count: int) -> int:
        """The first of so many numbers that nothing else on any page has or gets."""
        first = self._last_number + 1
        self._last_number += count
        return first

    def _number(self, frame: Frame, local: int) -> int:
        key = (frame.document, local)
        number = self._numbers.get(key)
        if number is None:
            number = self._numbers[key] = self.new_numbers(1)
        self._places[number] = (frame, local)
        return number

    def _keep_numbers(self, controls: list[Control]) -> Iterable[Control]:
        """Many pages throw things away and make them anew, just as they were. Such a thing gets its number back."""
        now = {one.number: (one.address.partition("?")[0], one.kind, one.name) for one in controls}
        gone: dict[tuple[str, str, str], list[int]] = defaultdict(list)
        new: dict[tuple[str, str, str], list[int]] = defaultdict(list)
        for number, about in self._known_as.items():
            if number not in now:
                gone[about].append(number)
        for number, about in now.items():
            if number not in self._known_as:
                new[about].append(number)
        same = {
            number: gone[about][place]
            for about, those in new.items()
            if len(gone[about]) == len(those)
            for place, number in enumerate(those)
        }
        for number, old in same.items():
            frame, local = self._places.pop(number)
            self._places[old] = (frame, local)
            self._numbers[frame.document, local] = old
        self._known_as = {same.get(number, number): about for number, about in now.items()}
        if not same:
            return controls
        return [
            replace(one, **{name: same.get(getattr(one, name), getattr(one, name)) for name in LINKED})
            for one in controls
        ]

    # Using

    def press(self, number: int) -> None:
        """A real click. Raises NotThere or Covered."""
        frame, local = self._place(number)
        point = self._run(frame, f"jarvis.point({local})")
        if point is None:
            raise NotThere
        if point["covered"]:
            raise Covered(point["covered"])
        across, down = self._offset(frame)
        self._chooser = None
        self.call("Page.setInterceptFileChooserDialog", enabled=True, session=frame.session)
        try:
            self._click(point["x"] + across, point["y"] + down)
        finally:
            if not self.dialog:
                self.call("Page.setInterceptFileChooserDialog", enabled=False, session=frame.session)

    def press_by_script(self, number: int) -> None:
        """For small things that the page has drawn something else over, such as the box of a tick."""
        frame, local = self._place(number)
        if not self._run(frame, f"jarvis.press({local})"):
            raise NotThere

    @property
    def asks_for_file(self) -> bool:
        """The last click would have opened Windows' window for choosing a file. It has been held back."""
        return self._chooser is not None

    def attach(self, number: int, files: list[Path]) -> None:
        """Puts files into a field for files, or into what a button asks for. Raises NotThere or Covered."""
        frame, local = self._place(number)
        if self._run(frame, f"jarvis.type({local})") == "file":
            node = self._run(frame, f"jarvis.fieldOf({local})", by_value=False)
            self._give_files(frame.session, files, objectId=node)
            return
        self.press(number)
        chooser = self._wait_for_chooser()
        if not chooser:
            raise NotThere
        self._give_files(chooser["session"], files, backendNodeId=chooser["backendNodeId"])

    def has_link(self, address: str) -> bool:
        return self.run(f"jarvis.hasLink({json.dumps(address)})")

    def save(self, number: int, downloads: Downloads, token: CancelToken) -> bool:
        """Saves what a link, picture or video points to, as the browser would. False: it points to nothing."""
        frame, local = self._place(number)
        address = self._run(frame, f"jarvis.addressOf({local})")
        if address is None:
            raise NotThere
        if address.startswith(("blob:", "data:")):
            return self._run(frame, f"jarvis.giveFile({json.dumps(address)}, '')")
        return address.startswith("http") and self._fetch(frame, address, downloads, token)

    def _fetch(self, frame: Frame, address: str, downloads: Downloads, token: CancelToken) -> bool:
        """With the browser's own cookies, and also from another site, which a page couldn't read."""
        self.call("Network.enable", session=frame.session, maxTotalBufferSize=0, maxResourceBufferSize=0)
        try:
            found = self.call(
                "Network.loadNetworkResource",
                OPEN_SECONDS,
                frame.session,
                frameId=frame.id,
                url=address,
                options={"disableCache": False, "includeCredentials": True},
            )["resource"]
        finally:
            self.call("Network.disable", session=frame.session)
        if not found["success"] or "stream" not in found or found.get("httpStatusCode", 200) >= 400:
            return False
        headers = {name.lower(): value for name, value in found.get("headers", {}).items()}
        size = headers.get("content-length", "")
        coming = downloads.begin(name_of_file(address, headers), int(size) if size.isdecimal() else 0)
        if coming is None:
            return False
        self._write_stream(frame, found["stream"], coming, downloads, token)
        mark_as_from_the_web(coming.path, address)
        return True

    def _write_stream(
        self, frame: Frame, stream: str, coming: Coming, downloads: Downloads, token: CancelToken
    ) -> None:
        state, received = "failed", 0
        try:
            with coming.path.open("xb") as file:
                is_over = False
                while not is_over:
                    token.check()
                    piece = self.call("IO.read", OPEN_SECONDS, frame.session, handle=stream, size=PIECE)
                    data = base64.b64decode(piece["data"]) if piece.get("base64Encoded") else piece["data"].encode()
                    received += file.write(data)
                    downloads.update(coming, "coming", received)
                    is_over = piece["eof"]
            state = "done"
        finally:
            if state != "done":
                coming.path.unlink(missing_ok=True)
            downloads.update(coming, state, received)
            self.call("IO.close", session=frame.session, handle=stream)

    def _wait_for_chooser(self) -> dict[str, Any] | None:
        until = time.monotonic() + 2
        while self._chooser is None and time.monotonic() < until:
            time.sleep(LOOK_EVERY)
        return self._chooser

    def _give_files(self, session: str, files: list[Path], **node: Any) -> None:
        self.call("DOM.setFileInputFiles", session=session, files=[str(file) for file in files], **node)
        self._chooser = None

    def fill(self, number: int, text: str, add: bool = False, by_keys: bool = False) -> None:
        """Puts text into a field. Raises NotThere, or Covered when the cursor can't be brought there."""
        frame, local = self._place(number)
        kind = self._run(frame, f"jarvis.type({local})")
        if kind is None:
            raise NotThere
        if kind in SET_AT_ONCE:
            self._run(frame, f"jarvis.put({local}, {json.dumps(text)})")
            return
        self.focus(number, everything=not add)
        self.write(text, frame.session, is_editor=kind in (EDITOR, "textarea"), by_keys=by_keys, clears=not add)

    def write(
        self, text: str, session: str = "", is_editor: bool = True, by_keys: bool = False, clears: bool = False
    ) -> None:
        """Types where the cursor is. A line break never sends anything."""
        if clears and not text:
            self.key("Delete", session)
        lines = text.split("\n") if is_editor else [text]
        for place, line in enumerate(lines):
            if place:
                self.key("Enter", session, SHIFT)
            if by_keys:
                for char in line:
                    self.call("Input.dispatchKeyEvent", session=session, type="char", text=char)
            elif line:
                self.call("Input.insertText", session=session, text=line)

    def focus(self, number: int, everything: bool = False) -> None:
        """Brings the cursor into a field, behind its text or with all of it selected."""
        frame, local = self._place(number)
        script = f"jarvis.focus({local}, {json.dumps(everything)})"
        if not self._run(frame, script):
            self.press(number)
            if not self._run(frame, script):
                raise Covered("the cursor doesn't get into it")

    def choose(self, number: int, option: str) -> list[str]:
        """Chooses an entry of a box. Returns the entries there are when there is none with this name."""
        frame, local = self._place(number)
        if self._run(frame, f"jarvis.type({local})") == "range":
            self._run(frame, f"jarvis.put({local}, {json.dumps(option)})")
            return []
        answer = self._run(frame, f"jarvis.choose({local}, {json.dumps(option)})")
        if answer is None:
            raise NotThere
        return answer.get("options", [])

    def key(self, key: str, session: str = "", modifiers: int = 0) -> None:
        name, code, number, text = KEYS[key]
        about = {
            "key": name,
            "code": code,
            "windowsVirtualKeyCode": number,
            "nativeVirtualKeyCode": number,
            "modifiers": modifiers,
        }
        down = {"type": "keyDown", "text": text} if text else {"type": "rawKeyDown"}
        self._input("Input.dispatchKeyEvent", session, **down, **about)
        self._input("Input.dispatchKeyEvent", session, type="keyUp", **about)

    def session_of(self, number: int) -> str:
        return self._place(number)[0].session if number else ""

    def scroll(self, number: int, to: str) -> None:
        frame, local = self._place(number) if number else (self._main, 0)
        if not self._run(frame, f"jarvis.scroll({local}, {json.dumps(to)})"):
            raise NotThere

    def hover(self, number: int, opens_menu: bool = False) -> None:
        """Brings the mouse over something, for what shows only then. opens_menu: with a click of the right button."""
        frame, local = self._place(number)
        point = self._run(frame, f"jarvis.point({local})")
        if point is None:
            raise NotThere
        across, down = self._offset(frame)
        if opens_menu:
            self._click(point["x"] + across, point["y"] + down, "right")
        else:
            self._move(point["x"] + across, point["y"] + down)

    def _click(self, across: float, down: float, button: str = "left") -> None:
        self._move(across, down)
        for kind, buttons in (("mousePressed", 2 if button == "right" else 1), ("mouseReleased", 0)):
            self._input(
                "Input.dispatchMouseEvent",
                "",
                type=kind,
                button=button,
                buttons=buttons,
                clickCount=1,
                x=across,
                y=down,
                pointerType="mouse",
            )

    def _move(self, across: float, down: float) -> None:
        self._input(
            "Input.dispatchMouseEvent", "", type="mouseMoved", button="none", x=across, y=down, pointerType="mouse"
        )

    def _input(self, method: str, session: str, **params: Any) -> None:
        """What a page does with a key or a click may take long, or end in a question. Then there is no answer yet."""
        try:
            self.call(method, CLICK_SECONDS, session, **params)
        except WireProblem as problem:
            if problem.kind not in ("dialog", "late", "refused"):
                raise

    def _place(self, number: int) -> tuple[Frame, int]:
        try:
            return self._places[number]
        except KeyError:
            raise NotThere from None

    def _offset(self, frame: Frame) -> tuple[float, float]:
        """Where a page inside the page begins, in the outermost one."""
        across = down = 0.0
        while frame.outer:
            box = self._run(frame.outer, f"jarvis.boxOf({frame.holder})")
            if box is None:
                raise NotThere
            across, down = across + box[0], down + box[1]
            frame = frame.outer
        return across, down
