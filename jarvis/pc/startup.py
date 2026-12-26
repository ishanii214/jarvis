"""Opening Jarvis when the owner signs in: a shortcut in Windows' startup folder, and the switch Windows has for it."""

from __future__ import annotations

import os
import winreg
from contextlib import suppress
from typing import TYPE_CHECKING, Any

from jarvis import log, store
from jarvis.pc.base import PcProblem
from jarvis.pc.child import work_folder

if TYPE_CHECKING:
    from pathlib import Path

    from jarvis.paths import Paths

LINK = "Jarvis.lnk"
ICON = r"jarvis\ui\jarvis.ico"
JARVIS = ["-m", "jarvis"]
MINIMIZED = "--minimized"

# What the owner switches under Settings, Apps, Startup. The first byte of a shortcut's value is odd while it is off.
SWITCHES = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"

NOT_SAVED = "Windows wouldn't save that. Nothing was changed."


def is_on(paths: Paths) -> bool:
    link = paths.startup / LINK
    return link.exists() and (_read_switch() or b"\0")[0] % 2 == 0 and _opens_this_jarvis(link, paths)


def turn(paths: Paths, on: bool) -> None:
    """Writes the shortcut afresh, or removes it."""
    from comtypes import COMError

    try:
        _change(paths.startup / LINK, _shortcut(paths) if on else None)
        return
    except (COMError, OSError, store.SaveError):
        log.error("startup")
    # Not raised above: an exception that carries the other one would keep its COM objects alive for too long.
    raise PcProblem(NOT_SAVED)


def _change(link: Path, content: bytes | None) -> None:
    """The file and Windows' switch for it, or neither of them. A switch that stays would keep a new shortcut off."""
    before = _read_switch()
    # First, because it can be put back when Windows then refuses the file.
    _remove_switch()
    try:
        if content is None:
            link.unlink(missing_ok=True)
        else:
            link.parent.mkdir(parents=True, exist_ok=True)
            store.write_bytes(link, content)
    except (OSError, store.SaveError):
        if before is not None:
            _write_switch(before)
        raise


def _read_switch() -> bytes | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SWITCHES) as key:
            return winreg.QueryValueEx(key, LINK)[0]
    except OSError:
        return None


def _remove_switch() -> None:
    with suppress(FileNotFoundError):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SWITCHES, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, LINK)


def _write_switch(value: bytes) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SWITCHES, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, LINK, 0, winreg.REG_BINARY, value)


def _shortcut(paths: Paths) -> bytes:
    """The content of a new one. It is made in a folder of Jarvis's own, because Windows' may only get it whole."""
    from comtypes.persist import IPersistFile

    program, folder = _start_of(paths)
    shortcut = _new_shortcut()
    shortcut.SetPath(program)
    shortcut.SetArguments(" ".join([*JARVIS, MINIMIZED]))
    shortcut.SetWorkingDirectory(folder)
    shortcut.SetIconLocation(str(paths.program / ICON), 0)
    with work_folder(paths) as place:
        file = place / LINK
        shortcut.QueryInterface(IPersistFile).Save(str(file), False)
        return file.read_bytes()


def _opens_this_jarvis(link: Path, paths: Paths) -> bool:
    """Not one in another folder, and nothing else that has the same name."""
    from comtypes import COMError
    from comtypes.persist import STGM_READ, IPersistFile
    from comtypes.shelllink import SLGP_RAWPATH

    shortcut = _new_shortcut()
    try:
        shortcut.QueryInterface(IPersistFile).Load(str(link), STGM_READ)
        found = shortcut.GetPath(SLGP_RAWPATH), shortcut.GetWorkingDirectory()
        arguments = shortcut.GetArguments()
    except (COMError, OSError):
        return False
    is_same_place = [os.path.normcase(path) for path in found] == [os.path.normcase(path) for path in _start_of(paths)]
    return is_same_place and arguments.split()[: len(JARVIS)] == JARVIS


def _start_of(paths: Paths) -> tuple[str, str]:
    """The program that opens Jarvis's window, and the folder it has to start in."""
    return str(paths.python.with_name("pythonw.exe")), str(paths.program)


def _new_shortcut() -> Any:
    """An empty one. Its thread has to be ready for COM, as those of the tools are."""
    from comtypes import CoCreateInstance
    from comtypes.shelllink import IShellLinkW, ShellLink

    return CoCreateInstance(ShellLink._reg_clsid_, IShellLinkW)
