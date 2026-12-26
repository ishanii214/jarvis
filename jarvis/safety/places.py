"""The places on this PC that a text can lead to.

Claude chooses the inputs of a skill, and a program can make a path of any text: it splits a list, fills in a variable
or puts a folder in front. So every part of a text is tried from every folder that it could start from.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Iterator
from contextlib import suppress
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from jarvis.paths import KNOWN_FOLDERS
from jarvis.pc.child import child_environment
from jarvis.safety.files import (
    SECRET_PLACES,
    is_at_home,
    is_inside,
    is_secret,
    is_secret_by_name,
    landmarks,
    long_form,
    path_in_address,
    real_path,
    suggests_passwords,
    without_streams,
)

if TYPE_CHECKING:
    from jarvis.paths import Paths
    from jarvis.safety.files import Landmarks

LONGEST_PATH = 1000
QUOTES = "\"'`‘’‚‛“”„‟‹›«»"
BRACKETS = r"()\[\]{}<>（）［］｛｝＜＞〈〉《》「」『』【】〔〕⟨⟩⟪⟫"
# Everything that ends a line in Python, and what else can stand between the items of a list.
BETWEEN_ITEMS = "\t\n\v\f\r\x1c-\x1e\x85\u2028\u2029;,|"
IS_LIST = re.compile(f"[{BETWEEN_ITEMS}]")
BETWEEN_PARTS = re.compile(f"[{BETWEEN_ITEMS}={BRACKETS}{QUOTES}]+")
NEVER_IN_A_PATH = re.compile('[\x00-\x1f"<>|]')
BULLET = re.compile(r"\A(?:[-*+•]|\d+[.)])\s+")
WILDCARD = re.compile(r"[*?]|\[!?\]?[^\]]*\]")
DRIVE = re.compile(r"[A-Za-z]:")
# With a letter before it, as in https:/, it is no drive.
AT_A_DRIVE = re.compile(r"(?<![A-Za-z])(?=[A-Za-z]:\\)")
FULL_PATH = re.compile(r"[A-Za-z]:\\|\\\\[^\\\s]+(?:\\|\Z)")
# \\?\C:\, \\.\C:\ and \??\C:\ are other ways to write C:\.
DEVICE_PREFIX = re.compile(r"\A\\(?:\\[?.]|\?\?)\\(?=[A-Za-z]:\\)")
SHORT_NAME = re.compile(r"~\d")
IGNORED_END = re.compile(r"(?<=[^\\. ])[. ]+\Z")


@dataclass(frozen=True)
class Place:
    """Where a text leads, when that isn't simply one of the owner's own folders."""

    path: str
    kind: Literal["secret", "home", "elsewhere", "passwords"]


def find_place(values: Iterable[object], p: Paths | Landmarks) -> Place | None:
    """The first secret place that one of the texts can lead to, or else the first place that needs a look.

    Those are the home folder itself, where programs keep private data, everything outside the owner's own folders, and
    files with a name that suggests passwords.
    """
    texts = [value for value in values if isinstance(value, str)]
    needs_look = None
    for place in _Search(texts, landmarks(p)).places():
        if place.kind == "secret":
            return place
        needs_look = needs_look or place
    return needs_look


class _Search:
    """Goes by names first and asks the disk only about what can be there: a text can have thousands of parts."""

    def __init__(self, texts: list[str], marks: Landmarks) -> None:
        paths = marks.paths
        self._texts = texts
        self._marks = marks
        self._home = str(paths.home)
        self._variables = {name.lower(): value for name, value in child_environment(paths, marks.is_dry_run).items()}
        self._variable = _variable_pattern(self._variables)
        user = re.escape(self._variables.get("username", ""))
        self._home_sign = re.compile(rf"\A~(?:{user})?(?=\\|\Z)", re.IGNORECASE)

        self._run_folder = paths.work / "run"
        known = [str(getattr(paths, name)) for name in KNOWN_FOLDERS]
        whole = [self._as_path(text.strip().strip(QUOTES)) for text in texts]
        others = [path for path in whole if FULL_PATH.match(path)]
        self._folders = list(dict.fromkeys([str(self._run_folder), *known, *others]))
        self._roots = list(dict.fromkeys(f"{folder[:2]}\\" for folder in self._folders if DRIVE.match(folder)))
        self._contents = _Contents()
        # A secret place that begins in one of these folders and ends in a text has its last name in the text.
        self._last_names = {place.rpartition("\\")[2] for place in SECRET_PLACES}
        self._last_names |= {marks.registry.name.lower(), marks.browser.name.lower()}

    def places(self) -> Iterator[Place]:
        for path in dict.fromkeys(path for text in self._texts for path in self._paths_in(text)):
            is_full = bool(FULL_PATH.match(path))
            ways = [path] if is_full or path.startswith("\\\\") else self._from_folders(path)
            for full in dict.fromkeys(map(os.path.abspath, ways)):
                place = self._judge(full, is_full)
                if place:
                    yield place

    def _paths_in(self, text: str) -> Iterator[str]:
        """The parts of a text that can be a path, and so can the whole of it: a name can have brackets or a comma in it.

        The owner reads about the first place that is found, and for a list that has to be one of its items.
        """
        parts = BETWEEN_PARTS.split(text)
        if not NEVER_IN_A_PATH.search(text.strip()):
            parts.insert(len(parts) if IS_LIST.search(text) else 0, text)
        paths = [self._as_path(BULLET.sub("", part.strip())) for part in dict.fromkeys(parts)]
        # A drive begins a path wherever it stands. The shortest one has the least of the rest around it.
        paths += sorted((path for whole in paths for path in AT_A_DRIVE.split(whole)[1:]), key=len)
        for path in paths:
            if len(path) > LONGEST_PATH and not FULL_PATH.match(path):
                # Windows and Python leave out what changes nothing, so padding must not hide a path.
                path = IGNORED_END.sub("", os.path.normpath(path))
            if path and (len(path) <= LONGEST_PATH or FULL_PATH.match(path)):
                yield path

    def _as_path(self, text: str) -> str:
        """The text the way Windows would write it as a path."""
        if "%" in text or "$" in text:
            text = self._variable.sub(self._fill_in, text)
        if text[:5].lower() == "file:":
            text = path_in_address(text[5:])
        path = text.replace("/", "\\")
        if path.startswith("~"):
            path = self._home_sign.sub(lambda _: self._home, path)
        elif path.startswith("\\"):
            path = DEVICE_PREFIX.sub("", path)
        return path

    def _fill_in(self, variable: re.Match[str]) -> str:
        name = next(group for group in variable.groups() if group)
        return self._variables[name.lower()]

    def _from_folders(self, path: str) -> list[str]:
        """The full paths that this one can become, without those that aren't there and name nothing secret."""
        starts, rest = self._starts(path)
        names = _plain_names(rest)
        names_secret = is_secret_by_name(names) or not self._last_names.isdisjoint(names)
        if names_secret or "\\..\\" in f"\\{rest}\\" or SHORT_NAME.search(rest):
            chosen = starts
        elif not names:
            # "." and "..." are the folder itself, and only a whole drive needs a look then.
            chosen = [start for start in starts if start.endswith("\\")]
        elif WILDCARD.search(names[0]):
            # A pattern stands for the folder it is used in, and of these only the home folder and a drive need a look.
            to_look_at = [start for start in starts if start == self._home or start.endswith("\\")]
            chosen = [start for start in to_look_at if _fits_one(names[0], self._contents[start])]
        else:
            chosen = [start for start in starts if names[0] in self._contents[start]]
        return [f"{start}\\{rest}" for start in chosen]

    def _starts(self, path: str) -> tuple[list[str], str]:
        """The folders that a path can start from when it isn't full, and the path without its drive or first slash."""
        if path.startswith("\\"):
            return self._roots, path[1:]
        if not DRIVE.match(path):
            return self._folders, path
        drive, rest = path[:2].upper(), path[2:]
        on_this_drive = [folder for folder in self._folders if folder[:2].upper() == drive]
        return on_this_drive or [f"{drive}\\"], rest

    def _judge(self, path: str, is_full: bool) -> Place | None:
        """path comes from os.path.abspath(), so it is as Windows reads it."""
        if is_secret_by_name(_plain_names(path)) or is_secret(Path(path), self._marks):
            return Place(path, "secret")
        if path.startswith("\\\\"):
            # Asking Windows about \\server\share would send the owner's sign-in details there.
            return Place(path, "elsewhere") if is_full else None
        path = without_streams(path)
        wildcard = WILDCARD.search(path)
        if wildcard:
            path = os.path.dirname(path[: wildcard.start()])
        found = Path(real_path(path))
        if is_secret(found, self._marks):
            return Place(str(found), "secret")
        if not is_full and (is_inside(Path(path), self._run_folder) or not os.path.lexists(long_form(path))):
            return None
        if found == self._marks.home:
            return Place(str(found), "home")
        there = long_form(str(found))
        if not is_at_home(found, os.path.isdir(there), self._marks):
            return Place(str(found), "elsewhere")
        return Place(str(found), "passwords") if suggests_passwords(found.name) and os.path.isfile(there) else None


