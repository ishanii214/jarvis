"""Runs one skill in a child process, which is started in the skill's work folder."""

from __future__ import annotations

import importlib.util
import json
import sys
import traceback
from pathlib import Path


def main() -> None:
    folder = Path.cwd()
    try:
        keep_from_secrets(folder)
        returned = _load(folder / "skill.py").run(**_read_call(folder)["inputs"])
        if isinstance(returned, str):
            result = {"ok": True, "text": returned}
        else:
            result = {"ok": False, "text": f"run returned {type(returned).__name__} instead of text"}
    except (Exception, SystemExit) as error:
        traceback.print_exc()
        result = {"ok": False, "text": f"{type(error).__name__}: {error}"}
    (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")


def keep_from_secrets(folder: Path) -> None:
    """Sets the guard. The conftest.py that Runner puts beside the tests of a skill uses this, too."""
    call = _read_call(folder)
    # Jarvis's own folder is only there for these two, so that a skill can't get one of its modules by mistake.
    program = Path(__file__).parents[2]
    sys.path.insert(0, str(program))
    from jarvis.paths import make_paths
    from jarvis.safety.guard import set_guard

    sys.path.remove(str(program))
    set_guard(make_paths(program, Path(call["root"]), call["dry_run"]))


def _read_call(folder: Path):
    return json.loads((folder / "call.json").read_text(encoding="utf-8"))


def _load(path: Path):
    spec = importlib.util.spec_from_file_location("skill", path)
    skill = importlib.util.module_from_spec(spec)
    sys.modules["skill"] = skill
    spec.loader.exec_module(skill)
    return skill


if __name__ == "__main__":
    main()
