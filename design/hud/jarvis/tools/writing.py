"""Writing text files. What was in a file before is always kept as a backup."""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from jarvis import store
from jarvis.brain.tool import tool
from jarvis.errors import ToolFailed
from jarvis.lines import ADD_TO_FILE, ADD_TO_PAGE, CREATE_FILE, CREATE_PAGE, CREATE_SCRIPT, REPLACE_FILE
from jarvis.safety.approvals import Block, changed_lines, make_card
from jarvis.safety.files import PARTS_OF_PAGES, WEB_PAGES, WRITE_PROFILE, WRITE_UNKNOWN, ending, judge_write, resolve
from jarvis.tools.paths import check_again, explaining, must_be_file, not_blocked, shown
from jarvis.tools.reading import NOT_TEXT, read_plain

if TYPE_CHECKING:
    from jarvis.safety.approvals import Card
    from jarvis.safety.files import Target
    from jarvis.safety.levels import Level, Ruling
    from jarvis.tools.registry import Services

MOST_CHANGED_LINES = 200
LINES_AROUND = 2
# What Python puts in the place of bytes that mean nothing.
UNREADABLE = "\ufffd"
MOST_PAGES = 500

# How the pages begin that Jarvis makes. Behind this, a browser runs only what the page says itself and what comes from
# the internet, and nothing out of other files on the PC: Jarvis may write text files without asking, so the owner may
# never have seen what is in them.
PAGE_START = (
    "<!doctype html>\n"
    '<meta charset="utf-8">\n'
    '<meta http-equiv="Content-Security-Policy" content="'
    "script-src 'unsafe-inline' 'unsafe-eval' https: blob: data:; "
    "frame-src https: blob: data:; object-src 'none'; base-uri 'none'\">\n"
)
DOCTYPE = re.compile(r"\A\s*<!doctype[^>]*>\s*", re.IGNORECASE)
# What wouldn't work behind it.
NEEDS_FILES = re.compile(
    r"<(?:(?:script|i?frame)\b[^>]*?\ssrc\s*=(?!\s*[\"']?(?:https|blob|data):)|(?:embed|object)\b)", re.IGNORECASE
)


class OwnFiles:
    """The files whose whole content Jarvis has written since it started. Replacing one loses nothing of the owner's.

    pages_file: where web pages are kept beyond that, so that Jarvis may open them after its next start, too.
    """

    def __init__(self, pages_file: Path | None = None) -> None:
        self._pages_file = pages_file
        self._pages = store.read_json(pages_file, _parse_pages, {}).value if pages_file else {}
        self._written = {place: bytes.fromhex(digest) for place, digest in self._pages.items()}

    def note(self, path: Path, data: bytes) -> None:
        place, digest = os.path.normcase(path), hashlib.sha256(data)
        self._written[place] = digest.digest()
        if self._pages_file and ending(path) in WEB_PAGES:
            self._pages.pop(place, None)
            self._pages[place] = digest.hexdigest()
            self._pages = dict(list(self._pages.items())[-MOST_PAGES:])
            # If this doesn't work, Jarvis asks again after its next start.
            with contextlib.suppress(store.SaveError):
                store.write_json(self._pages_file, {"format": 1, "pages": self._pages})

    def has(self, path: Path) -> bool:
        """Whether nobody has changed the file since."""
        written = self._written.get(os.path.normcase(path))
        if not written:
            return False
        try:
            with open(path, "rb") as file:
                return hashlib.file_digest(file, "sha256").digest() == written
        except OSError:
            return False

    def may_open(self, page: Path) -> bool:
        """Whether every word in this page comes from Jarvis, and nothing but those words can run in it."""
        return self.has(page) and _begins_right(page)


