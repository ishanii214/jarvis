"""Which file a path means, and what may be done with it.

Decisions look only at the place, the name and the kind of a file, never at reasons the model gives.
"""

from __future__ import annotations

import os
import re
from bisect import bisect_left
from dataclasses import dataclass
from fnmatch import translate
from functools import cached_property, lru_cache
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import unquote

from jarvis.paths import KNOWN_FOLDERS, SYSTEM_FOLDERS, known_folder
from jarvis.safety.levels import ALLOWED, Level, Ruling, strictest

if TYPE_CHECKING:
    from jarvis.paths import Paths

SECRET_NAMES = (
    ".env",
    ".env.*",
    "*.env",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    "*.ppk",
    "*.pem",
    "*.key",
    "*.pfx",
    "*.p12",
    "*.kdbx",
    ".netrc",
    "_netrc",
    ".git-credentials",
    ".npmrc",
    ".pypirc",
    "*credentials.json",
    "client_secret*.json",
    "ntuser.dat*",
    "usrclass.dat*",
)
SECRET_NAME = re.compile("|".join(translate(pattern) for pattern in SECRET_NAMES))
SECRET_FOLDERS = {".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", "gcloud"}
SECRET_PLACES = (
    r"appdata\local\google\chrome",
    r"appdata\local\microsoft\edge",
    r"appdata\local\bravesoftware",
    r"appdata\local\vivaldi",
    r"appdata\local\chromium",
    r"appdata\local\microsoft\credentials",
    r"appdata\local\microsoft\vault",
    r"appdata\roaming\mozilla",
    r"appdata\roaming\opera software",
    r"appdata\roaming\microsoft\credentials",
    r"appdata\roaming\microsoft\crypto",
    r"appdata\roaming\microsoft\protect",
    r"appdata\roaming\microsoft\vault",
    r"appdata\roaming\microsoft\systemcertificates",
)
STARTUP = r"start menu\programs\startup"
LONGEST_PLAIN_PATH = 259
STREAM = re.compile(r":[^\\]*")
PASSWORD_WORDS = (
    "password",
    "passwd",
    "passcode",
    "credential",
    "recoverykey",
    "recoverycode",
    "seedphrase",
)
# Without .xml: a browser runs the scripts in it, and can get to it from any page.
PLAIN_TEXT = frozenset(".txt .md .csv .tsv .log .json .yaml .yml .toml .srt .vtt .tex .rst".split())
SAFE_TO_OPEN = PLAIN_TEXT | frozenset(
    ".rtf .pdf .docx .xlsx .pptx .odt .ods .odp .epub .zip "
    ".png .jpg .jpeg .gif .bmp .webp .tif .tiff .heic "
    ".mp3 .wav .flac .m4a .aac .ogg .opus .wma "
    ".mp4 .mkv .mov .avi .webm .wmv .m4v".split()
)
WEB_PAGES = frozenset((".html", ".htm"))
# In Documents. PowerShell runs what is in them whenever it starts.
RUN_BY_THEMSELVES = {"powershell", "windowspowershell"}
PARTS_OF_PAGES = WEB_PAGES | {".css"}

