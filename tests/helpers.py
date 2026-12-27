"""What several test files need: the exact blocks of the spec, a made-up home folder, links, and waiting for things."""
from __future__ import annotations

import ast
import ctypes
import itertools
import json
import os
import re
import subprocess
import sys
import threading
import time
import winreg
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import psutil
import pytest

from jarvis.paths import Paths
from limits import PATIENCE

PROGRAM = Path(__file__).resolve().parents[1]
SPEC = (PROGRAM / "docs" / "SPEC.md").read_text(encoding="utf-8")
HINDI = (PROGRAM / "docs" / "FEATURE-2-HINDI.md").read_text(encoding="utf-8")       # its sections 3, 5 and 6 count for the first version
APPS = (PROGRAM / "docs" / "FEATURE-3-APPS.md").read_text(encoding="utf-8")
WEB = (PROGRAM / "docs" / "FEATURE-WEB.md").read_text(encoding="utf-8")
SITES = (PROGRAM / "docs" / "FEATURE-SITES.md").read_text(encoding="utf-8")
DRAWING = (PROGRAM / "docs" / "FEATURE-11-DRAWING.md").read_text(encoding="utf-8")
FOLDERS = ("desktop", "documents", "downloads", "pictures", "music", "videos")


def system_text() -> str:
    """The system prompt before its gaps are filled: the block of 4.1 with the rules about language in front of "# Getting things done"."""
    before, heading, after = exact("SYSTEM_PROMPT").partition("# Getting things done")
    assert after
    return f"{before}{exact('LANGUAGE_RULES', HINDI)}\n\n{heading}{after}"


def compaction_text() -> str:
    """The block of 4.2. It has the line about the language (FEATURE-2, section 6)."""
    return exact("COMPACTION_INSTRUCTIONS")


def exact(name: str, document: str = SPEC) -> str:
    """The text of the block under `<!-- exact: NAME -->`."""
    found = re.search(rf"<!-- exact: {name} -->\n```\w+\n(.*?)\n```", document, re.S)
    assert found, f"the spec has no exact block {name}"
    return found[1]


def exact_json(name: str) -> Any:
    return json.loads(exact(name))


def squeeze(text: str) -> str:
    """Text the way 'compared after collapsing whitespace' means it."""
    return " ".join(text.split())


def spec_tools() -> dict[str, ast.FunctionDef]:
    """The functions of the TOOLS block, in its order, with use_app of FEATURE-3 and those of FEATURE-WEB behind open_file and delete_files, those for drawing behind make_document, and those for websites behind delete_conversations."""
    found = {}
    for node in ast.parse(exact("TOOLS")).body:
        if isinstance(node, ast.FunctionDef):
            found[node.name] = node
            if node.name == "open_file":
                [found["use_app"]] = ast.parse(exact("USE_APP", APPS)).body
            for place, block in (("open_file", "WEB_TOOLS"), ("delete_files", "MEDIA_TOOLS")):
                if node.name == place:
                    found |= {each.name: each for each in ast.parse(exact(block, WEB)).body if isinstance(each, ast.FunctionDef)}
            for place, block, document in (("make_document", "DRAW_TOOLS", DRAWING), ("delete_conversations", "SITE_TOOLS", SITES)):
                if node.name == place:
                    found |= {each.name: each for each in ast.parse(exact(block, document)).body}
    return found


def spec_types() -> dict[str, dict[str, str]]:
    """The kinds of entries that some tools take in a list: name to its fields and their types."""
    kinds = [n for n in [*ast.parse(exact("TOOLS")).body, *ast.parse(exact("MEDIA_TOOLS", WEB)).body] if isinstance(n, ast.ClassDef)]
    return {n.name: {f.target.id: ast.unparse(f.annotation) for f in n.body} for n in kinds}


