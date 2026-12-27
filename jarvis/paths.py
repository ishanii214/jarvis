"""Folders and files, and the switches that replace parts of Jarvis in a trial run."""

from __future__ import annotations

import ctypes
import os
import uuid
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from collections.abc import Mapping

CLAUDE_URL = "https://api.anthropic.com"
VOICE_URL = "https://api.elevenlabs.io"

KNOWN_FOLDERS = {
    "home": "5E6C858F-0E22-4760-9AFE-EA3317B67173",
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "music": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
}
SYSTEM_FOLDERS = {
    "windows": "F38BF404-1D43-42F2-9305-67DE0B28FC23",
    "program files": "905E63B6-C1BF-494E-B29C-65B732D3D21A",
    "program files (x86)": "7C5A40EF-A0FB-4BFC-874A-C0F2E0B9FA8E",
}
ALL_FOLDERS = {
    **KNOWN_FOLDERS,
    **SYSTEM_FOLDERS,
    "program data": "62AB5D82-FDC1-4DC3-A9DD-070D1D495D97",
    "startup": "B97D20BB-F46A-4C97-BA10-5E3608430854",
}
# Without this flag Windows doesn't know a folder that was deleted, and Jarvis wouldn't start for want of, say, Music.
KF_FLAG_DONT_VERIFY = 0x4000


@dataclass(frozen=True)
class Paths:
    """Every folder and file that Jarvis uses."""

    program: Path
    models: Path
    python: Path
    root: Path
    env_file: Path
    skills: Path
    data: Path
    settings_file: Path
    memory_file: Path
    reminders_file: Path
    plans_file: Path
    backups: Path
    logs: Path
    pack: Path
    webview: Path
    work: Path
    dry_run_log: Path
    home: Path
    desktop: Path
    documents: Path
    downloads: Path
    pictures: Path
    music: Path
    videos: Path
    startup: Path

    @property
    def attached(self) -> Path:
        """Copies of what the owner has attached to a message. It is emptied at every start, as all of `work`."""
        return self.work / "attached"


@dataclass(frozen=True)
class Environment:
    """What the switches say. Without a voice_url, ElevenLabs must not be used."""

    paths: Paths
    base_url: str
    env_key: str | None
    dry_run: bool
    hidden: bool
    audio_in: Path | None
    audio_out: Path | None
    voice_url: str | None = None

    @property
    def is_trial(self) -> bool:
        """Then it isn't the owner who gives the orders, and the windows of their programs have to be left alone."""
        return self.dry_run or self.base_url != CLAUDE_URL


class SwitchProblem(Exception):
    """A switch has a value that can't be used. The message is ready for the owner."""

    def __init__(self, variable: str, reason: str) -> None:
        super().__init__(f"The setting {variable} isn't usable: {reason}")


def read_environment(env: Mapping[str, str]) -> Environment:
    # A trial copy of the code uses the voice models and the libraries of the Jarvis it was made from.
    program = _full_path(env, "JARVIS_PROGRAM_DIR") or Path(__file__).resolve().parent.parent
    root = _full_path(env, "JARVIS_DATA_DIR") or program
    if root.exists() and not root.is_dir():
        raise SwitchProblem("JARVIS_DATA_DIR", "it has to be a folder, and that is a file.")
    base_url = _web_address(env, "JARVIS_BASE_URL")
    voice_url = _web_address(env, "JARVIS_ELEVENLABS_URL")
    dry_run = _is_on(env, "JARVIS_DRY_RUN")
    return Environment(
        paths=make_paths(program, root, dry_run),
        base_url=base_url or CLAUDE_URL,
        # A key from Windows is a real one, so it never goes to a test server.
        env_key=None if base_url else env.get("ANTHROPIC_API_KEY", "").strip() or None,
        dry_run=dry_run,
        hidden=_is_on(env, "JARVIS_HIDDEN"),
        audio_in=_full_path(env, "JARVIS_AUDIO_IN"),
        audio_out=_full_path(env, "JARVIS_AUDIO_OUT"),
        # A run against a test server never gets to the real ElevenLabs by accident.
        voice_url=voice_url or (None if base_url else VOICE_URL),
    )


def known_folder(name: str) -> Path:
    """Asks Windows where a folder is. OneDrive moves some of the owner's."""
    guid = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(ALL_FOLDERS[name.lower()]).bytes_le)
    found = ctypes.c_void_p()
    ask = ctypes.WinDLL("shell32").SHGetKnownFolderPath
    ask.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
    result = ask(guid, KF_FLAG_DONT_VERIFY, None, ctypes.byref(found))
    try:
        if result != 0 or not found.value:
            raise OSError(f"Windows doesn't know the folder {name}.")
        return Path(ctypes.wstring_at(found.value))
    finally:
        release = ctypes.WinDLL("ole32").CoTaskMemFree
        release.argtypes = [ctypes.c_void_p]
        release(found)


def make_folders(paths: Paths) -> None:
    """Makes Jarvis's own folders. The owner's are only made when they belong to a dry run."""
    own = [paths.root, paths.skills, paths.data, paths.backups, paths.logs, paths.webview, paths.work]
    for name in KNOWN_FOLDERS:
        folder: Path = getattr(paths, name)
        if folder.is_relative_to(paths.root):
            own.append(folder)
    for folder in own:
        folder.mkdir(parents=True, exist_ok=True)


def make_paths(program: Path, root: Path, dry_run: bool) -> Paths:
    data = root / "data"
    if dry_run:
        home = root / "home"
        folders = {name: home / name.capitalize() for name in KNOWN_FOLDERS if name != "home"} | {"home": home}
        folders["startup"] = home / "Startup"
    else:
        folders = {name: known_folder(name) for name in (*KNOWN_FOLDERS, "startup")}
    return Paths(
        program=program,
        models=program / "models",
        python=program / ".venv" / "Scripts" / "python.exe",
        root=root,
        env_file=root / ".env",
        skills=root / "skills",
        data=data,
        settings_file=data / "settings.json",
        memory_file=data / "memory.json",
        reminders_file=data / "reminders.json",
        plans_file=data / "plans.json",
        backups=data / "backups",
        logs=data / "logs",
        pack=data / "modules.pack",
        webview=data / "webview",
        work=data / "work",
        dry_run_log=data / "dry_run.jsonl",
        **folders,
    )


def _full_path(env: Mapping[str, str], variable: str) -> Path | None:
    value = env.get(variable, "").strip()
    if not value:
        return None
    if not Path(value).is_absolute():
        raise SwitchProblem(variable, r"it has to be a full path, such as D:\Jarvis.")
    return Path(os.path.abspath(value))


def _web_address(env: Mapping[str, str], variable: str) -> str | None:
    value = env.get(variable, "").strip().rstrip("/")
    if not value:
        return None
    try:
        parts = urlsplit(value)
        usable = parts.scheme in ("http", "https") and bool(parts.hostname) and (parts.port is None or parts.port > 0)
    except ValueError:
        usable = False
    if not usable:
        raise SwitchProblem(variable, "it has to be an address that starts with http:// or https://.")
    return value


def _is_on(env: Mapping[str, str], variable: str) -> bool:
    value = env.get(variable, "").strip()
    if value not in ("", "0", "1"):
        raise SwitchProblem(variable, "it has to be 1, or not set at all.")
    return value == "1"