class _Contents(dict[str, set[str]]):
    """What is in each folder, in small letters. Looks when a folder is asked for the first time."""

    def __missing__(self, folder: str) -> set[str]:
        names: set[str] = set()
        # Another PC is never asked, see _judge().
        if not folder.startswith("\\\\"):
            with suppress(OSError):
                names = {name.lower() for name in os.listdir(folder)}
        self[folder] = names
        return names


def _variable_pattern(names: Iterable[str]) -> re.Pattern[str]:
    """Finds these variables in the ways of cmd, PowerShell and Python: %NAME%, $env:NAME, $NAME and ${NAME}."""
    known = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    return re.compile(rf"%({known})%|\$(?:env:)?({known})(?!\w)|\$\{{(?:env:)?({known})\}}", re.IGNORECASE)


def _plain_names(path: str) -> tuple[str, ...]:
    """The names in small letters, without streams and without the dots and spaces that Windows ignores at the end."""
    names = (name.partition(":")[0].rstrip(". ") for name in path.lower().split("\\"))
    return tuple(name for name in names if name)


def _fits_one(pattern: str, names: set[str]) -> bool:
    """Whether one of the names fits. Tells most of them by their beginning and length, which is much quicker."""
    start, length = WILDCARD.split(pattern)[0], len(WILDCARD.sub("?", pattern))
    likely = [name for name in names if name.startswith(start) and ("*" in pattern or len(name) == length)]
    return any(fnmatchcase(name, pattern) for name in likely)
