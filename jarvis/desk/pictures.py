"""The picture in the frame: the wallpaper of the desktop, or one from the owner's Pictures folder.

It begins with the wallpaper, because somebody may be looking over the owner's shoulder. What the others show and what
they are called goes to the window and nowhere else.
"""

from __future__ import annotations

import base64
import ctypes
import os
import time
from contextlib import suppress
from heapq import heappop, heappush
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from jarvis.pictures import points_of_webp, upright

if TYPE_CHECKING:
    from jarvis.events import Event

WIDTH, HEIGHT = 900, 600
LARGEST = 80_000
QUALITIES = (85, 75, 65, 50, 35)
FORMATS = ("JPEG", "PNG", "GIF", "BMP", "WEBP")
ENDINGS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
# Pillow needs about 100 MB for so many points. Most JPEGs may have more, because it can read them at half the size.
MOST_POINTS = 16_000_000
MOST_POINTS_OF_WEBP = 6_000_000

MOST_FILES = 3_000
HIDDEN = 0x2 | 0x4
# What is in the file is somewhere else, such as in OneDrive, and would have to be fetched first.
AWAY = 0x1000 | 0x40000 | 0x400000

WHICH_WALLPAPER = 0x73
LONGEST_PATH = 260
WINDOWS_COPY = r"%APPDATA%\Microsoft\Windows\Themes\TranscodedWallpaper"
# Stands for it wherever the owner's pictures have their path.
WALLPAPER = ""


class Frame:
    """What is in it now, and what comes next. It belongs on one thread. Without a folder it looks at nothing."""

    def __init__(self, folder: Path | None) -> None:
        self._folder = folder
        self._shown = WALLPAPER
        self._number = 0
        self._jpeg = b""
        self._wallpapers: list[tuple[int, str]] = []
        # They aren't tried again before somebody has changed them.
        self._broken: dict[str, int] = {}
        self.path: Path | None = None
        # How many the owner has, as far as anybody has looked
        self.count = 0
        self.changed_at = float("-inf")

    @property
    def is_own(self) -> bool:
        return self._shown != WALLPAPER

    def event(self, runs: bool) -> Event:
        return {
            "type": "picture",
            "picture": f"data:image/jpeg;base64,{base64.b64encode(self._jpeg).decode()}" if self.path else "",
            "name": self.path.stem if self.path and self.is_own else "",
            "number": self._number,
            "count": self.count,
            "kind": "own" if self.is_own else "wallpaper" if self.path else "none",
            "runs": runs,
        }

    def follow_wallpaper(self) -> None:
        """Shows it if the frame is empty, and again when the owner has chosen another one."""
        if not self._folder or self.is_own or (self.path and _wallpapers() == self._wallpapers):
            return
        if not self._hang(WALLPAPER):
            self.path = None

    def turn(self, step: int, only_own: bool = False) -> None:
        """One further, or one back with -1. They are a ring: the wallpaper, then the newest, and so on to the oldest."""
        found = newest_first(self._folder) if self._folder else []
        ring = [WALLPAPER, *(path for changed, path in found if self._broken.get(path) != changed)]
        if self._shown in ring:
            at = ring.index(self._shown)
            others = ring[at + 1 :] + ring[:at]
        else:
            # It has been deleted since, and the next one has moved up to its place.
            others = ring[self._number :] + ring[: self._number]
        for path in others[::step]:
            if path == WALLPAPER and only_own:
                continue
            if self._hang(path):
                break
            if path != WALLPAPER:
                ring.remove(path)
        self.count = len(ring) - 1
        if self._shown not in ring or not self.path:
            self._shown = WALLPAPER
            if not self._hang(WALLPAPER):
                self.path = None
        self._number = ring.index(self._shown)

    def _hang(self, picture: str) -> bool:
        """False if it can't be shown, and then the one before stays."""
        if picture == WALLPAPER:
            self._wallpapers = _wallpapers() if self._folder else []
        for path in [picture] if picture else [path for _, path in self._wallpapers]:
            jpeg = self._load(path)
            if jpeg:
                self._shown, self.path, self._jpeg, self.changed_at = picture, Path(path), jpeg, time.monotonic()
                return True
        return False

    def _load(self, path: str) -> bytes:
        """Empty for one that is broken. That isn't logged, because the error may tell where it is."""
        try:
            about = os.stat(path)
        except OSError:
            return b""
        if about.st_file_attributes & AWAY:
            return b""
        try:
            return _shrunk(Path(path))
        except MemoryError:
            return b""
        except Exception:
            # Pillow raises almost anything for a damaged file.
            self._broken[path] = about.st_mtime_ns
            return b""


def newest_first(folder: Path) -> list[tuple[int, str]]:
    """The pictures in a folder and in those inside it, without what is hidden or not on this PC, and when they changed."""
    pictures: list[tuple[int, str]] = []
    folders, left = [(0, str(folder))], MOST_FILES
    while folders:
        # The newest folder comes first, so that only old pictures are missing if there are too many.
        with suppress(OSError), os.scandir(heappop(folders)[1]) as entries:
            for entry in entries:
                left -= 1
                if left < 0:
                    return sorted(pictures, reverse=True)
                about = entry.stat(follow_symlinks=False)
                if about.st_file_attributes & (HIDDEN | AWAY) or entry.name.startswith("."):
                    continue
                if entry.is_dir(follow_symlinks=False) and not entry.is_junction():
                    heappush(folders, (-about.st_mtime_ns, entry.path))
                elif entry.is_file(follow_symlinks=False) and entry.name.lower().endswith(ENDINGS):
                    pictures.append((about.st_mtime_ns, entry.path))
    return sorted(pictures, reverse=True)


def _wallpapers() -> list[tuple[int, str]]:
    """The wallpaper and the copy that Windows has made of it. Nothing for a desktop of one colour."""
    path = ctypes.create_unicode_buffer(LONGEST_PATH)
    ctypes.WinDLL("user32").SystemParametersInfoW(WHICH_WALLPAPER, LONGEST_PATH, path, 0)
    found = []
    for place in (path.value, os.path.expandvars(WINDOWS_COPY)) if path.value else ():
        with suppress(OSError):
            found.append((os.stat(place).st_mtime_ns, place))
    return found


def _shrunk(path: Path) -> bytes:
    # Without the second one Pillow loads all of its forty formats as soon as a file isn't in one of the first four.
    from PIL import Image, WebPImagePlugin  # noqa: F401

    if points_of_webp(path) > MOST_POINTS_OF_WEBP:
        raise ValueError("too large")
    with Image.open(path, formats=FORMATS) as opened:
        is_read_whole = opened.format not in ("JPEG", "MPO") or "progressive" in opened.info
        if is_read_whole and opened.width * opened.height > MOST_POINTS:
            raise ValueError("too large")
        picture = upright(opened, WIDTH, HEIGHT).convert("RGB")
    for quality in QUALITIES:
        file = BytesIO()
        picture.save(file, "JPEG", quality=quality)
        if file.tell() <= LARGEST:
            break
    return file.getvalue()
