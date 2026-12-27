"""Moving, renaming and deleting files and folders. Nothing is replaced, and what is deleted goes to the Recycle Bin.

The owner is asked once for all of them, unless they have just ordered it themselves.
"""

from __future__ import annotations

import ctypes
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict

from jarvis import lines
from jarvis.brain.tool import tool
from jarvis.errors import ToolFailed
from jarvis.pc.base import PcProblem
from jarvis.pc.windows import why_not_recycle
from jarvis.safety.approvals import Block, make_card
from jarvis.safety.files import (
    MANY,
    RENAME_UNKNOWN,
    WRITE_PROFILE,
    Landmarks,
    Target,
    is_inside,
    judge_delete,
    judge_move,
    resolve,
)
from jarvis.safety.levels import ALLOWED, strictest
from jarvis.safety.orders import is_named
from jarvis.tools.paths import (
    check_again,
    count,
    explaining,
    item_line,
    item_rows,
    must_be_folder,
    must_exist,
    not_blocked,
    shown,
    size_text,
)

if TYPE_CHECKING:
    from jarvis.cancel import CancelToken
    from jarvis.tools.registry import Services

MOST_ITEMS = 100
# With more the owner is asked, whatever they have ordered.
MOST_MOVED, MOST_DELETED = 60, 25
MAY_COPY = 0x2


class Move(TypedDict):
    paths: list[str]
    folder: str


class Rename(TypedDict):
    path: str
    new_name: str


@dataclass(frozen=True)
class _Trip:
    """One item on its way into a folder. place is where it will be there."""

    source: Target
    place: Target
    folder: Target


@dataclass(frozen=True)
class _NewName:
    """place is what the new name leads to now: for a change of capitals only, the item itself."""

    source: Target
    place: Target
    name: str


