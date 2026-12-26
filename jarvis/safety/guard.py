"""Stops a skill at the moment it touches a secret place, however it came by the path.

A skill can split, join and fill in what Claude writes into an input in more ways than a look at the text can foresee.
But Python tells a hook about every file and folder that its own functions are about to use.
"""

from __future__ import annotations

import os
import re
import sys
from importlib.machinery import PathFinder
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jarvis.safety.files import (
    SECRET,
    Landmarks,
    holds_secret,
    is_inside,
    is_secret,
    path_in_address,
    real_path,
    without_streams,
)

if TYPE_CHECKING:
    from importlib.machinery import ModuleSpec
    from types import ModuleType

    from jarvis.paths import Paths

# What Python is about to do, and how many paths come first among its arguments.
WATCHED = {
    "open": 1,
    "os.chdir": 1,
    "os.listdir": 1,
    "os.scandir": 1,
    "os.mkdir": 1,
    "os.rename": 2,
    "os.remove": 1,
    "os.rmdir": 1,
    "os.link": 2,
    "os.symlink": 2,
    "os.truncate": 1,
    "os.startfile": 1,
    "sqlite3.connect": 1,
    "_winapi.CopyFile2": 2,
    "_winapi.CreateFile": 1,
}
MODULE_FILES = {".py", ".pyc", ".pyd"}
DEVICE = ("\\\\.\\", "\\\\?\\")
PIPE = "\\\\.\\pipe\\"
# Where SQLite stops reading the path in an address.
END_OF_PATH = re.compile(r"[?#]|%00")


def set_guard(paths: Paths) -> None:
    """From now on, and until this process ends, using a secret place raises PermissionError."""
    guard = _Guard(paths)
    sys.addaudithook(guard.hear)
    sys.meta_path.insert(0, _RecycleBin(guard))


class _Guard:
    def __init__(self, paths: Paths) -> None:
        self._marks = Landmarks(paths)
        self._python = [Path(real_path(folder)) for folder in {sys.prefix, sys.base_prefix}]
        # Looked up before the skill can change anything.
        _ = self._marks.secret

    def hear(self, event: str, args: tuple[Any, ...]) -> None:
        for number, item in enumerate(args[: WATCHED.get(event, 0)]):
            if not isinstance(item, (str, bytes, os.PathLike)):
                continue
            text = os.fsdecode(item)
            self.check(text, with_contents=event == "os.rename" and number == 0)
            if event == "sqlite3.connect" and text.startswith("file:"):
                # SQLite also takes an address, such as file:///C:/folder/name?mode=ro.
                self.check(path_in_address(END_OF_PATH.split(text[5:])[0]))

    def check(self, text: str, with_contents: bool = False) -> None:
        """with_contents says that what is in a folder goes along with it."""
        text = text.replace("/", "\\")
        if text.startswith("\\??\\"):
            # Only Windows itself writes it like this, but it also takes it from others.
            text = f"\\\\?\\{text[4:]}"
        if text.startswith(DEVICE) and ".." in text.split("\\"):
            # Windows and Python disagree about where this leads, and nobody needs it.
            raise PermissionError(SECRET.reason)
        path = without_streams(os.path.abspath(text))
        if path.lower().startswith(PIPE):
            # Asking where a pipe leads would already open it.
            return
        plain = Path(path)
        if plain.suffix.lower() in MODULE_FILES and self._is_python(plain):
            # A package is hundreds of files, and to follow each of them would take a second or two.
            return
        real = real_path(path)
        if real.startswith(DEVICE) and "\\" in real[4:]:
            # A file on something that has no drive letter, so nobody can tell what it is.
            raise PermissionError(SECRET.reason)
        found = Path(real)
        if self._is_python(found):
            # The packages have files such as cacert.pem in them.
            return
        if (
            is_secret(found, self._marks)
            or is_secret(plain, self._marks)
            or (with_contents and holds_secret(found, self._marks))
        ):
            raise PermissionError(SECRET.reason)

    def _is_python(self, path: Path) -> bool:
        return any(is_inside(path, folder) for folder in self._python)


class _RecycleBin:
    """Has send2trash checked as well, as soon as a skill imports it.

    It is the one package for skills that uses files without Python's own functions, and too slow to load for nothing.
    """

    def __init__(self, guard: _Guard) -> None:
        self._guard = guard

    def find_spec(self, name: str, path: Any = None, target: Any = None) -> ModuleSpec | None:
        spec = PathFinder.find_spec(name) if name == "send2trash" else None
        if spec and spec.loader:
            load = spec.loader.exec_module

            def load_checked(module: ModuleType) -> None:
                load(module)
                self._put_check_before(module)

            spec.loader.exec_module = load_checked
        return spec

    def _put_check_before(self, package: ModuleType) -> None:
        recycle = package.send2trash

        def send2trash(paths: Any) -> None:
            items = [paths] if isinstance(paths, (str, bytes, os.PathLike)) else list(paths)
            for item in items:
                folder, name = os.path.split(os.fsdecode(item))
                # Windows fills in * and ? by itself, so anything in the folder can be meant.
                names = os.listdir(folder or ".") if "*" in name or "?" in name else [name]
                for each in names:
                    self._guard.check(os.path.join(folder, each), with_contents=True)
            recycle(items)

        package.send2trash = sys.modules[recycle.__module__].send2trash = send2trash