def make_paths(base: Path, *, program: Path | None = None, root: Path | None = None, home: Path | None = None, **folders: Path) -> Paths:
    """The folders of a made-up PC below `base`: Jarvis in base\\jarviss, the owner's home in base\\Users\\Ann."""
    base = base.resolve()
    program = program or base / "jarviss"
    root = root or program
    home = home or base / "Users" / "Ann"
    data = root / "data"
    known = {name: folders.get(name, home / name.capitalize()) for name in FOLDERS}
    for folder in (program, root, home, *known.values()):
        folder.mkdir(parents=True, exist_ok=True)
    return Paths(program=program, models=program / "models", python=PROGRAM / ".venv" / "Scripts" / "python.exe", root=root,
                 env_file=root / ".env", skills=root / "skills", data=data, settings_file=data / "settings.json",
                 memory_file=data / "memory.json", reminders_file=data / "reminders.json", plans_file=data / "plans.json", backups=data / "backups",
                 logs=data / "logs", pack=data / "modules.pack", webview=data / "webview", work=data / "work", dry_run_log=data / "dry_run.jsonl",
                 home=home, startup=home / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup", **known)


def put(path: Path, content: str | bytes = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return path


def junction(link: Path, target: Path) -> None:
    """A junction needs no special rights, unlike a symbolic link."""
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


def short_path(path: Path) -> str | None:
    """The 8.3 form of an existing path, or None where the drive doesn't make such names."""
    room = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetShortPathNameW(str(path), room, 1024)
    return room.value if room.value and "~" in room.value else None


def wait_until(true: Callable[[], Any], seconds: float = 10.0, what: str = "it") -> Any:
    """For things that send no event, such as a process that ends. Looks every 10 ms and gives back what it saw."""
    until = time.monotonic() + seconds * PATIENCE
    while True:
        value = true()
        if value:
            return value
        assert time.monotonic() < until, f"not within {seconds} s: {what}"
        time.sleep(0.01)


def put_in_place(new: Path, file: Path) -> None:
    """As os.replace(), also while Jarvis is reading the old file at this moment."""
    for _ in range(100):
        try:
            os.replace(new, file)
            return
        except PermissionError:
            time.sleep(0.02)
    raise TimeoutError(f"{file} stays in use")


def contents(file: Path) -> str:
    """What is in a file that Jarvis may be replacing at this moment, when Windows doesn't let anybody open it."""
    until = time.monotonic() + 2
    while True:
        try:
            return file.read_text(encoding="utf-8")
        except PermissionError:
            assert time.monotonic() < until, f"{file} can't be opened"
            time.sleep(0.01)


def command_line(process: psutil.Process) -> str:
    """Nothing for a process that has ended, which can happen at any moment."""
    try:
        return " ".join(process.cmdline())
    except psutil.Error:
        return ""


def marked(mark: str) -> list[int]:
    """The numbers of all Python programs with the mark in their command line, however they are related to each other."""
    return [p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower().startswith("python") and mark in command_line(p)]


# Python that takes all the memory it can get. It keeps it for a moment, so that Watched can see how much that was.
FILLS_THE_MEMORY = """\
import time
kept = []
try:
    while True:
        kept.append(bytes(1048576))
except MemoryError:
    time.sleep(0.5)
    raise
"""


class Watched:
    """What this process and the programs that it starts need while something goes on, in bytes, as Windows counts it."""

    def __init__(self) -> None:
        self.own = 0                # of this process, above what it had before
        self.together = 0           # the most that all these programs had at the same time
        self.children: set[psutil.Process] = set()
        self._me, self._over = psutil.Process(), threading.Event()
        self._thread = threading.Thread(target=self._look, daemon=True)

    def __enter__(self) -> Watched:
        self._before = self._me.memory_info().private
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._over.set()
        self._thread.join()

    def __repr__(self) -> str:
        return f"{self.own >> 20} MB more here, {self.together >> 20} MB in the programs"

    def _look(self) -> None:
        last = 0
        for turn in itertools.count():
            if turn % 5 == 0:                               # looking for new ones takes much longer than the rest
                self.children |= set(self._me.children(recursive=True))
            now = 0
            for child in self.children:
                try:
                    now += child.memory_info().private
                except psutil.Error:                        # it has ended
                    continue
            # What a program asks for in vain counts for an instant, so only what is there twice in a row is really there.
            self.together, last = max(self.together, min(now, last)), now
            self.own = max(self.own, self._me.memory_info().private - self._before)
            if self._over.wait(0.01):
                return


class InThread:
    """Runs something in a thread, so that a test can look at what blocks."""

    def __init__(self, fn: Callable[[], Any]) -> None:
        self._value: Any = None
        self._error: BaseException | None = None
        self._fn = fn
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            self._value = self._fn()
        except BaseException as e:
            self._error = e

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def result(self, seconds: float = 10.0) -> Any:
        self._thread.join(seconds)
        assert not self._thread.is_alive(), f"still running after {seconds} s"
        if self._error:
            raise self._error
        return self._value


def constant(name: str, package: str = "jarvis") -> Any:
    """The value of a constant that the spec names without naming its module. package: where to look, for a name that isn't the only one of its kind."""
    import importlib
    import pkgutil

    import jarvis
    broken = []
    for module in pkgutil.walk_packages(jarvis.__path__, "jarvis."):
        if module.name.rsplit(".", 1)[-1] in ("__main__", "host") or not f"{module.name}.".startswith(f"{package}."):
            continue
        try:
            found = vars(importlib.import_module(module.name)).get(name)
        except ImportError as e:
            broken.append(f"{module.name}: {e}")
            continue
        if found is not None:
            return found
    raise AssertionError(f"no module of jarvis has {name}. Not importable: {broken}")


def replace_everywhere(patch: pytest.MonkeyPatch, original: Any, new: Any) -> None:
    """Puts something else in the place of a class or function, in every module of jarvis that has it."""
    import jarvis.app           # noqa: F401  With it come all others. One that was imported later would keep the new thing for good.
    for name, module in list(sys.modules.items()):
        if name == "jarvis" or name.startswith("jarvis."):
            for key, value in list(vars(module).items()):
                if value is original:
                    patch.setattr(module, key, new)


def table_rows(after: str) -> list[list[str]]:
    """The rows of the first table after a heading or another text of the spec, without its two header lines."""
    lines = SPEC.split(after, 1)[1].splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith("|"))
    rows = []
    for line in lines[first + 2:]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in re.split(r"(?<!\\)\|", line)[1:-1]])
    return rows