def tools(s: Services) -> list[Any]:
    @tool
    def move_files(moves: list[Move]) -> str:
        """Move files or folders into other folders, which are made if they don't exist. Nothing is ever replaced: if a name is already taken, nothing is moved. Put everything that belongs together in one call, also when it goes into different folders, so that the owner is asked once.

        Args:
            moves: One entry for each folder that something goes into. paths: every file or folder to move there. folder: where they go. Each is a full path, or one that starts with Desktop, Documents, Downloads, Pictures, Music or Videos.
        """
        marks = Landmarks(s.paths)
        _check_number([path for move in moves for path in move["paths"]])
        meant: dict[str, Target] = {}
        trips: list[_Trip] = []
        for move in moves:
            folder = meant[move["folder"]] = resolve(move["folder"], marks)
            for path in move["paths"]:
                source = meant[path] = resolve(path, marks)
                trips.append(_Trip(source, resolve(str(folder.path / source.path.name), marks), folder))
        judged = [judge_move(trip.source, trip.place, marks) for trip in trips]
        ruling = not_blocked(strictest(*judged, MANY if len(trips) > MOST_MOVED else ALLOWED))
        folders = {trip.folder.path: trip.folder for trip in trips}
        for trip in trips:
            must_exist(trip.source)
        for folder in folders.values():
            if folder.exists:
                must_be_folder(folder)
        _check_trips(trips)
        rows, names = item_rows([trip.source.path for trip in trips], marks)
        blocks = []
        for folder in folders.values():
            items = [trip.source.path for trip in trips if trip.folder == folder]
            listed = "\n".join(item_line(item, names[item]) for item in items)
            if len(folders) > 1:
                label = f"To {shown(folder.path, marks)}{'' if folder.exists else ' (new)'}"
            else:
                label = "Items"
                rows.append(("To", shown(folder.path, marks)))
                if not folder.exists:
                    rows.append(("New folder", "This folder will be created."))
            blocks.append(Block(label, "text", listed))
        if WRITE_PROFILE in judged:
            rows.append(("Warning", WRITE_PROFILE.reason))
        only = next(iter(folders))
        if len(folders) > 1:
            question = lines.MOVE_TO_FOLDERS.filled(n=len(trips), m=len(folders))
        else:
            question = (lines.MOVE_SEVERAL if len(trips) > 1 else lines.MOVE_ONE).filled(
                n=len(trips), folder=only.name or str(only)
            )
        s.require(
            ruling,
            lambda level: make_card(
                tool="move_files",
                level=level,
                title=f"Move {count(len(trips), 'item')}?",
                rows=rows,
                blocks=blocks,
                yes="Yes, move them" if len(trips) > 1 else "Yes, move it",
                spoken=question.en,
                spoken_hindi=question.hi,
            ),
        )
        check_again(s, meant)
        for folder in folders:
            with explaining(folder):
                folder.mkdir(parents=True, exist_ok=True)
        _do_all("move", [(trip.source.path, trip.place.path) for trip in trips], s.token)
        moved = Counter(trip.folder.path for trip in trips)
        done = "\n".join(f"Moved {count(number, 'item')} to {folder}." for folder, number in moved.items())
        # To another drive Windows copies, and calls that done even if it couldn't remove the original.
        if left := [trip.source.path for trip in trips if os.path.lexists(trip.source.path)]:
            done += f"\nBut these are still in their old place too, because Windows wouldn't remove them: {_names(left)}."
        return done

    @tool
    def rename_files(renames: list[Rename]) -> str:
        """Give files or folders new names. They stay where they are. Nothing is ever replaced: if a name is already taken, nothing is renamed. Put everything that belongs together in one call, so that the owner is asked once.

        Args:
            renames: One entry for each. path: the full path, or one that starts with Desktop, Documents, Downloads, Pictures, Music or Videos. new_name: the new name with its ending, such as "budget 2027.xlsx", and without a folder.
        """
        marks = Landmarks(s.paths)
        _check_number(renames)
        meant: dict[str, Target] = {}
        changes: list[_NewName] = []
        for rename in renames:
            name = rename["new_name"].strip()
            if re.search(r"[\\/:]", name) or name in ("", ".", ".."):
                raise ToolFailed("new_name must be a name only, without a folder.")
            source = meant[rename["path"]] = resolve(rename["path"], marks)
            changes.append(_NewName(source, resolve(str(source.path.parent / name), marks), name))
        judged = [judge_move(change.source, change.place, marks) for change in changes]
        ruling = not_blocked(strictest(*judged, MANY if len(changes) > MOST_MOVED else ALLOWED))
        for change in changes:
            must_exist(change.source)
        _check_new_names(changes)
        rows, names = item_rows([change.source.path for change in changes], marks)
        if len(changes) == 1:
            only = changes[0]
            title, them = "Rename this?", "it"
            question = lines.RENAME_FOLDER if only.source.is_folder else lines.RENAME_FILE
            rows, blocks = [("From", shown(only.source.path, marks)), ("To", only.name)], []
        else:
            title, them = f"Rename {len(changes)} items?", "them"
            question = lines.RENAME_SEVERAL.filled(n=len(changes))
            renamed = [f"{names[change.source.path]} → {change.name}" for change in changes]
            blocks = [Block("New names", "text", "\n".join(renamed))]
        if WRITE_PROFILE in judged:
            rows.append(("Warning", WRITE_PROFILE.reason))
        if ruling == RENAME_UNKNOWN:
            rows.append(("Warning", ruling.reason))
            question = lines.RENAME_KIND
        s.require(
            ruling,
            lambda level: make_card(
                tool="rename_files",
                level=level,
                title=title,
                rows=rows,
                blocks=blocks,
                yes=f"Yes, rename {them}",
                spoken=question.en,
                spoken_hindi=question.hi,
            ),
        )
        check_again(s, meant)
        paths = [change.source.path for change in changes]
        _do_all("rename", [(path, path.parent / change.name) for path, change in zip(paths, changes)], s.token)
        return "\n".join(f"Renamed {path.name} to {change.name}." for path, change in zip(paths, changes))

    @tool
    def delete_files(paths: list[str]) -> str:
        """Move files or folders to the Recycle Bin, where the owner can get them back. Put everything that belongs together in one call, so that the owner is asked once.

        Args:
            paths: Every file or folder: the full path, or one that starts with Desktop, Documents, Downloads, Pictures, Music or Videos.
        """
        marks = Landmarks(s.paths)
        _check_number(paths)
        meant = {path: resolve(path, marks) for path in paths}
        targets = list(dict.fromkeys(meant.values()))
        judged = [judge_delete(target, marks, is_named=is_named(target.path.name, s.said())) for target in targets]
        ruling = not_blocked(strictest(*judged, MANY if len(targets) > MOST_DELETED else ALLOWED))
        for target in targets:
            must_exist(target)
        for target in targets:
            if reason := why_not_recycle(target.path):
                raise ToolFailed(reason)
        items = [target.path for target in targets]
        rows, names = item_rows(items, marks)
        folders = [target.path for target in targets if target.is_folder]
        if folders:
            rows.append(("Folders", _what_is_in(folders, s.token)))
        if len(items) > 1:
            question = lines.DELETE_SEVERAL.filled(n=len(items))
        else:
            question = lines.DELETE_FOLDER.filled(name=items[0].name) if folders else lines.DELETE_ONE
        s.require(
            ruling,
            lambda level: make_card(
                tool="delete_files",
                level=level,
                title=f"Move {count(len(items), 'item')} to the Recycle Bin?",
                rows=rows,
                blocks=[Block("Items", "text", "\n".join(item_line(item, names[item]) for item in items))],
                yes="Yes, move them" if len(items) > 1 else "Yes, move it",
                spoken=question.en,
                spoken_hindi=question.hi,
            ),
        )
        check_again(s, meant)
        done: list[Path] = []
        for item in sorted(items, key=_innermost_first):
            s.token.check()
            try:
                s.pc.recycle(item)
            except PcProblem as problem:
                if not done:
                    raise
                so_far = f"Moved {len(done)} of {len(items)} items to the Recycle Bin, then stopped"
                raise ToolFailed(f"{so_far}: {problem} Moved: {_names(done)}.") from problem
            done.append(item)
        return f"Moved {count(len(items), 'item')} to the Recycle Bin."

    return [move_files, rename_files, delete_files]


