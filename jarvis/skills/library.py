"""The saved skills. Each is a folder with a description, the code and its tests."""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import shutil
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, get_args

from jarvis import store
from jarvis.errors import ToolFailed
from jarvis.store import SaveError

if TYPE_CHECKING:
    from pathlib import Path

    from jarvis.skills.agents import Plan

InputType = Literal["string", "integer", "number", "boolean"]

SKILL_NAME = re.compile(r"[a-z][a-z0-9_]{2,39}")
INPUT_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
LONGEST_NAME = 40


@dataclass(frozen=True)
class SkillInput:
    name: str
    type: InputType
    description: str


@dataclass(frozen=True)
class Skill:
    """A skill as it was on the disk. The code is read once, so what is hashed and shown is what runs."""

    name: str
    summary: str
    inputs: tuple[SkillInput, ...]
    files: str
    network: str
    apps: str
    created: str
    approved_hash: str
    always_allow: bool
    code: bytes

    def hash(self) -> str:
        return hashlib.sha256(self.code).hexdigest()


class Library:
    """Reads the disk every time, so that a skill is there as soon as its folder is."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def all(self) -> list[Skill]:
        return [skill for skill in map(_read, self._folders()) if skill]

    def damaged(self) -> list[str]:
        return [folder.name for folder in self._folders() if not _read(folder)]

    def get(self, name: str) -> Skill | None:
        return next((skill for skill in self.all() if skill.name == name), None)

    def save(self, plan: Plan, code: str, tests: str) -> Skill:
        """Keeps a skill whose code the owner has seen and approved."""
        name = self.free_name(plan.name)
        skill = Skill(
            name=name,
            summary=plan.summary,
            inputs=plan.inputs,
            files=plan.files,
            network=plan.network,
            apps=plan.apps,
            created=datetime.now().isoformat(timespec="seconds"),
            approved_hash=hashlib.sha256(code.encode()).hexdigest(),
            always_allow=False,
            code=code.encode(),
        )
        # Written under another name first, so that a half-written skill can't appear.
        folder = self._folder / f".new-{secrets.token_hex(8)}"
        try:
            folder.mkdir(parents=True)
            store.write_json(folder / "skill.json", _describe(skill))
            store.write_bytes(folder / "skill.py", skill.code)
            store.write_text(folder / "test_skill.py", tests)
            store.rename(folder, self._folder / name)
        except (OSError, SaveError) as error:
            shutil.rmtree(folder, ignore_errors=True)
            if isinstance(error, SaveError):
                raise
            raise SaveError.about("The skill", error) from error
        return skill

    def approve(self, skill: Skill, always: bool) -> None:
        """Remembers that the owner approved exactly this code."""
        path = self._folder / skill.name / "skill.json"
        try:
            known = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            known = {}
        store.write_json(path, known | _describe(skill) | {"approved_hash": skill.hash(), "always_allow": always})

    def free_name(self, wanted: str) -> str:
        name, number = wanted, 2
        while (self._folder / name).exists():
            ending = f"_{number}"
            name, number = wanted[: LONGEST_NAME - len(ending)] + ending, number + 1
        return name

    def _folders(self) -> list[Path]:
        try:
            return sorted(path for path in self._folder.iterdir() if path.is_dir() and not path.name.startswith("."))
        except OSError:
            return []


def spoken_name(name: str) -> str:
    return name.replace("_", " ")


def list_inputs(inputs: tuple[SkillInput, ...]) -> str:
    """For the model: what a skill has to be given."""
    lines = [f"- {known.name} ({known.type}): {' '.join(known.description.split())}" for known in inputs]
    return "\n".join(lines) or "It takes no inputs."


def show_values(inputs: tuple[SkillInput, ...], values: dict[str, str]) -> str:
    """For a card: what a skill is about to be given. Only a new input starts at the beginning of a line."""
    lines = [
        f"{known.name} = {values[known.name]}" if known.name in values else f"{known.name} (not known yet)"
        for known in inputs
    ]
    return "\n".join(line.replace("\n", "\n    ") for line in lines) or "None"


def convert(inputs: tuple[SkillInput, ...], given: dict[str, str]) -> dict[str, str | int | float | bool]:
    """Turns the values the model wrote as text into what the skill takes. Raises ToolFailed."""
    names = {known.name for known in inputs}
    for name in given:
        if name not in names:
            raise ToolFailed(f"This skill has no input called {name}.")
    return {known.name: _convert_one(known, given) for known in inputs}


def _convert_one(known: SkillInput, given: dict[str, str]) -> str | int | float | bool:
    if known.name not in given:
        raise ToolFailed(f"Missing input: {known.name} ({known.type}): {known.description}")
    text = given[known.name]
    if known.type == "string":
        return text
    value = text.strip()
    try:
        if known.type == "integer" and re.fullmatch(r"[+-]?[0-9]+", value):
            return int(value)
        if known.type == "number" and math.isfinite(float(value)):
            return float(value)
    except ValueError:
        pass
    if known.type == "boolean" and value.lower() in ("true", "false"):
        return value.lower() == "true"
    raise ToolFailed(f'{known.name} must be a {known.type}, and "{text}" isn\'t.')


def _describe(skill: Skill) -> dict[str, Any]:
    return {
        "format": 1,
        "name": skill.name,
        "summary": skill.summary,
        "inputs": [
            {"name": known.name, "type": known.type, "description": known.description} for known in skill.inputs
        ],
        "files": skill.files,
        "network": skill.network,
        "apps": skill.apps,
        "created": skill.created,
        "approved_hash": skill.approved_hash,
        "always_allow": skill.always_allow,
    }


def _read(folder: Path) -> Skill | None:
    """Reads one skill, or returns None when something in its folder is damaged or missing."""
    try:
        known = json.loads((folder / "skill.json").read_text(encoding="utf-8-sig"))
        code = (folder / "skill.py").read_bytes()
        if known["name"] != folder.name or not SKILL_NAME.fullmatch(folder.name):
            return None
        texts = {name: known.get(name, "") for name in ("files", "network", "apps", "created", "approved_hash")}
        if not all(isinstance(text, str) for text in (known["summary"], *texts.values())):
            return None
        inputs = tuple(_read_input(item) for item in known["inputs"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    summary = " ".join(known["summary"].split())
    always = known.get("always_allow") is True
    return Skill(name=folder.name, summary=summary, inputs=inputs, always_allow=always, code=code, **texts)


def _read_input(item: Any) -> SkillInput:
    name, kind, description = item["name"], item["type"], item["description"]
    if not INPUT_NAME.fullmatch(name) or kind not in get_args(InputType) or not isinstance(description, str):
        raise ValueError("an input is damaged")
    return SkillInput(name, kind, " ".join(description.split()))
