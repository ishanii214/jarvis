"""The files that pages give: where they go, what they are called, and when they are there."""

from __future__ import annotations

import contextlib
import mimetypes
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import unquote, urlsplit

if TYPE_CHECKING:
    from jarvis.cancel import CancelToken

LONGEST_NAME = 120
NOT_IN_A_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]')
NOT_A_NAME = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", re.IGNORECASE)
# What runs when it is opened. Such a file only comes when Jarvis has asked for one.
RUNS = frozenset(
    "exe msi msix appx bat cmd com scr ps1 psm1 vbs vbe js jse wsf wsh hta lnk url reg pif cpl jar iso img vhd vhdx "
    "application gadget msc dll sys inf scf library-ms settingcontent-ms appref-ms chm one xll wll ppam xlam".split()
)
NAMELESS = "download"
# Where Python would take a less usual one, or none
USUAL_ENDINGS = {
    "image/jpeg": ".jpg", "image/webp": ".webp", "video/mp4": ".mp4", "audio/mpeg": ".mp3", "audio/ogg": ".ogg",
}  # fmt: skip
POLL_SECONDS = 0.1


@dataclass
class Coming:
    """A file on its way. state: "coming", "done" or "failed"."""

    path: Path
    size: int = 0
    received: int = 0
    state: str = "coming"
    began: float = field(default_factory=time.monotonic)


class DownloadFailed(Exception):
    """kind: "none" when no file has begun to come, "late" when it hasn't finished in time, or "failed"."""

    def __init__(self, kind: str, coming: Coming | None = None) -> None:
        super().__init__(kind)
        self.kind = kind
        self.coming = coming


class Catch:
    """The files that have begun to come since somebody has asked for one."""

    def __init__(self, lock: threading.Condition) -> None:
        self._new = lock
        self.files: list[Coming] = []

    def wait(self, token: CancelToken, to_begin: float, to_end: float) -> Path:
        """The first file, when it is there. Raises DownloadFailed, or Cancelled."""
        until = time.monotonic() + to_begin
        while not self.files:
            token.check()
            if time.monotonic() > until:
                raise DownloadFailed("none")
            self._rest()
        coming = self.files[0]
        until = time.monotonic() + to_end
        while coming.state == "coming":
            token.check()
            if time.monotonic() > until:
                raise DownloadFailed("late", coming)
            self._rest()
        if coming.state != "done":
            raise DownloadFailed("failed", coming)
        return coming.path

    def _rest(self) -> None:
        with self._new:
            self._new.wait(POLL_SECONDS)


class Downloads:
    """The window tells it what comes. Whoever has asked for a file waits for it here."""

    def __init__(self, folder: Path) -> None:
        self._usual = folder
        self._folder = folder
        self._new = threading.Condition()
        self._catch: Catch | None = None
        # Everything that has begun to come, the newest last
        self.files: list[Coming] = []

    @property
    def is_busy(self) -> bool:
        return any(coming.state == "coming" for coming in self.files)

    @contextmanager
    def expect(self, folder: Path | None = None) -> Iterator[Catch]:
        """What begins to come until the end of this block was asked for, and goes into that folder."""
        catch = Catch(self._new)
        with self._new:
            self._folder, self._catch = folder or self._usual, catch
        try:
            yield catch
        finally:
            with self._new:
                self._folder, self._catch = self._usual, None

    def begin(self, name: str, size: int = 0) -> Coming | None:
        """A file wants to come. None: nobody has asked for it, and it is one that could do harm."""
        with self._new:
            name = clean_name(name)
            if self._catch is None and Path(name).suffix.lstrip(".").lower() in RUNS:
                return None
            coming = Coming(free_path(self._folder, name), size)
            self.files.append(coming)
            if self._catch:
                self._catch.files.append(coming)
            self._new.notify_all()
        return coming

    def wait(self, coming: Coming, token: CancelToken, seconds: float) -> None:
        """Until it is there or has failed, but no longer than that."""
        until = time.monotonic() + seconds
        while coming.state == "coming" and time.monotonic() < until:
            token.check()
            with self._new:
                self._new.wait(POLL_SECONDS)

    def update(self, coming: Coming, state: str, received: int = 0) -> None:
        with self._new:
            coming.state = state
            coming.received = received or coming.received
            self._new.notify_all()


def clean_name(name: str) -> str:
    """A name that Windows takes. The ending stays as it is, however long the name was."""
    name = " ".join(NOT_IN_A_NAME.sub(" ", name).split()).strip(". ")
    if not name or NOT_A_NAME.fullmatch(name):
        name = f"{NAMELESS} {name}".strip()
    if len(name) <= LONGEST_NAME:
        return name
    ending = Path(name).suffix[:20]
    return name[: LONGEST_NAME - len(ending)].rstrip(". ") + ending


def name_of_file(address: str, headers: dict[str, str]) -> str:
    """The name that a browser would give a file, from its address and what the site says about it."""
    given = headers.get("content-disposition", "")
    if found := re.search(r"filename\*\s*=\s*[\w-]+'[^']*'([^;]+)", given, re.IGNORECASE):
        return unquote(found[1].strip(' "'))
    if found := re.search(r'filename\s*=\s*(?:"([^"]+)"|([^;]+))', given, re.IGNORECASE):
        return (found[1] or found[2]).strip()
    name = unquote(urlsplit(address).path.rpartition("/")[2])
    if Path(name).suffix:
        return name
    kind = headers.get("content-type", "").partition(";")[0].strip().lower()
    return (name or NAMELESS) + (USUAL_ENDINGS.get(kind) or mimetypes.guess_extension(kind) or "")


def mark_as_from_the_web(file: Path, address: str) -> None:
    """The mark that browsers put on a file, so that Windows and other programs are careful with it."""
    with contextlib.suppress(OSError):
        Path(f"{file}:Zone.Identifier").write_text(f"[ZoneTransfer]\nZoneId=3\nHostUrl={address}\n", encoding="utf-8")


def free_path(folder: Path, name: str) -> Path:
    """The file with this name, or with a number behind it when there is one already. Makes the folder."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    number = 1
    while path.exists():
        path = folder / f"{Path(name).stem} ({number}){Path(name).suffix}"
        number += 1
    return path