SECRET = Ruling(Level.BLOCK, "Jarvis never touches passwords, keys or browser data.")
PROTECTED = Ruling(Level.BLOCK, "That folder belongs to Windows, to a program or to Jarvis itself.")
READ_ELSEWHERE = Ruling(Level.ASK, "This file is outside your own folders.", "read")
READ_PASSWORDS = Ruling(Level.ASK, "The name of this file suggests that it holds passwords.")
OPEN_PAGE = Ruling(Level.ASK, "Jarvis didn't make this web page. A web page can run scripts in your browser.", "open")
OPEN_UNKNOWN = Ruling(Level.ASK, "This kind of file can run a program, or isn't one Jarvis knows.")
WRITE_ELSEWHERE = Ruling(Level.ASK, "This is outside your own folders.", "write")
WRITE_REPLACES = Ruling(Level.ASK, "This replaces a file you already have.", "write")
WRITE_UNKNOWN = Ruling(Level.ASK, "This kind of file can be run as a program, or isn't one Jarvis knows.", "write")
WRITE_PAGE = Ruling(
    Level.ASK, "This is a web page or a part of one. A web page can run scripts in your browser.", "write"
)
WRITE_LOOSE_PAGE = Ruling(
    Level.ASK, "This web page can also run scripts from other files, which you don't see here.", "write"
)
WRITE_PROFILE = Ruling(Level.ASK, "PowerShell runs what is in this folder by itself, whenever it starts.")
MOVE = Ruling(Level.ASK, "This moves or renames something you have.", "move")
MANY = Ruling(Level.ASK, "These are many at once.")
RENAME_UNKNOWN = Ruling(Level.ASK, "The new name turns this into a kind of file that Jarvis doesn't know as safe.")
DELETE_FILE = Ruling(Level.ASK, "This deletes a file.", "delete")
DELETE_FOLDER = Ruling(Level.ASK, "This deletes a folder with everything in it.")


class PathRefused(Exception):
    """The text can't be used as a path. The message works for the model and the owner."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"That path can't be used: {reason}.")


@dataclass(frozen=True)
class Target:
    """The file or folder a path really means, after links and short names."""

    path: Path
    exists: bool
    is_folder: bool
    at_home: bool


class Landmarks:
    """The folders that the rules go by, where they really are.

    Every rule also takes plain Paths and then looks them up itself. A call that judges many items makes Landmarks
    first, so that Windows is asked about the same folders only once. Folders can move, so these are never kept for
    later: a tool makes new ones for every call, and again once the owner has answered.
    """

    def __init__(self, paths: Paths) -> None:
        self.paths = paths

    @cached_property
    def home(self) -> Path:
        return _real(self.paths.home)

    @cached_property
    def own(self) -> list[Path]:
        """The home folder and the six in it that Windows knows, some of which OneDrive may have moved."""
        return [_real(getattr(self.paths, name)) for name in KNOWN_FOLDERS]

    @cached_property
    def root(self) -> Path:
        return _real(self.paths.root)

    @cached_property
    def jarvis(self) -> list[Path]:
        return [_real(self.paths.program), self.root]

    @cached_property
    def is_dry_run(self) -> bool:
        """A trial run keeps a home folder of its own inside Jarvis's."""
        return is_inside(self.home, self.root)

    @cached_property
    def attached(self) -> Path:
        return _real(self.paths.attached)

    @cached_property
    def browser(self) -> Path:
        """Where the browser in Jarvis's own window keeps its data."""
        return _real(self.paths.webview)

    @cached_property
    def system(self) -> list[Path]:
        return [known_folder(name) for name in SYSTEM_FOLDERS]

    @cached_property
    def registry(self) -> Path:
        return known_folder("windows") / "System32" / "config"

    @cached_property
    def secret(self) -> list[Path]:
        """The secret places that aren't recognised by a name wherever they are."""
        return [*(self.home / place for place in SECRET_PLACES), self.registry, self.browser]

    @cached_property
    def fixed(self) -> list[Path]:
        """Those that have to stay where they are."""
        return [
            *self.own,
            self.home / "AppData",
            *self.secret,
            self.home / r"AppData\Roaming\Microsoft\Windows" / STARTUP,
            known_folder("program data") / r"Microsoft\Windows" / STARTUP,
            *self.jarvis,
            *self.system,
        ]


