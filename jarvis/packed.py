"""Loads the installed packages from one file instead of thousands, so that Jarvis answers seconds earlier after a start.

Windows and the virus scanner look at every file that is opened, and the Claude library alone has almost 4,000 of them.
The pack holds the compiled code of what a start had loaded once it had given its first answer. When a package or Python
changes, the pack no longer counts and is made again. Without one everything loads as usual.
"""

from __future__ import annotations

import ctypes
import hashlib
import marshal
import os
import sys
import sysconfig
import zlib
from importlib.machinery import ModuleSpec, PathFinder, SourceFileLoader
from importlib.util import spec_from_file_location
from pathlib import Path
from types import CodeType

PACKAGES = sysconfig.get_path("purelib")
PLACES = (PACKAGES, sysconfig.get_path("stdlib"))
BACKGROUND = 0x00100000  # PROCESS_MODE_BACKGROUND_BEGIN: the processor and the disk only when nobody else wants them


class Pack:
    """Finds modules in the pack. They get Python's usual loader, which only takes their code from here."""

    def __init__(self, modules: dict[str, tuple[int, str, bytes]]) -> None:
        self._modules = modules

    def find_spec(self, name: str, path: object = None, target: object = None) -> ModuleSpec | None:
        found = self._modules.pop(name, None)
        if found is None:
            return None
        place, file, code = found
        origin = os.path.join(PLACES[place], file)
        inside = [os.path.dirname(origin)] if os.path.basename(file) == "__init__.py" else None
        loader = _Loader(name, origin, code)
        return spec_from_file_location(name, origin, loader=loader, submodule_search_locations=inside)

    def forget(self) -> None:
        """Frees the memory of what this start didn't need. Later imports take the usual way."""
        self._modules.clear()


class _Loader(SourceFileLoader):
    def __init__(self, name: str, origin: str, code: bytes) -> None:
        super().__init__(name, origin)
        self._code = code

    def get_code(self, name: str) -> CodeType | None:
        code, self._code = self._code, b""
        return marshal.loads(code) if code else super().get_code(name)


def use_pack(file: Path) -> Pack | None:
    """None when there is no pack, or one that doesn't fit the packages. Then a new one is needed."""
    try:
        with open(file, "rb") as stream:
            if stream.read(32) != _fingerprint():
                return None
            checksum, content = stream.read(4), stream.read()
        if zlib.crc32(content).to_bytes(4) != checksum:
            return None
    except OSError:
        return None
    pack = Pack(marshal.loads(content))
    # Right before the one that looks at the disk, so that whatever else is in the list still comes first.
    sys.meta_path.insert(sys.meta_path.index(PathFinder), pack)
    return pack


def loaded_modules() -> list[str]:
    """What a pack should hold: every module so far that is a file of a package or of Python, as "name|file"."""
    lines = []
    for name, module in list(sys.modules.items()):
        spec = getattr(module, "__spec__", None)
        if spec and spec.name == name and isinstance(spec.loader, SourceFileLoader) and _place_of(spec.origin):
            lines.append(f"{name}|{spec.origin}")
    return lines


def make_pack(file: Path, modules: list[str]) -> None:
    """Reads thousands of files, so it runs in a process of its own."""
    fingerprint, pack = _fingerprint(), {}
    for line in modules:
        name, _, origin = line.partition("|")
        where, code = _place_of(origin), SourceFileLoader(name, origin).get_code(name)
        if where and code:
            pack[name] = (*where, marshal.dumps(code))
    content, new = marshal.dumps(pack), file.with_name(f"{file.name}.new")
    new.write_bytes(fingerprint + zlib.crc32(content).to_bytes(4) + content)
    os.replace(new, file)


def _place_of(origin: str) -> tuple[int, str] | None:
    for number, place in enumerate(PLACES):
        if os.path.normcase(origin).startswith(os.path.normcase(place) + os.sep):
            return number, origin[len(place) + 1 :]
    return None


def _fingerprint() -> bytes:
    """Of Python and of all installed packages with the time of their installation."""
    names = sorted(name for name in os.listdir(PACKAGES) if name.endswith(".dist-info"))
    # Every folder is asked for its time, because Windows refreshes the times in the list of a folder only later.
    packages = [(name, os.stat(os.path.join(PACKAGES, name)).st_mtime_ns) for name in names]
    # A shortcut may write the folder in other letters than the process that makes the pack.
    return hashlib.sha256(repr((sys.version, os.path.normcase(PACKAGES), packages)).encode()).digest()


if __name__ == "__main__":
    # python -I -X utf8 packed.py {the pack} {a file with the lines of loaded_modules()}
    ctypes.WinDLL("kernel32").SetPriorityClass(ctypes.c_void_p(-1), BACKGROUND)
    make_pack(Path(sys.argv[1]), Path(sys.argv[2]).read_text(encoding="utf-8").splitlines())