def renew_page(s: Services, page: Path) -> None:
    """Gives a page that Jarvis made before version 1.3 the beginning that its pages have now, if the page can work with
    it. Without it, the owner may be asked before the page is opened."""
    if ending(page) not in WEB_PAGES or not s.own_files.has(page) or _begins_right(page):
        return
    with contextlib.suppress(OSError, UnicodeError, ToolFailed, store.SaveError):
        text = page.read_text(encoding="utf-8", newline="")
        if not NEEDS_FILES.search(text):
            _keep_old_version(s, page)
            data = _with_start(text).encode()
            store.write_bytes(page, data)
            s.own_files.note(page, data)


def tools(s: Services) -> list[Any]:
    @tool
    def write_file(path: str, text: str, mode: Literal["new", "append", "replace"] = "new") -> str:
        """Create a plain text file, making its folder if needed, or change one that is there. Before a file is changed, the old version is kept as a backup.

        Args:
            path: The full path, or one that starts with Desktop, Documents, Downloads, Pictures, Music or Videos.
            text: Everything the file should contain, or with append only what is to be added. A web page can't run scripts from other files on the PC, so put them into the page itself.
            mode: new creates a file, and does nothing if there already is one. append adds the text on a new line at the end. replace puts the text in the place of everything that is in the file, so use it for a change in the middle too.
        """
        target = resolve(path, s.paths)
        is_own = s.own_files.has(target.path)
        adds = mode == "append"
        ruling = not_blocked(judge_write(target, s.paths, adds=adds, is_own=is_own))
        must_be_file(target)
        if target.exists and mode == "new":
            raise ToolFailed(_already_there(target.path))
        # Half a surrogate pair can't be saved in any encoding.
        text = text.encode("utf-8", "replace").decode()
        is_page, is_loose = ending(target.path) in WEB_PAGES, False
        if is_page:
            text, is_loose = _as_page(target, text, adds, is_own)
            ruling = judge_write(target, s.paths, adds=adds, is_own=is_own, is_loose=is_loose)
        if target.exists and adds:
            # Whether that can be done has to be clear before the owner is asked.
            with explaining(target.path):
                _with_added(target.path, text)
        s.require(ruling, lambda level: _card(s, level, ruling, target, text, adds))
        check_again(s, {path: target})
        if not target.exists:
            _write_new(target.path, text.encode())
            s.own_files.note(target.path, text.encode())
            return f"Created {target.path} ({len(text)} characters)."
        # Somebody may have changed it while the card was open.
        is_own = is_own and s.own_files.has(target.path)
        backup = _keep_old_version(s, target.path)
        with explaining(target.path):
            data = _with_added(target.path, text) if adds else text.encode()
        store.write_bytes(target.path, data)
        # When a file of the owner's was replaced, most of its words may still be theirs, so it doesn't become Jarvis's.
        # Whatever goes into a web page has to be wanted anyway, and then the page may be opened, too.
        if is_own or (is_page and not adds and not is_loose):
            s.own_files.note(target.path, data)
        done = f"Added {len(text)} characters to" if adds else "Replaced"
        return f"{done} {target.path}. The old version is kept at {backup}."

    return [write_file]


def _parse_pages(value: Any) -> dict[str, str]:
    pages = value.get("pages") if isinstance(value, dict) and value.get("format") == 1 else None
    if not isinstance(pages, dict) or not all(re.fullmatch("[0-9a-f]{64}", str(digest)) for digest in pages.values()):
        raise ValueError("not a list of pages")
    return pages


def _as_page(page: Target, text: str, adds: bool, is_own: bool) -> tuple[str, bool]:
    """What goes into the page, and whether the page can then run scripts from other files."""
    begins_right = not page.exists or _begins_right(page.path)
    if page.exists and adds:
        return text, not begins_right
    # One of the owner's pages may need its other files, and then it has to stay as it is.
    if begins_right or (is_own and not NEEDS_FILES.search(text)):
        text = _with_start(text)
    return text, not text.startswith(PAGE_START)


def _with_start(text: str) -> str:
    # What Claude has read and gives back has it already.
    return text if text.startswith(PAGE_START) else PAGE_START + DOCTYPE.sub("", text)


