"""The tools Claude can call: what they may use, how a call is run, and how its result is put."""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from jarvis import log
from jarvis.cancel import Cancelled, run_blocking
from jarvis.errors import PARTLY_DONE, Blocked, Declined, ToolFailed
from jarvis.pc.base import PcProblem
from jarvis.safety.approvals import MINUTES, no_answer, visible
from jarvis.safety.files import PathRefused
from jarvis.safety.levels import Level
from jarvis.safety.orders import is_ordered
from jarvis.safety.urls import host_of, judge_url
from jarvis.store import SaveError
from jarvis.tools import apps, around, code, files, moving, notes, reading, senses, skills, startup, system, use_app, writing
from jarvis.tools.paths import count, shown
from jarvis.viewer import OwnersBrowser

if TYPE_CHECKING:
    from types import ModuleType

    from jarvis.cancel import CancelToken
    from jarvis.desk.desk import Desk
    from jarvis.events import Event
    from jarvis.hands.worker import Worker
    from jarvis.memory import Memory
    from jarvis.paths import Paths
    from jarvis.pc.base import Pc
    from jarvis.power import PowerCountdown
    from jarvis.reminders import Reminders
    from jarvis.safety.approvals import Answer, Approvals, Card
    from jarvis.safety.levels import Ruling
    from jarvis.skills.builder import Builder
    from jarvis.skills.library import Library
    from jarvis.skills.runner import Runner
    from jarvis.viewer import Viewer

Status = Literal["done", "failed", "declined", "timeout", "blocked", "stopped", "not_run"]

LONGEST_RESULT = 20_000
# It gives a file in parts of that length, and their head comes on top. Cutting it would lose the end of every part.
LIMITS_ITSELF = "read_file"
LONGEST_DETAIL = 200
# Tools that change nothing, so a fault in one leaves nothing half done.
ONLY_LOOK = {
    "system_info", "weather", "news", "now_playing", "list_folder", "find_files", "read_file", "look_at_screen",
    "read_clipboard", "list_reminders", "list_skills",
}
# After a stop, a tool that was waiting at its card says within a moment what it had done before.
LAST_WORDS_SECONDS = 0.3

MODULES: tuple[ModuleType, ...] = (
    apps, use_app, system, around, startup, files, writing, moving, senses, code, notes, skills,
)

FAULT = "This tool failed because of a fault in Jarvis. The details are in its log."
STOPPED = "The owner pressed stop while this was running. It may or may not have finished."
TURNED_DOWN: dict[str, tuple[Status, str]] = {
    "no": (
        "declined",
        "The owner said no. Nothing was done. Leave it undone and don't try the same thing another way.",
    ),
    "timeout": ("timeout", no_answer(MINUTES)),
    "stopped": ("stopped", "The owner pressed stop before answering. Nothing was done."),
}


@dataclass(frozen=True)
class Outcome:
    """How a call ended.

    nothing_done: it was stopped at its card, before it had done anything. has_acted: it has changed something, or may
    have, however it ended.
    """

    status: Status
    content: list[dict[str, Any]]
    summary: str
    nothing_done: bool = False
    has_acted: bool = False


def _nothing_said() -> list[str]:
    return []


def _nobody_knows() -> bool:
    return False


@dataclass
class Services:
    """What tools may use."""

    paths: Paths
    pc: Pc
    approvals: Approvals
    memory: Memory
    reminders: Reminders
    power: PowerCountdown
    library: Library
    runner: Runner
    builder: Builder
    emit: Callable[[Event], None]
    token: CancelToken
    # What stands around the conversation. Without a window there is none.
    desk: Desk | None = None
    apps: apps.AppList = field(default_factory=apps.AppList)
    own_files: writing.OwnFiles = field(default_factory=writing.OwnFiles)
    documents: reading.Documents = field(default_factory=reading.Documents)
    worker: Worker | None = None
    # Shows a page to the owner.
    viewer: Viewer | None = None
    # The owner's request in their own words. If it answers a question, the request before it stands in front of it.
    # Nothing that a page, a file or a message says.
    said: Callable[[], list[str]] = _nothing_said
    # Whether nothing by others is in the conversation yet, so that only the owner can have given Claude an idea.
    is_alone: Callable[[], bool] = _nobody_knows
    # Set before something begins that may break off half-way. Each call has its own.
    has_acted: threading.Event = field(default_factory=threading.Event)

    def __post_init__(self) -> None:
        if self.viewer is None:
            self.viewer = OwnersBrowser(self.pc)

    def is_ordered(self, ruling: Ruling) -> bool:
        """Whether the owner has asked for just that in their own words."""
        return bool(ruling.order) and is_ordered(ruling.order, self.said(), self.is_alone())

    def require(self, ruling: Ruling, card: Callable[[Level], Card]) -> Answer:
        """Goes on only when the rules or the owner allow it. Every tool calls this before its first effect."""
        answer: Answer = "yes"
        if ruling.level == Level.BLOCK:
            raise Blocked(ruling.reason)
        if ruling.level == Level.ASK and self.is_ordered(ruling):
            log.event("ordered", what=ruling.order)
        elif ruling.level == Level.ASK:
            question = card(ruling.level)
            answer = self.approvals.ask(question, self.token)
            if answer in ("no", "timeout", "stopped"):
                raise Declined(answer, no_answer(question.minutes) if answer == "timeout" else "")
        self.token.check()
        return answer


