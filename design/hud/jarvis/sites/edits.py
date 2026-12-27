"""Changes to a site as Claude writes them: small replacements in the code of a part, whole new code for a part, lines
of the plan that become different, and parts that somebody has to write anew."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from jarvis.sites.pieces import FENCE, HALF_MARK, KINDS, Piece
from jarvis.sites.plan import SECTIONS, id_of

MARK = re.compile(r"^[ \t]*@@@[ \t]*(edit|write|plan|rewrite|translate|say|show|end)\b[ \t]*([^\n]*)$", re.MULTILINE)
SWAP = re.compile(r"^[ \t]*<{3,}[^\n]*\n(.*?)^[ \t]*={3,}[ \t]*\n(.*?)^[ \t]*>{3,}[^\n]*$", re.MULTILINE | re.DOTALL)
WHOLE_SECTIONS = ("menu", "tries")


@dataclass(frozen=True)
class Edit:
    """In the code of one kind of a part: old gives way to new. Without old, new is all of it."""

    part: str
    kind: str
    new: str
    old: str | None = None


@dataclass(frozen=True)
class Changes:
    """plan: the sections that change, as lines. rewrite: what has to be different in the parts with these ids. say:
    something for the owner. show: parts whose code has to be seen first. translate: the language that all texts get.
    is_whole: the answer was finished."""

    edits: tuple[Edit, ...] = ()
    plan: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    rewrite: Mapping[str, str] = field(default_factory=dict)
    say: str = ""
    show: tuple[str, ...] = ()
    translate: str = ""
    is_whole: bool = False

    @property
    def is_empty(self) -> bool:
        return not (self.edits or self.plan or self.rewrite or self.translate)


def read_changes(text: str, is_whole: bool = True) -> Changes:
    if not is_whole:
        text = HALF_MARK.sub("", text)
    marks = list(MARK.finditer(text))
    edits: list[Edit] = []
    plan: dict[str, tuple[str, ...]] = {}
    rewrite: dict[str, str] = {}
    say = ""
    translate = ""
    show: list[str] = []
    for index, mark in enumerate(marks):
        is_last = index + 1 == len(marks)
        body = text[mark.end() : len(text) if is_last else marks[index + 1].start()].strip("\r\n")
        words = mark[2].split()
        if mark[1] in ("edit", "write") and len(words) >= 2 and words[1].lower() in KINDS:
            part, kind = id_of(words[0]), words[1].lower()
            if mark[1] == "edit":
                edits += [Edit(part, kind, _own(new), _own(old)) for old, new in SWAP.findall(body)]
            elif not is_last or is_whole:
                edits.append(Edit(part, kind, FENCE.sub("", body).strip()))
        elif mark[1] == "plan":
            plan |= _sections(body)
        elif mark[1] == "rewrite":
            rewrite |= _tasks(body)
        elif mark[1] == "say":
            say = " ".join(body.split())
        elif mark[1] == "translate":
            translate = mark[2].strip()
        elif mark[1] == "show":
            show += [id_of(word) for word in re.split(r"[\s,]+", f"{mark[2]} {body}") if word]
    is_whole = bool(marks) and marks[-1][1] == "end"
    return Changes(tuple(edits), plan, rewrite, say, tuple(show), translate, is_whole)


def _own(text: str) -> str:
    return text.rstrip("\n")


def _sections(body: str) -> dict[str, tuple[str, ...]]:
    found: dict[str, list[str]] = {}
    now = ""
    for line in body.split("\n"):
        mark = re.fullmatch(r"\s*@(\w+)\s*", line)
        if mark:
            now = mark[1].lower() if mark[1].lower() in SECTIONS else ""
            if now:
                found[now] = []
        elif now and line.strip():
            found[now].append(line.strip())
    return {name: tuple(lines) for name, lines in found.items()}


def _tasks(body: str) -> dict[str, str]:
    rows = (line.lstrip("-* ").partition("|") for line in body.split("\n"))
    return {id_of(id_): task.strip() for id_, sign, task in rows if sign and id_.strip()}


# ---- putting them in ----


def apply(pieces: Mapping[str, Piece], edits: tuple[Edit, ...]) -> tuple[dict[str, Piece], list[Edit]]:
    """The pieces with these edits, and the edits that didn't fit."""
    made = dict(pieces)
    failed = []
    for edit in edits:
        piece = made.get(edit.part)
        if piece is None:
            failed.append(edit)
            continue
        code = getattr(piece, edit.kind)
        new = edit.new if edit.old is None else swapped(code, edit.old, edit.new)
        if new is None:
            failed.append(edit)
        else:
            made[edit.part] = replace(piece, **{edit.kind: new})
    return made, failed


def swapped(code: str, old: str, new: str) -> str | None:
    """The code with new in the place of old. Differences in spaces and line ends don't matter."""
    if not old.strip():
        return f"{code}\n{new}".strip() if new.strip() else None
    if old in code:
        return code.replace(old, new, 1)
    words = [re.escape(word) for word in old.split()]
    found = re.search(r"\s*".join(words), code)
    return code[: found.start()] + new.strip() + code[found.end() :] if found else None


def merged_plan(text: str, changes: Mapping[str, tuple[str, ...]]) -> str:
    """The plan with these changes. The menu and the tries are replaced. In the others a line with a new name is
    added, one that is known is replaced, "- id" takes one away, and "after ID:" in front of a line says where it
    goes."""
    sections = _sections(text)
    for name, lines in changes.items():
        sections[name] = lines if name in WHOLE_SECTIONS else tuple(_merged(list(sections.get(name, ())), lines))
    return "\n".join(f"@{name}\n" + "\n".join(sections.get(name, ())) for name in SECTIONS if name in sections)


def _merged(old: list[str], new: tuple[str, ...]) -> list[str]:
    for line in new:
        away = re.fullmatch(r"-\s*([\w-]+)", line)
        if away:
            old = [other for other in old if _key(other) != _key(away[1])]
            continue
        after = re.match(r"after\s+([\w-]+)\s*:\s*", line, re.IGNORECASE)
        line = line[after.end() :] if after else line.lstrip("+ ")
        keys = [_key(other) for other in old]
        if _key(line) in keys:
            old[keys.index(_key(line))] = line
        elif after and id_of(after[1]) in keys:
            old.insert(keys.index(id_of(after[1])) + 1, line)
        else:
            old.append(line)
    return old


def _key(line: str) -> str:
    """What a line is about: "job | lamps | …" is about lamps, "hero | home | …" about hero, "lamps: id, …" too."""
    cells = [cell.strip() for cell in line.split("|")]
    if cells[0].lower() == "job" and len(cells) > 1:
        return f"job-{id_of(cells[1])}"
    return id_of(cells[0].partition(":")[0] if len(cells) == 1 or ":" in cells[0] else cells[0])
