"""Checks of what the workshop's agents wrote, made by reading it. Nothing is run or imported here."""

from __future__ import annotations

import ast
import keyword
import os
import sys
from typing import TYPE_CHECKING

from jarvis.skills.library import INPUT_NAME, SKILL_NAME

if TYPE_CHECKING:
    from collections.abc import Iterator

    from jarvis.skills.agents import Plan
    from jarvis.skills.library import SkillInput

PACKAGES = frozenset(
    "requests bs4 openpyxl pypdf docx PIL psutil numpy pycaw comtypes send2trash".split()
)
MOST_CHARACTERS = 30_000
LONGEST_SUMMARY = 200
MOST_INPUTS = 10
PYTHON_TYPES = {"string": "str", "integer": "int", "number": "float", "boolean": "bool"}


def check_plan(plan: Plan) -> list[str]:
    problems = []
    if not SKILL_NAME.fullmatch(plan.name) or os.path.isreserved(plan.name):
        problems.append(
            f'The name "{plan.name}" can\'t be used. '
            "It needs 3 to 40 small letters, digits and underscores, and starts with a letter."
        )
    if not plan.summary.strip() or len(plan.summary) > LONGEST_SUMMARY or len(plan.summary.splitlines()) > 1:
        problems.append(f"The summary has to be one line of 1 to {LONGEST_SUMMARY} characters.")
    if len(plan.inputs) > MOST_INPUTS:
        problems.append(f"There are {len(plan.inputs)} inputs, and {MOST_INPUTS} is the most.")
    names = [known.name for known in plan.inputs]
    for name in dict.fromkeys(names):
        if not INPUT_NAME.fullmatch(name) or keyword.iskeyword(name):
            problems.append(
                f'The input name "{name}" can\'t be used. It needs 1 to 40 small letters, digits and underscores, '
                "starts with a letter and isn't a word of Python."
            )
        if names.count(name) > 1:
            problems.append(f'There is more than one input called "{name}".')
    problems += [_not_available(package) for package in plan.packages if not _is_available(package)]
    return problems


def check_code(code: str, inputs: tuple[SkillInput, ...]) -> list[str]:
    tree, problems = _parse(code)
    if not tree:
        return problems
    wanted = ", ".join(f"{known.name}: {PYTHON_TYPES[known.type]}" for known in inputs)
    runs = [node for node in tree.body if _defines_run(node)]
    if len(runs) > 1:
        problems.append("run is defined more than once at the top level.")
    if not runs or not _is_written_as_wanted(runs[-1], inputs):
        problems.append(f"run must be written as: def run({wanted}) -> str")
    return problems + _import_problems(tree, allowed=PACKAGES)


def check_tests(tests: str) -> list[str]:
    tree, problems = _parse(tests)
    if not tree:
        return problems
    if not any(isinstance(node, ast.FunctionDef) and node.name.startswith("test") for node in ast.walk(tree)):
        problems.append("There is no function whose name starts with test.")
    if "skill" not in {module for _, module in _imports(tree)}:
        problems.append("The tests don't import the skill. They need: from skill import run")
    return problems + _import_problems(tree, allowed=PACKAGES | {"pytest", "skill"})


def _parse(source: str) -> tuple[ast.Module | None, list[str]]:
    if len(source) > MOST_CHARACTERS:
        return None, [f"The file has {len(source):,} characters, and {MOST_CHARACTERS:,} is the most."]
    try:
        return ast.parse(source), []
    except SyntaxError as error:
        return None, [f"Line {error.lineno or 1}: {error.msg}"]
    except (ValueError, RecursionError, MemoryError):
        return None, ["The file can't be read as Python."]


def _defines_run(node: ast.stmt) -> bool:
    return isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == "run"


def _is_written_as_wanted(node: ast.stmt, inputs: tuple[SkillInput, ...]) -> bool:
    if not isinstance(node, ast.FunctionDef):
        return False
    arguments = node.args
    if arguments.posonlyargs or arguments.kwonlyargs or arguments.vararg or arguments.kwarg or arguments.defaults:
        return False
    found = [(argument.arg, _name_of(argument.annotation)) for argument in arguments.args]
    return found == [(known.name, PYTHON_TYPES[known.type]) for known in inputs] and _name_of(node.returns) == "str"


def _name_of(annotation: ast.expr | None) -> str:
    return annotation.id if isinstance(annotation, ast.Name) else ""


def _imports(tree: ast.Module) -> Iterator[tuple[int, str]]:
    """The line and the first part of the name of every imported module. A relative import has no name."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name.partition(".")[0]
        elif isinstance(node, ast.ImportFrom):
            yield node.lineno, "" if node.level else (node.module or "").partition(".")[0]


def _import_problems(tree: ast.Module, allowed: frozenset[str]) -> list[str]:
    problems = []
    for line, module in _imports(tree):
        if not module:
            problems.append(f"Line {line}: imports that start with a dot don't work here.")
        elif not _is_available(module, allowed):
            problems.append(_not_available(module))
    return list(dict.fromkeys(problems))


def _is_available(module: str, allowed: frozenset[str] = PACKAGES) -> bool:
    first = module.partition(".")[0]
    return first in allowed or first in sys.stdlib_module_names


def _not_available(module: str) -> str:
    return f"{module} isn't available. Use only the standard library and the listed packages."