class ToolBox:
    def __init__(self, services: Services) -> None:
        self._services = services
        self._homes: dict[str, ModuleType] = {}
        self._schemas: list[dict[str, Any]] = []
        for module in MODULES:
            for tool in module.tools(services):
                self._homes[tool.name] = module
                self._schemas.append(tool.to_dict())

    def schemas(self) -> list[dict[str, Any]]:
        return list(self._schemas)

    def label(self, name: str, args: Any) -> tuple[str, str]:
        """What the activity list shows: a label, and what it is about."""
        label, about = LABELS.get(name, ("Unknown tool", lambda s, args: ""))
        try:
            detail = visible(" ".join(about(self._services, args).split()))
        except Exception:
            # The arguments aren't what the tool expects. It will say so itself.
            detail = ""
        return label, detail if len(detail) <= LONGEST_DETAIL else f"{detail[:LONGEST_DETAIL]}…"

    def run(self, tool_use: dict[str, Any], token: CancelToken) -> Outcome:
        name, args = tool_use["name"], tool_use["input"]
        _, detail = self.label(name, args)
        started = time.monotonic()
        has_acted = threading.Event()
        status, result = self._call(name, args, token, has_acted)
        known_name = name if name in self._homes else "unknown"
        log.event("tool", tool=known_name, status=status, seconds=time.monotonic() - started)
        return Outcome(
            status=status,
            content=_as_content(result, is_cut=name != LIMITS_ITSELF),
            summary=f"{name} ({detail})" if detail else name,
            nothing_done=(status, result) == TURNED_DOWN["stopped"],
            has_acted=has_acted.is_set(),
        )

    def _call(self, name: str, args: Any, token: CancelToken, has_acted: threading.Event) -> tuple[Status, Any]:
        if name not in self._homes:
            return "failed", f"There is no tool called {name}."
        if not isinstance(args, dict):
            return "failed", f"Invalid arguments for function {name}: they have to be an object."
        # Each call has its own services. A call that was stopped but still runs keeps its own token that way, and
        # can't go on under the one of a later request.
        own = replace(self._services, token=token, has_acted=has_acted)
        tool = next(tool for tool in self._homes[name].tools(own) if tool.name == name)
        last_words: queue.SimpleQueue[tuple[Status, str]] = queue.SimpleQueue()

        def call() -> tuple[Status, Any]:
            # What is raised from here is a fault, and gets into the log even if nobody waits for this call any more.
            try:
                return "done", tool.call(args)
            except Declined as declined:
                turned_down = _turned_down(declined)
                last_words.put(turned_down)
                return turned_down
            except Blocked as blocked:
                return "blocked", f"Blocked by a fixed rule of this app: {blocked} Don't look for a way round it."
            except (ToolFailed, PathRefused, PcProblem, SaveError) as failed:
                return "failed", str(failed)
            except Exception as error:
                if _is_about_arguments(error):
                    return "failed", str(error)
                raise

        # This runs before the callbacks that let go of the call and close its card.
        was_asking: list[bool] = []
        unregister = token.on_cancel(lambda: was_asking.append(own.approvals.open_card is not None))
        try:
            return run_blocking(call, token, f"tool-{name}")
        except Cancelled:
            if any(was_asking):
                try:
                    return last_words.get(timeout=LAST_WORDS_SECONDS)
                except queue.Empty:
                    pass
            return "stopped", STOPPED
        except Exception:
            log.error(f"tool-{name}")
            if _only_looks(name, args):
                return "failed", FAULT
            has_acted.set()
            return "failed", f"{FAULT} {PARTLY_DONE}"
        finally:
            unregister()


def _only_looks(name: str, args: dict[str, Any]) -> bool:
    """Whether this call changes nothing. Opening a headline does something, and so does choosing the city of the window."""
    if args.get("headline") or args.get("stays"):
        return False
    return name in ONLY_LOOK or args.get("action") == "get"


def _turned_down(declined: Declined) -> tuple[Status, str]:
    status, text = TURNED_DOWN[declined.answer]
    return status, declined.text or text


def _is_about_arguments(error: Exception) -> bool:
    """The SDK checks the arguments before the tool starts, and says what is wrong with them in a ValueError."""
    from pydantic import ValidationError

    return isinstance(error, ValueError) and isinstance(error.__cause__, ValidationError)


def _as_content(result: str | list[dict[str, Any]], is_cut: bool) -> list[dict[str, Any]]:
    if not isinstance(result, str):
        return result
    # Half a surrogate pair, which a file name may hold, can't be sent.
    text = result.encode("utf-8", "replace").decode()
    if is_cut:
        text = _shortened(text)
    return [{"type": "text", "text": text if text.strip() else "(no output)"}]