def _check_number(items: list[Any]) -> None:
    if not items:
        raise ToolFailed("There is nothing to do, because no file or folder was given.")
    if len(items) > MOST_ITEMS:
        raise ToolFailed(f"That is too much at once. Give at most {MOST_ITEMS} items in a call.")


def _check_trips(trips: list[_Trip]) -> None:
    """Finds what would go wrong half-way, before the owner is asked and before anything has moved."""
    if any(trip.source.is_folder and is_inside(trip.folder.path, trip.source.path) for trip in trips):
        raise ToolFailed("A folder can't be moved into itself.")
    for trip in trips:
        if trip.source.is_folder and trip.source.path.drive.lower() != trip.folder.path.drive.lower():
            what = f"{trip.source.path.name} is a folder, and only files can be moved to another drive"
            raise ToolFailed(f"Nothing was moved, because {what}. Move the files in it instead.")
    leaving = [trip.source.path for trip in trips if trip.source.is_folder]
    for trip in trips:
        if any(is_inside(trip.folder.path, path) for path in leaving):
            raise ToolFailed(f"Nothing was moved, because {trip.folder.path} would be moved away in the same call.")
    if twice := _more_than_once([trip.source.path for trip in trips]):
        raise ToolFailed(f"Nothing was moved, because it was given more than once: {_names(twice)}.")
    if twice := _more_than_once([trip.place.path for trip in trips]):
        folder = twice[0].parent
        names = _names([path for path in twice if path.parent == folder])
        raise ToolFailed(f"Nothing was moved, because several items that go into {folder} are called {names}.")
    taken: dict[Path, list[Path]] = {}
    for trip in trips:
        if trip.place.exists:
            taken.setdefault(trip.folder.path, []).append(trip.source.path)
    if taken:
        having = "; ".join(f"{folder} already has: {_names(items)}" for folder, items in taken.items())
        raise ToolFailed(f"Nothing was moved, because {having}.")


def _check_new_names(changes: list[_NewName]) -> None:
    if twice := _more_than_once([change.source.path for change in changes]):
        raise ToolFailed(f"Nothing was renamed, because it was given more than once: {_names(twice)}.")
    if twice := _more_than_once([change.place.path for change in changes]):
        names = _names(twice)
        raise ToolFailed(f"Nothing was renamed, because more than one of the items would be called {names}.")
    # Windows takes a.txt and A.txt for the same name, so this may only be about capitals.
    taken = [change.name for change in changes if change.place.exists and change.place.path != change.source.path]
    if taken:
        raise ToolFailed(f"Nothing was renamed, because these names are already taken: {', '.join(taken)}.")


def _more_than_once(paths: list[Path]) -> list[Path]:
    return [path for path, number in Counter(paths).items() if number > 1]


def _names(paths: list[Path]) -> str:
    return ", ".join(path.name for path in paths)


def _innermost_first(path: Path) -> int:
    """For sorting: what lies inside another item has its turn while that one is still in its place."""
    return -len(path.parts)


def _do_all(verb: str, steps: list[tuple[Path, Path]], token: CancelToken) -> None:
    """Moves or renames all of them, and says how far it got when Windows refuses one."""
    done: list[Path] = []
    past = f"{verb}d".capitalize()
    for source, place in sorted(steps, key=lambda step: _innermost_first(step[0])):
        token.check()
        try:
            _move(source, place)
        except OSError as error:
            so_far = f" {past}: {_names(done)}." if done else ""
            raise ToolFailed(
                f"{past} {len(done)} of {len(steps)} items, then stopped: "
                f"Windows wouldn't {verb} {source.name}.{so_far}"
            ) from error
        done.append(source)


def _move(source: Path, place: Path) -> None:
    """Moves or renames, also to another drive. Windows refuses when the new name is taken."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    if not kernel.MoveFileExW(ctypes.c_wchar_p(str(source)), ctypes.c_wchar_p(str(place)), MAY_COPY):
        raise ctypes.WinError(ctypes.get_last_error())


def _what_is_in(folders: list[Path], token: CancelToken) -> str:
    files = size = 0
    for top in folders:
        for folder, _, names in os.walk(top):
            token.check()
            for name in names:
                files += 1
                try:
                    size += os.lstat(os.path.join(folder, name)).st_size
                except OSError:
                    continue
    return f"{count(files, 'file')}, {size_text(size)}"