def resolve(text: str, p: Paths | Landmarks) -> Target:
    # The text is checked before anything touches the disk: just asking Windows about \\server\share
    # sends the owner's sign-in details to that server.
    path = _check_text(_tidy(text))
    marks = landmarks(p)
    found = real_path(_make_absolute(path, marks.paths))
    if not re.match(r"[A-Za-z]:\\", found):
        raise PathRefused("it leads to the network or to a device")
    _check_characters(found)
    if len(found) > LONGEST_PLAIN_PATH:
        raise PathRefused(f"it is longer than {LONGEST_PLAIN_PATH} characters, and such files can only be reached in File Explorer")
    target, is_folder = Path(found), os.path.isdir(found)
    return Target(target, os.path.lexists(found), is_folder, is_at_home(target, is_folder, marks))


def landmarks(p: Paths | Landmarks) -> Landmarks:
    return p if isinstance(p, Landmarks) else Landmarks(p)


def real_path(path: str) -> str:
    """Where a full path leads, after links and short names."""
    if len(path) > LONGEST_PLAIN_PATH:
        return _real_long_path(path)
    return _plain_form(os.path.realpath(path))


def long_form(path: str) -> str:
    """A full path, so that Windows reads it to its end. Of a longer one it would only say that it isn't there."""
    if len(path) <= LONGEST_PLAIN_PATH:
        return path
    if path.startswith(("\\\\?\\", "\\\\.\\")):
        return f"\\\\?\\{path[4:]}"
    return f"\\\\?\\UNC{path[1:]}" if path.startswith("\\\\") else f"\\\\?\\{path}"


def without_streams(path: str) -> str:
    """notes.txt::$DATA and notes.txt:more both belong to notes.txt."""
    drive, rest = os.path.splitdrive(path)
    return drive + STREAM.sub("", rest)


def path_in_address(rest: str) -> str:
    """What follows "file:" as a path: ///C:/x is C:\\x, //server/share is \\\\server\\share, and ///x is \\x."""
    path = unquote(rest).replace("/", "\\")
    before_drive = re.match(r"\\*(?:localhost\\+)?(?=[A-Za-z]:)", path, re.IGNORECASE)
    if before_drive:
        return path[before_drive.end() :]
    return path[2:] if path.startswith("\\\\\\") else path


def ending(path: Path) -> str:
    """The part of a name that says what kind of file it is, in lower case and with its dot."""
    _, dot, kind = path.name.rpartition(".")
    return f"{dot}{kind}".lower() if dot else ""


def is_inside(path: Path, folder: Path) -> bool:
    """Compares whole names, so that C:\\Jarvis2 is not inside C:\\Jarvis."""
    return _names(path)[: len(_names(folder))] == _names(folder)


def is_at_home(path: Path, is_folder: bool, marks: Landmarks) -> bool:
    if is_inside(path, marks.home / "AppData"):
        return False
    around = [folder for folder in marks.own if is_inside(path, folder)]
    for folder in around:
        below = _names(path)[len(_names(folder)) :]
        if any(name.startswith(".") for name in (below if is_folder else below[:-1])):
            return False
    return bool(around)


def is_attached(t: Target, marks: Landmarks) -> bool:
    """Whether it is a file that the owner has attached to a message. Then they have handed it to Jarvis themselves."""
    return t.exists and not t.is_folder and is_inside(t.path, marks.attached)


def is_secret(path: Path, marks: Landmarks) -> bool:
    return is_secret_by_name(_names(path)) or is_inside(path, marks.registry) or is_inside(path, marks.browser)


def holds_secret(folder: Path, marks: Landmarks) -> bool:
    """Whether a secret place would go along with this folder, to where nobody knows it for one."""
    return any(is_inside(place, folder) for place in marks.secret)


def suggests_passwords(name: str) -> bool:
    plain_name = re.sub(r"[\W_]", "", name.lower())
    return any(word in plain_name for word in PASSWORD_WORDS)


def is_secret_by_name(names: tuple[str, ...]) -> bool:
    """names are the parts of a path in small letters."""
    if not names:
        return False
    # Asked for every word of a long text, so it doesn't go through the places when AppData isn't in it.
    return (
        bool(SECRET_NAME.match(names[-1]))
        or not SECRET_FOLDERS.isdisjoint(names)
        or ("appdata" in names and any(_has_in_a_row(names, place) for place in SECRET_PLACES))
    )