def hold(path: Path, *, readable: bool = False) -> Callable[[], None]:
    """Opens a file so that nobody else can write, replace or delete it, nor read it unless `readable`, as another program might. Gives back what lets go of it."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(ctypes.c_wchar_p(str(path)), 0x80000000, 1, None, 3, 0, None) if readable else \
        kernel.CreateFileW(ctypes.c_wchar_p(str(path)), 0xC0000000, 0, None, 3, 0, None)
    assert handle not in (None, ctypes.c_void_p(-1).value), ctypes.WinError(ctypes.get_last_error())
    return lambda: kernel.CloseHandle(ctypes.c_void_p(handle))


APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"


def opens_at_sign_in() -> dict[str, tuple[Any, bytes | None]]:
    """What is in the owner's own startup folder: size, time, and what Windows keeps about it, such as that it is switched off. This only looks."""
    guid, place = (ctypes.c_byte * 16)(), ctypes.c_wchar_p()
    ctypes.OleDLL("ole32").CLSIDFromString("{B97D20BB-F46A-4C97-BA10-5E3608430854}", guid)
    ctypes.OleDLL("shell32").SHGetKnownFolderPath(guid, 0, None, ctypes.byref(place))
    with os.scandir(place.value) as entries:
        files = {e.name: (e.stat().st_size, e.stat().st_mtime_ns) for e in entries}
    ctypes.windll.ole32.CoTaskMemFree(place)
    kept: dict[str, bytes] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED) as key:
            kept = {name: value for name, value, _ in (winreg.EnumValue(key, n) for n in range(winreg.QueryInfoKey(key)[1]))}
    except FileNotFoundError:
        pass
    return {name: (files.get(name), kept.get(name)) for name in {*files, *kept}}


def private_words(fake: Any) -> set[str]:
    """Everything that went to Claude and back, in pieces that would be recognised in a log: words of the owner, replies, arguments and results."""
    pieces: set[str] = {fake.key}

    def take(value: Any, least: int = 12) -> None:
        if isinstance(value, str):
            lines = [line.strip()[:60] for line in value.splitlines() if not line.startswith(("Now: ", "Input: "))]
            pieces.update(line for line in lines if len(line) >= least and not re.fullmatch("[a-z_]*", line))
        elif isinstance(value, dict) and value.get("type") in ("tool_use", "server_tool_use"):
            for each in (value.get("input") or {}).values():
                take(each, 6)
        elif isinstance(value, dict):
            for name, each in value.items():
                if name not in ("type", "id", "tool_use_id", "signature", "data", "cache_control"):
                    take(each, least)
        elif isinstance(value, list):
            for each in value:
                take(each, least)

    for request in fake.requests:
        if request["body"]:
            for message in request["body"].get("messages", []):
                take(message["content"])
    for reply in fake.sent:
        take(reply.whole)
    return pieces


def leaks(log: str, fake: Any) -> list[str]:
    """Check A16: what stands in a log and mustn't."""
    found = [piece for piece in private_words(fake) if piece in log or json.dumps(piece)[1:-1] in log or repr(piece)[1:-1] in log]
    addresses = [word for word in log.split() if "://" in word and "127.0.0.1" not in word]
    return found + addresses


def faults(log: str, expected: Iterable[str] = ()) -> list[str]:
    """The `error` lines of a log, except those of the places that a test has made fail on purpose.

    Jarvis catches most exceptions, writes them down and goes on, so without this nobody would notice them."""
    lines = [line for line in log.splitlines() if re.match(r"\S+ \S+ error ", line)]
    return [line for line in lines if not any(f" where={place} " in line for place in expected)]
