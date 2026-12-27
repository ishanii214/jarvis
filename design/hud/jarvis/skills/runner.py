"""Runs a skill and its tests, each time in a child process and a new folder."""

from __future__ import annotations

import codecs
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from jarvis.errors import PARTLY_DONE, Blocked
from jarvis.pc.child import run_child, work_folder
from jarvis.safety.files import SECRET, Landmarks
from jarvis.safety.places import find_place

if TYPE_CHECKING:
    from pathlib import Path

    from jarvis.cancel import CancelToken
    from jarvis.paths import Paths
    from jarvis.pc.base import ChildResult

TEST_SECONDS = 60.0
SKILL_SECONDS = 300.0
LONGEST_FAILURE = 200
# Without a folder of its own, pytest would also clear up what other test runs on this PC have left behind.
PYTEST = "-m pytest -q -x --tb=short -p no:cacheprovider --color=no --basetemp=temp test_skill.py".split()
CONFTEST = '''"""Keeps the tests from secret places, as host.py does for the skill itself."""
import runpy
from pathlib import Path

runpy.run_path({host!r})["keep_from_secrets"](Path.cwd())
'''


@dataclass(frozen=True)
class TestRun:
    __test__ = False  # Or pytest takes it for a test because of its name.

    passed: bool
    output: str


@dataclass(frozen=True)
class SkillRun:
    """text is what the skill returned, or a sentence that says how it failed. broke_off: nobody knows how far it got."""

    ok: bool
    text: str
    log: str
    broke_off: bool = False

    @property
    def failure(self) -> str:
        """One line of the text. More of it could be anybody's words, because a skill's errors often quote a page or a
        file."""
        first = (self.text.strip().splitlines() or ["The skill failed."])[0][:LONGEST_FAILURE]
        return f"{first} {PARTLY_DONE}" if self.broke_off else first


class Runner:
    def __init__(self, paths: Paths, environment: dict[str, str]) -> None:
        self._paths = paths
        self._environment = environment
        self._host = str(paths.program / "jarvis" / "skills" / "host.py")

    def run_tests(self, code: str, tests: str, token: CancelToken) -> TestRun:
        with work_folder(self._paths) as folder:
            _write_code(folder / "skill.py", code.encode())
            _write_code(folder / "test_skill.py", tests.encode())
            (folder / "conftest.py").write_text(CONFTEST.format(host=self._host), encoding="utf-8")
            self._write_call(folder)
            ended = self._run(PYTEST, folder, TEST_SECONDS, token, leaves_nothing=True)
        output = _joined(ended)
        if ended.timed_out:
            output = f"{output}\nThe tests were stopped after {TEST_SECONDS:g} seconds.".strip()
        return TestRun(ended.code == 0, output)

    def run_skill(self, code: bytes, inputs: dict[str, Any], token: CancelToken) -> SkillRun:
        """Runs exactly these bytes. Raises Blocked when an input points at a secret place."""
        place = find_place(inputs.values(), self._paths)
        if place and place.kind == "secret":
            raise Blocked(SECRET.reason)
        with work_folder(self._paths) as folder:
            _write_code(folder / "skill.py", code)
            self._write_call(folder, inputs=inputs)
            ended = self._run([self._host], folder, SKILL_SECONDS, token)
            result = _read_result(folder / "result.json")
        log = _joined(ended)
        if ended.timed_out:
            return SkillRun(False, f"The skill was stopped after {SKILL_SECONDS / 60:g} minutes.", log, broke_off=True)
        if not result:
            return SkillRun(False, f"The skill ended without a result. Exit code: {ended.code}.", log, broke_off=True)
        ok, text = result
        return SkillRun(ok, text if ok else f"The skill failed: {text}", log)

    def _write_call(self, folder: Path, **more: Any) -> None:
        """Tells host.py what it has to know, above all which places are secret."""
        call = {**more, "root": str(self._paths.root), "dry_run": Landmarks(self._paths).is_dry_run}
        (folder / "call.json").write_text(json.dumps(call), encoding="utf-8")

    def _run(
        self, arguments: list[str], folder: Path, seconds: float, token: CancelToken, leaves_nothing: bool = False
    ) -> ChildResult:
        args = [str(self._paths.python), "-I", "-X", "utf8", *arguments]
        return run_child(args, folder, self._environment, seconds, token, leaves_nothing)


def _write_code(path: Path, code: bytes) -> None:
    """With this mark in front, Python takes the file for UTF-8 or refuses it. A line that names another encoding could
    otherwise turn a part of a comment into code that isn't on the card."""
    path.write_bytes(codecs.BOM_UTF8 + code.removeprefix(codecs.BOM_UTF8))


def _joined(ended: ChildResult) -> str:
    return "\n".join(part.strip() for part in (ended.out, ended.err) if part.strip())


def _read_result(path: Path) -> tuple[bool, str] | None:
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
        return bool(result["ok"]), str(result["text"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