def judge_list(t: Target, p: Paths | Landmarks) -> Ruling:
    return SECRET if is_secret(t.path, landmarks(p)) else ALLOWED


def judge_read(t: Target, p: Paths | Landmarks) -> Ruling:
    marks = landmarks(p)
    if is_secret(t.path, marks):
        return SECRET
    return strictest(
        READ_PASSWORDS if suggests_passwords(t.path.name) else ALLOWED,
        ALLOWED if t.at_home or is_attached(t, marks) else READ_ELSEWHERE,
    )


def judge_open(t: Target, p: Paths | Landmarks, *, is_own: bool = False) -> Ruling:
    """is_own: Jarvis wrote all that is in it, and if it is a web page, nothing else can run in it."""
    if is_secret(t.path, landmarks(p)):
        return SECRET
    kind = ending(t.path)
    if t.is_folder or kind in SAFE_TO_OPEN:
        return ALLOWED
    if kind in WEB_PAGES:
        return ALLOWED if is_own else OPEN_PAGE
    return OPEN_UNKNOWN


def judge_write(
    t: Target,
    p: Paths | Landmarks,
    *,
    adds: bool = False,
    is_own: bool = False,
    is_loose: bool = False,
    is_document: bool = False,
) -> Ruling:
    """adds: what is in the file stays there. is_own: Jarvis wrote all that is in it.
    is_loose: a web page that can run what is in other files. is_document: Jarvis puts the file together itself, out of
    parts that can't run.
    """
    if ending(t.path) in PARTS_OF_PAGES:
        # Whatever goes into a page has to be wanted, also into one of Jarvis's own, because judge_open() relies on that.
        return strictest(
            _judge_change(t.path, landmarks(p)),
            WRITE_LOOSE_PAGE if is_loose else ALLOWED,
            ALLOWED if t.at_home else WRITE_ELSEWHERE,
            WRITE_PAGE,
        )
    return strictest(
        _judge_change(t.path, landmarks(p)),
        ALLOWED if RUN_BY_THEMSELVES.isdisjoint(_names(t.path)[:-1]) else WRITE_PROFILE,
        ALLOWED if is_document or ending(t.path) in PLAIN_TEXT else WRITE_UNKNOWN,
        WRITE_REPLACES if t.exists and not (adds or is_own) else ALLOWED,
        ALLOWED if t.at_home else WRITE_ELSEWHERE,
    )


def judge_make(t: Target, p: Paths | Landmarks) -> Ruling:
    """Judges making a new video, sound or picture. Nothing in such a file can run."""
    return strictest(_judge_change(t.path, landmarks(p)), ALLOWED if t.at_home else WRITE_ELSEWHERE)


def judge_move(source: Target, destination: Target, p: Paths | Landmarks) -> Ruling:
    """Judges moving and renaming. The destination is the item's own new path, not the folder it goes into."""
    marks = landmarks(p)
    new_kind = ending(destination.path)
    changes_kind = not source.is_folder and not destination.is_folder and new_kind != ending(source.path)
    return strictest(
        ALLOWED if is_attached(source, marks) else _judge_change(source.path, marks),
        _judge_change(destination.path, marks),
        PROTECTED if _is_fixed(source.path, marks) else ALLOWED,
        RENAME_UNKNOWN if changes_kind and new_kind not in SAFE_TO_OPEN else ALLOWED,
        ALLOWED if RUN_BY_THEMSELVES.isdisjoint(_names(destination.path)) else WRITE_PROFILE,
        MOVE,
    )


def judge_delete(t: Target, p: Paths | Landmarks, *, is_named: bool = False) -> Ruling:
    """is_named: the owner has called this folder by its name."""
    marks = landmarks(p)
    return strictest(
        _judge_change(t.path, marks),
        PROTECTED if _is_fixed(t.path, marks) else ALLOWED,
        DELETE_FOLDER if t.is_folder and not is_named else DELETE_FILE,
    )