def _shortened(text: str) -> str:
    """Cuts a long result, but leaves the mark in place that ends a text by others."""
    if len(text) <= LONGEST_RESULT:
        return text
    end = "\n</untrusted>" if text.endswith("\n</untrusted>") else ""
    return f"{text[: LONGEST_RESULT - len(end)]}{end}\n[cut: {len(text) - LONGEST_RESULT} more characters]"


def _text_of(name: str) -> Callable[[Services, Any], str]:
    """A detail that is simply one of the arguments."""

    def read(_: Services, args: Any) -> str:
        return args[name] if isinstance(args[name], str) else ""

    return read


def _path_of(name: str) -> Callable[[Services, Any], str]:
    """A detail that is a path among the arguments."""

    def read(s: Services, args: Any) -> str:
        return shown(Path(args[name]), s.paths) if args[name] else ""

    return read


def _power(_: Services, args: Any) -> str:
    return args["action"].replace("_", " ").capitalize()


def _nothing(_: Services, args: Any) -> str:
    return ""


def _level(_: Services, args: Any) -> str:
    """The new volume or brightness when it is set, otherwise what is done with it."""
    return f"{args['percent']} percent" if args["action"] == "set" else args["action"]


LABELS: dict[str, tuple[str, Callable[[Services, Any], str]]] = {
    "open_app": ("Opening an app", _text_of("name")),
    "close_app": ("Closing an app", _text_of("name")),
    "open_website": ("Opening a web page", lambda s, args: host_of(judge_url(args["url"])[1])),
    "open_file": ("Opening a file", _path_of("path")),
    "use_app": ("Using an app", _text_of("app")),
    "system_info": ("Checking the PC", _nothing),
    "volume": ("Sound volume", _level),
    "brightness": ("Screen brightness", _level),
    "media_key": ("Media control", _text_of("action")),
    "lock_screen": ("Locking the PC", _nothing),
    "power": ("Power", _power),
    "weather": ("Checking the weather", _text_of("place")),
    "news": ("Getting the news", lambda s, args: _news(args)),
    "now_playing": ("Checking what is playing", _nothing),
    "full_screen": ("Full screen", lambda s, args: {True: "on", False: "off"}[args["on"]]),
    "colours": ("Colours", lambda s, args: _colours(args)),
    "notepad": ("Notepad", lambda s, args: _on_notepad(args)),
    "start_with_windows": ("Starting with Windows", lambda s, args: {True: "on", False: "off"}[args["on"]]),
    "list_folder": ("Looking in a folder", _path_of("path")),
    "find_files": ("Looking for files", _text_of("name")),
    "read_file": ("Reading a file", _path_of("path")),
    "write_file": ("Writing a file", _path_of("path")),
    "move_files": ("Moving files", lambda s, args: _moves(args["moves"], s.paths)),
    "rename_files": ("Renaming", lambda s, args: _renames(args["renames"])),
    "delete_files": ("Recycle Bin", lambda s, args: _items(args["paths"])),
    "look_at_screen": ("Looking at the screen", _nothing),
    "read_clipboard": ("Reading the clipboard", _nothing),
    "run_powershell": ("Running PowerShell", _text_of("purpose")),
    "run_python": ("Running Python", _text_of("purpose")),
    "set_reminder": ("Setting a reminder", _text_of("text")),
    "list_reminders": ("Checking reminders", _nothing),
    "cancel_reminder": ("Cancelling a reminder", lambda s, args: _known(s.reminders.active(), args["reminder_id"])),
    "remember": ("Remembering", _text_of("fact")),
    "forget": ("Forgetting", lambda s, args: _known(s.memory.facts(), args["fact_id"])),
    "list_skills": ("Checking skills", _nothing),
    "run_skill": ("Running a skill", _text_of("name")),
    "build_skill": ("Building a skill", _nothing),
    "web_search": ("Searching the web", _text_of("query")),
    "web_fetch": ("Reading a web page", _text_of("url")),
}


def _on_notepad(args: Any) -> str:
    return {"get": "", "add": args.get("text"), "change": "changing it", "clear": "emptying it"}[args["action"]]


def _colours(args: Any) -> str:
    then = {"as_before": "", "stay": "stay", "change": "change by themselves"}[args.get("then", "as_before")]
    colour = args.get("colour", "same")
    return ", ".join(filter(None, ("" if colour == "same" else colour, then)))


def _news(args: Any) -> str:
    if number := args.get("headline"):
        return f"headline {number:d}"
    return "" if args["topic"] == "same" else args["topic"]


def _items(*lists: Any) -> str:
    """How many there are in all. A TypeError when one of the arguments isn't a list."""
    return count(len([item for each in lists for item in list.copy(each)]), "item")


def _moves(moves: Any, paths: Paths) -> str:
    folders = list(dict.fromkeys(shown(Path(move["folder"]), paths) for move in moves))
    where = folders[0] if len(folders) == 1 else count(len(folders), "folder")
    return f"{_items(*(move['paths'] for move in moves))} to {where}"


def _renames(renames: Any) -> str:
    return renames[0]["new_name"] if len(renames) == 1 else _items(renames)


def _known(things: list[Any], thing_id: str) -> str:
    """The text of the reminder or fact with this id."""
    return next((thing.text for thing in things if thing.id == thing_id), "")
