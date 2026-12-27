"""The websites on the disk: one folder for each in Documents\\Websites, and in Jarvis's own folder what it has noted
about each and how the files were before every change."""

from __future__ import annotations

import re
import shutil
import time
from contextlib import suppress
from dataclasses import asdict, dataclass, field, fields
from difflib import SequenceMatcher
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jarvis.store import read_json, write_bytes, write_json

if TYPE_CHECKING:
    from collections.abc import Mapping

    from jarvis.paths import Paths

FOLDER = "Websites"
PAGE = "index.html"
CODE = (".html", ".htm", ".css", ".js")
MOST_VERSIONS = 20
LONGEST_NAME = 60
NOT_IN_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)
NEAR_ENOUGH = 0.55


@dataclass
class Notes:
    """What Jarvis knows about a site beside its files."""

    title: str = ""
    wish: str = ""
    plan: str = ""
    language: str = "en"
    others: list[str] = field(default_factory=list)
    credits: list[dict[str, str]] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Site:
    """A website of the owner. changed: when, in seconds since 1970."""

    root: Path
    title: str
    changed: float

    @property
    def name(self) -> str:
        return self.root.name


class Shelf:
    def __init__(self, paths: Paths) -> None:
        self.root = paths.documents / FOLDER
        self._own = paths.data / "sites"

    @property
    def fonts(self) -> Path:
        return self._own / "fonts"

    @property
    def photos(self) -> Path:
        """What the searches for photos have found."""
        return self._own / "photos"

    def new_folder(self, title: str) -> Path:
        """An empty folder for a site with this name. An existing one is never used again."""
        name = " ".join(NOT_IN_NAMES.sub(" ", title).split())[:LONGEST_NAME].strip(" .") or "Website"
        if RESERVED.fullmatch(name):
            name = f"{name} site"
        self.root.mkdir(parents=True, exist_ok=True)
        path, number = self.root / name, 2
        # What Jarvis keeps about a site stays when its folder is deleted. A new one mustn't take over those versions.
        while path.exists() or (self._own / path.name).exists():
            path, number = self.root / f"{name}-{number}", number + 1
        path.mkdir()
        return path

    def sites(self) -> list[Site]:
        """All sites, the one that was changed last first."""
        if not self.root.is_dir():
            return []
        found = []
        for root in self.root.iterdir():
            with suppress(OSError):
                if (root / PAGE).is_file():
                    changed = max(file.stat().st_mtime for file in code_files(root))
                    found.append(Site(root, self.notes(root).title or root.name, changed))
        return sorted(found, key=lambda site: site.changed, reverse=True)

    def find(self, asked: str) -> Site | None:
        """The site that is meant. Without a name it is the last one."""
        sites = self.sites()
        wanted = _plain(asked)
        if not wanted:
            return sites[0] if sites else None

        def likeness(site: Site) -> float:
            names = [_plain(site.name), _plain(site.title)]
            if any(name and (wanted in name or name in wanted) for name in names):
                return 1.0
            return max(SequenceMatcher(None, wanted, name).ratio() for name in names)

        best = max(sites, key=likeness, default=None)
        return best if best and likeness(best) >= NEAR_ENOUGH else None

    def notes(self, root: Path) -> Notes:
        return read_json(self._notes_file(root), _read_notes, Notes()).value

    def save_notes(self, root: Path, notes: Notes) -> None:
        file = self._notes_file(root)
        file.parent.mkdir(parents=True, exist_ok=True)
        write_json(file, asdict(notes))

    def keep_version(self, root: Path) -> None:
        """Remembers how the files are now, for "take that back"."""
        versions = self._versions(root)
        folder = self._own / root.name / "versions" / f"{int(time.time() * 1000)}"
        folder.mkdir(parents=True)
        for file in code_files(root):
            copy = folder / file.relative_to(root)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, copy)
        notes = self._notes_file(root)
        if notes.is_file():
            shutil.copyfile(notes, folder / notes.name)
        for old in versions[: -MOST_VERSIONS + 1]:
            shutil.rmtree(old, ignore_errors=True)

    def take_back(self, root: Path) -> bool:
        """Puts the files back as they were before the last change. False when there is nothing to go back to."""
        versions = self._versions(root)
        # A change that ended before it had written anything has left the same files here.
        while versions and _code_in(versions[-1]) == _code_in(root):
            shutil.rmtree(versions.pop(), ignore_errors=True)
        if not versions:
            return False
        last = versions[-1]
        before = {file.relative_to(last): file for file in code_files(last)}
        for file in code_files(root):
            if file.relative_to(root) not in before:
                file.unlink()
        write_files(root, {path.as_posix(): file.read_bytes() for path, file in before.items()})
        notes = last / self._notes_file(root).name
        if notes.is_file():
            write_bytes(self._notes_file(root), notes.read_bytes())
        shutil.rmtree(last, ignore_errors=True)
        return True

    def _versions(self, root: Path) -> list[Path]:
        folder = self._own / root.name / "versions"
        return sorted(folder.iterdir(), key=lambda path: path.name) if folder.is_dir() else []

    def _notes_file(self, root: Path) -> Path:
        return self._own / root.name / "notes.json"


def code_files(root: Path) -> list[Path]:
    """The files of a site that are text: in its folder and the folders right in it."""
    folders = [root, *(path for path in root.iterdir() if path.is_dir() and not path.name.startswith("."))]
    files = [path for folder in folders for path in folder.iterdir() if path.is_file()]
    return sorted(path for path in files if path.suffix.lower() in CODE)


def _code_in(root: Path) -> dict[Path, bytes]:
    return {file.relative_to(root): file.read_bytes() for file in code_files(root)}


def write_files(root: Path, files: Mapping[str, str | bytes]) -> list[str]:
    """Writes those that have changed, and returns their names."""
    written = []
    for name, content in files.items():
        data = content.encode("utf-8", "replace") if isinstance(content, str) else content
        path = root / name
        if path.is_file() and path.read_bytes() == data:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        write_bytes(path, data)
        written.append(name)
    return written


def _read_notes(value: Any) -> Notes:
    if not isinstance(value, dict):
        raise ValueError
    names = {one.name for one in fields(Notes)}
    return Notes(**{name: part for name, part in value.items() if name in names})


def _plain(text: str) -> str:
    text = re.sub(r"\b(the|my|our|website|web|site|page|shop|for)\b", " ", text.lower())
    return " ".join(re.sub(r"[^\w]+", " ", text).split())