def _tidy(text: str) -> str:
    path = text.strip()
    if len(path) >= 2 and path[0] == path[-1] == '"':
        path = path[1:-1]
    return path.replace("/", "\\")


def _check_text(path: str) -> str:
    if not path:
        raise PathRefused("it is empty")
    if path.startswith("\\"):
        raise PathRefused("it leads to the network or to a device, or doesn't say which drive it is on")
    if re.match(r"[A-Za-z]:(?!\\)", path):
        raise PathRefused("after the drive letter there has to be :\\")
    _check_characters(path)
    return path


def _check_characters(path: str) -> None:
    below_drive = path[3:] if re.match(r"[A-Za-z]:\\", path) else path
    if ":" in below_drive:
        raise PathRefused("it has a colon in it")
    if re.search(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]", below_drive):
        raise PathRefused("it has characters in it that can't be seen")
    if re.search(r'[<>"|?*]', below_drive):
        raise PathRefused('it has one of the characters < > " | ? * in it')
    for part in below_drive.split("\\"):
        if part not in ("", ".", "..") and os.path.isreserved(part):
            raise PathRefused("Windows keeps that name for itself, or it ends in a dot or a space")


def _make_absolute(path: str, paths: Paths) -> str:
    if re.match(r"[A-Za-z]:\\", path):
        return path
    first, _, rest = path.partition("\\")
    if first == "~":
        start = paths.home
    elif first.lower() in KNOWN_FOLDERS and first.lower() != "home":
        start = getattr(paths, first.lower())
    else:
        start, rest = paths.home, path
    # join() forgets the folder in front of anything that begins with a backslash, and with two it would be a server.
    return os.path.join(start, rest.lstrip("\\"))


def _real_long_path(path: str) -> str:
    """Only what is there can have links in it. realpath() looks for that from the end, name by name, and a text that is
    no path at all can have thousands of them."""
    drive, root, rest = os.path.splitroot(os.path.abspath(path))
    names = rest.split("\\")

    def start(count: int) -> str:
        return long_form(drive + root + "\\".join(names[:count]))

    there = bisect_left(range(len(names) + 1), True, lo=1, key=lambda count: not os.path.lexists(start(count))) - 1
    found = _plain_form(os.path.realpath(start(there)))
    return os.path.normpath("\\".join([found, *names[there:]]))


def _plain_form(path: str) -> str:
    if path.startswith("\\\\?\\UNC\\"):
        return f"\\{path[7:]}"
    return path[4:] if re.match(r"\\\\\?\\[A-Za-z]:\\", path) else path


@lru_cache(maxsize=1024)
def _names(path: Path) -> tuple[str, ...]:
    return tuple(os.path.normcase(part) for part in path.parts)


def _real(path: Path) -> Path:
    return Path(os.path.realpath(path))


def _judge_change(path: Path, marks: Landmarks) -> Ruling:
    if is_secret(path, marks):
        return SECRET
    if _has_in_a_row(_names(path), STARTUP) or any(is_inside(path, folder) for folder in marks.system):
        return PROTECTED
    for folder in marks.jarvis:
        # A dry run keeps a home folder inside Jarvis's own, and that one may be changed.
        in_dry_home = is_inside(marks.home, folder) and is_inside(path, marks.home)
        if is_inside(path, folder) and not in_dry_home:
            return PROTECTED
    return ALLOWED


def _is_fixed(path: Path, marks: Landmarks) -> bool:
    """Whether this is a folder that has to stay, or holds one."""
    return len(path.parts) == 1 or any(is_inside(folder, path) for folder in marks.fixed)


def _has_in_a_row(names: tuple[str, ...], place: str) -> bool:
    return f"\\{place}\\" in f"\\{'\\'.join(names)}\\"