def _begins_right(page: Path) -> bool:
    start = PAGE_START.encode()
    try:
        with open(page, "rb") as file:
            return file.read(len(start)) == start
    except OSError:
        return False


def _with_added(path: Path, text: str) -> bytes:
    """What the file holds, and the text on a new line behind it.

    What is there stays as it is, byte for byte, unless the text has letters that the file's encoding doesn't know.
    """
    data, old, encoding = read_plain(path)
    if old and not old.endswith(("\n", "\r")):
        line_end = re.search(r"\r\n|\n|\r", old)
        text = (line_end[0] if line_end else "\n") + text
    try:
        return data + text.encode(encoding)
    except UnicodeEncodeError:
        if UNREADABLE in old:
            # Not everything would survive the change to another encoding.
            raise ToolFailed(NOT_TEXT) from None
        return (old + text).encode("utf-8", "replace")


def _card(s: Services, level: Level, ruling: Ruling, target: Target, text: str, adds: bool) -> Card:
    is_script = ruling in (WRITE_UNKNOWN, WRITE_PROFILE)
    is_page = ending(target.path) in PARTS_OF_PAGES
    thing = "web page" if ending(target.path) in WEB_PAGES else "script" if is_script else "file"
    rows = [("File", shown(target.path, s.paths))]
    blocks = []
    if not target.exists:
        question = CREATE_PAGE if is_page and target.at_home else CREATE_FILE
        title, yes, label = f"Create this {thing}?", "Yes, create it", "Contents"
    elif adds:
        question = ADD_TO_PAGE if is_page and target.at_home else ADD_TO_FILE
        title, yes, label = f"Add to this {thing}?", "Yes, add it", "What is added"
    else:
        title, yes, label, question = "Replace this file?", "Yes, replace it", "New contents", REPLACE_FILE
        if changes := _changes(target.path, text):
            blocks.append(Block("What changes", "diff", changes))
    if not target.exists or adds or is_script or is_page or not target.at_home:
        rows.append(("Why you're asked", ruling.reason))
    if target.exists:
        rows.append(("Backup", f"The old version is kept in {shown(s.paths.backups, s.paths)}."))
    if is_script:
        question = CREATE_SCRIPT
    blocks.append(Block(label, "code" if is_script or is_page else "text", text))
    return make_card(
        tool="write_file",
        level=level,
        title=title,
        rows=rows,
        blocks=blocks,
        yes=yes,
        spoken=question.en,
        spoken_hindi=question.hi,
    )


def _changes(path: Path, text: str) -> str:
    """The lines that are different, or nothing if they are too many to be of help, or the old ones can't be read."""
    try:
        old, new = read_plain(path)[1].splitlines(), text.splitlines()
    except (ToolFailed, OSError):
        return ""
    # A quick look first, because comparing two long and quite different texts takes long.
    before, after = Counter(old), Counter(new)
    if (before - after).total() + (after - before).total() > MOST_CHANGED_LINES:
        return ""
    lines = changed_lines(old, new, LINES_AROUND)
    changed = sum(line.startswith(("+", "-")) for line in lines)
    return "\n".join(lines) if changed <= MOST_CHANGED_LINES else ""


def _already_there(path: Path) -> str:
    return (
        f"{path} already exists, so nothing was written. "
        "Use append to add to it, replace to change it, or another name."
    )


def _keep_old_version(s: Services, path: Path) -> Path:
    backup = store.unused(s.paths.backups / f"{datetime.now():%Y%m%d-%H%M%S}-{path.name}")
    try:
        shutil.copy2(path, backup)
    except OSError as error:
        raise ToolFailed(
            f"Nothing was written, because the old version of {path} couldn't be kept as a backup."
        ) from error
    return backup


def _write_new(path: Path, data: bytes) -> None:
    with explaining(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            file = open(path, "xb")
        except FileExistsError:
            raise ToolFailed(_already_there(path)) from None
        try:
            with file:
                file.write(data)
        except OSError:
            path.unlink(missing_ok=True)
            raise
