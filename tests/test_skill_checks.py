"""Checking, keeping and feeding skills: sections 5.6, 6.3 to 6.5, checks D7, D9 (the library's part), D10 and D11."""
from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import pytest

import fake_claude
from helpers import HINDI, compaction_text, constant, exact, exact_json, squeeze
from jarvis.errors import ToolFailed
from jarvis.skills.checks import check_code, check_plan, check_tests
from jarvis.skills.library import Library, SkillInput, convert

Plan = constant("Plan", "jarvis.skills")
FOLDER = SkillInput("folder", "string", "The folder")
PACKAGES = ["requests", "bs4", "openpyxl", "pypdf", "docx", "PIL", "psutil", "numpy", "pycaw", "comtypes", "send2trash"]


def plan(**changes: Any) -> Any:
    fields = dict(feasible=True, reason="", name="sum_invoices", summary="Adds up the totals.", inputs=(FOLDER,), approach="Read them.",
                  packages=("pypdf",), files="Reads the folder.", network="None", apps="None", test_ideas=("one",))
    return Plan(**(fields | changes))


# ---------------------------------------------------------------------------------------------------------------------
# D7: the checks of 6.4
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("changes", [
    {}, {"name": "abc"}, {"name": "a" * 40}, {"name": "a_1"}, {"summary": "x" * 200}, {"inputs": ()}, {"packages": ()},
    {"packages": tuple(PACKAGES)}, {"packages": ("json", "pathlib", "csv")}, {"inputs": tuple(SkillInput(f"i{n}", "integer", "x") for n in range(10))},
    {"inputs": (SkillInput("a" * 40, "boolean", "x"), SkillInput("b", "number", "x"))},
])
def test_d07_good_plans(changes: dict[str, Any]) -> None:
    assert check_plan(plan(**changes)) == []


@pytest.mark.parametrize("changes", [
    *[{"name": name} for name in ("", "ab", "a" * 41, "Sum_invoices", "1sum", "_sum", "sum-invoices", "sum invoices", "s\u00fcm", "aux", "con", "nul",
                                  "prn", "com1", "lpt9", "sum_invoices\n", "..\\x", "conin$")],
    {"summary": ""}, {"summary": "x" * 201}, {"summary": "one\ntwo"}, {"summary": "one\rtwo"},
    {"inputs": tuple(SkillInput(f"i{n}", "string", "x") for n in range(11))}, {"inputs": (FOLDER, FOLDER)},
    *[{"inputs": (SkillInput(name, "string", "x"),)} for name in ("", "Folder", "1x", "_x", "a" * 41, "a b", "class", "from", "import", "x\n")],
    {"packages": ("pandas",)}, {"packages": ("json", "requests2")}, {"packages": ("jarvis",)}, {"packages": ("anthropic",)},
])
def test_d07_bad_plans(changes: dict[str, Any]) -> None:
    problems = check_plan(plan(**changes))
    assert problems and all(isinstance(p, str) and p.strip() for p in problems)


TYPED = (SkillInput("folder", "string", "x"), SkillInput("count", "integer", "x"), SkillInput("rate", "number", "x"), SkillInput("deep", "boolean", "x"))
GOOD = "def run(folder: str) -> str:\n    return folder\n"


@pytest.mark.parametrize("code, inputs", [
    (GOOD, (FOLDER,)),
    ("def run() -> str:\n    return 'x'\n", ()),
    ("def run(folder: str, count: int, rate: float, deep: bool) -> str:\n    return folder\n", TYPED),
    ("import json, os.path\nfrom PIL import Image\nfrom bs4 import BeautifulSoup as B\nLIMIT = 3\n\n\nclass A:\n    def run(self):\n        pass\n\n\n"
     "def helper(x=1, *y):\n    import send2trash\n    return x\n\n\n" + GOOD, (FOLDER,)),
    *[(code, (SkillInput("text", "string", "x"),)) for code in (fake_claude.GOOD_CODE, fake_claude.MORE_CODE, fake_claude.WRONG_CODE,
                                                               fake_claude.HANG_CODE, fake_claude.failing_code(4))],
])
def test_d07_good_code(code: str, inputs: tuple[SkillInput, ...]) -> None:
    assert check_code(code, inputs) == []


@pytest.mark.parametrize("code, problem", [
    ("def run(folder): return folder\n", "run must be written as: def run(folder: str) -> str"),
    ("import pandas\n\n\n" + GOOD, "pandas isn't available. Use only the standard library and the listed packages."),
    ("import os\n\n\nX = 1\n\n\ndef run(folder: str) -> str\n    return folder\n", "Line 7: expected ':'"),
])
def test_d07_the_examples(code: str, problem: str) -> None:
    assert problem in check_code(code, (FOLDER,))


@pytest.mark.parametrize("code", [
    "", "x = 1\n", "async " + GOOD, "def run(folder: str = 'x') -> str:\n    return folder\n", "def run(*folder: str) -> str:\n    return ''\n",
    "def run(folder: str, **more) -> str:\n    return ''\n", "def run(*, folder: str) -> str:\n    return ''\n",
    "def run(folder: str, /, x: str) -> str:\n    return ''\n",
    "def run(folder: str):\n    return folder\n", "def run(folder: str) -> None:\n    pass\n", "def run(folder: int) -> str:\n    return ''\n",
    "def run(path: str) -> str:\n    return path\n", "def run() -> str:\n    return ''\n", "def run(folder: str, more: str) -> str:\n    return ''\n",
    GOOD + "\n\n" + GOOD, "if True:\n    def run(folder: str) -> str:\n        return folder\n", "class A:\n    def run(folder: str) -> str:\n        return folder\n",
    "from . import x\n" + GOOD, "from .x import y\n" + GOOD, "from .. import x\n" + GOOD,
    GOOD + "\n\ndef other():\n    import pandas\n", GOOD + "\n\ntry:\n    from matplotlib import pyplot\nexcept ImportError:\n    pass\n",
    "import json, yaml\n" + GOOD, "import jarvis\n" + GOOD, "import anthropic\n" + GOOD, "import pytest\n" + GOOD,
    "def run(folder: str) -> str:\n    return folder +\n", "x = '\x00'\n" + GOOD, GOOD + "#" * 30_001,
])
def test_d07_bad_code(code: str) -> None:
    problems = check_code(code, (FOLDER,))
    assert problems and all(isinstance(p, str) and p.strip() for p in problems)


def test_d07_the_limit_of_30000_characters() -> None:
    assert check_code(GOOD + "#" * (30_000 - len(GOOD)), (FOLDER,)) == []
    assert check_code(GOOD + "#" * (30_001 - len(GOOD)), (FOLDER,)) != []


def test_d07_the_order_of_inputs_matters() -> None:
    assert check_code("def run(count: int, folder: str, rate: float, deep: bool) -> str:\n    return ''\n", TYPED) != []


def test_d07_checking_never_runs_the_code(tmp_path: Path) -> None:
    mark = tmp_path / "it ran"
    check_code(f"open({str(mark)!r}, 'w').close()\n{GOOD}", (FOLDER,))
    check_tests(f"import skill\nopen({str(mark)!r}, 'w').close()\ndef test_a(): pass\n")
    assert not mark.exists()


@pytest.mark.parametrize("tests", [
    "from skill import run\n\n\ndef test_a():\n    assert run('x') == 'x'\n",
    "import pytest\nimport skill\nfrom PIL import Image\n\n\ndef test_a(tmp_path, monkeypatch):\n    pass\n",
    fake_claude.GOOD_TESTS, fake_claude.WRONG_TESTS, fake_claude.HANG_TESTS,
])
def test_d07_good_tests(tests: str) -> None:
    assert check_tests(tests) == []


@pytest.mark.parametrize("tests, problem", [
    ("from skill import run\n\n\ndef check_a():\n    pass\n", "There is no function whose name starts with test."),
    ("def test_a():\n    pass\n", None), ("import skill\nimport pandas\n\n\ndef test_a():\n    pass\n", None),
    ("from skill import run\n\n\ndef test_a()\n    pass\n", "Line 4: expected ':'"), ("from .skill import run\n\n\ndef test_a():\n    pass\n", None),
    ("import skill\n\n\ndef test_a():\n    pass\n" + "#" * 30_000, None), ("", None),
])
def test_d07_bad_tests(tests: str, problem: str | None) -> None:
    problems = check_tests(tests)
    assert problems
    assert problem is None or problem in problems


# ---------------------------------------------------------------------------------------------------------------------
# D10: prompts and schemas
# ---------------------------------------------------------------------------------------------------------------------

SCHEMAS = ["PLAN_SCHEMA", "CODE_SCHEMA", "TESTS_SCHEMA", "DIAGNOSIS_SCHEMA", "VALUES_SCHEMA", "VERDICT_SCHEMA"]


def objects_in(schema: Any) -> list[dict[str, Any]]:
    if isinstance(schema, list):
        return [o for item in schema for o in objects_in(item)]
    if not isinstance(schema, dict):
        return []
    return [schema] * (schema.get("type") == "object") + [o for value in schema.values() for o in objects_in(value)]


@pytest.mark.parametrize("name", SCHEMAS)
def test_d10_schemas(name: str) -> None:
    schema = constant(name)
    assert schema == exact_json(name)
    json.dumps(schema)
    assert objects_in(schema)
    for each in objects_in(schema):
        assert each["additionalProperties"] is False
        assert sorted(each["required"]) == sorted(each["properties"])
    fake_claude.check_schema(schema, name, schema)


@pytest.mark.parametrize("name, text", [
    *[(name, exact(name)) for name in ("SYSTEM_PROMPT", "WORKSHOP_FACTS", "ARCHITECT_PROMPT", "CODER_PROMPT", "TESTER_PROMPT", "EXECUTOR_PROMPT")],
    ("LANGUAGE_RULES", exact("LANGUAGE_RULES", HINDI)), ("COMPACTION_INSTRUCTIONS", compaction_text())])
def test_b02_prompts_word_for_word(name: str, text: str) -> None:
    assert squeeze(constant(name)) == squeeze(text)


# ---------------------------------------------------------------------------------------------------------------------
# D11: turning the model's texts into inputs
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kind, text, value", [
    ("string", "  as it is ", "  as it is "), ("string", "", ""), ("integer", "12", 12), ("integer", " +5 ", 5), ("integer", "-7", -7),
    ("number", "1.5", 1.5), ("number", "1e3", 1000.0), ("number", " -2 ", -2.0), ("boolean", "true", True), ("boolean", "FALSE", False),
    ("boolean", "True", True),
])
def test_d11_values(kind: str, text: str, value: Any) -> None:
    given = convert((SkillInput("x", kind, "d"),), {"x": text})
    assert given == {"x": value} and type(given["x"]) is type(value)


@pytest.mark.parametrize("kind, text", [
    ("integer", "1.0"), ("integer", ""), ("integer", "abc"), ("integer", "1 2"), ("integer", "0x10"), ("integer", "1_000"), ("integer", "--1"),
    ("number", "nan"), ("number", "inf"), ("number", "-Infinity"), ("number", "one"), ("number", ""), ("number", "1e999"),
    ("boolean", "yes"), ("boolean", "1"), ("boolean", ""),
])
def test_d11_wrong_values(kind: str, text: str) -> None:
    with pytest.raises(ToolFailed) as failed:
        convert((SkillInput("x", kind, "d"),), {"x": text})
    article = "an" if kind == "integer" else "a"
    assert str(failed.value) in (f'x must be a {kind}, and "{text}" isn\'t.', f'x must be {article} {kind}, and "{text}" isn\'t.')


def test_d11_missing_and_unknown() -> None:
    inputs = (SkillInput("folder", "string", "Full path"), SkillInput("count", "integer", "How many"))
    with pytest.raises(ToolFailed) as failed:
        convert(inputs, {"folder": "x"})
    assert str(failed.value) == "Missing input: count (integer): How many"
    with pytest.raises(ToolFailed) as failed:
        convert(inputs, {"folder": "x", "count": "1", "extra": "y"})
    assert str(failed.value) == "This skill has no input called extra."
    assert convert((), {}) == {}
    assert not math.isnan(convert((SkillInput("x", "number", ""),), {"x": "0"})["x"])


# ---------------------------------------------------------------------------------------------------------------------
# D9 and 6.5: skills on disk
# ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def library(tmp_path: Path) -> Library:
    return Library(tmp_path / "skills")


def test_d09_an_empty_or_missing_folder(library: Library) -> None:
    assert (library.all(), library.damaged(), library.get("x"), library.free_name("sum")) == ([], [], None, "sum")


def test_d09_saving(library: Library, tmp_path: Path) -> None:
    skill = library.save(plan(), GOOD, "import skill\n")
    folder = tmp_path / "skills" / "sum_invoices"
    assert sorted(p.name for p in folder.iterdir()) == ["skill.json", "skill.py", "test_skill.py"]
    assert (folder / "skill.py").read_bytes() == GOOD.encode()
    digest = hashlib.sha256(GOOD.encode()).hexdigest()
    saved = json.loads((folder / "skill.json").read_text(encoding="utf-8"))
    created = saved.pop("created")
    assert saved == {"format": 1, "name": "sum_invoices", "summary": "Adds up the totals.",
                     "inputs": [{"name": "folder", "type": "string", "description": "The folder"}], "files": "Reads the folder.", "network": "None",
                     "apps": "None", "approved_hash": digest, "always_allow": False}
    assert len(created) == 19 and created[10] == "T"
    assert library.all() == [skill] == [library.get("sum_invoices")]
    assert skill.code == GOOD.encode() and skill.hash() == digest == skill.approved_hash
    assert [p.name for p in (tmp_path / "skills").iterdir()] == ["sum_invoices"]


def test_d09_free_names(library: Library) -> None:
    for expected in ("sum_invoices", "sum_invoices_2", "sum_invoices_3"):
        assert library.free_name("sum_invoices") == expected
        library.save(plan(name=expected), GOOD, "import skill\n")
    long = "a" * 40
    library.save(plan(name=long), GOOD, "import skill\n")
    assert check_plan(plan(name=library.free_name(long))) == []
    assert library.free_name(long) != long


def test_d06_approving_stores_the_hash(library: Library, tmp_path: Path) -> None:
    library.save(plan(), GOOD, "import skill\n")
    library.approve(library.get("sum_invoices"), True)
    assert library.get("sum_invoices").always_allow is True
    file = tmp_path / "skills" / "sum_invoices" / "skill.py"
    file.write_bytes(GOOD.encode() + b"#")
    changed = library.get("sum_invoices")
    assert changed.hash() != changed.approved_hash
    library.approve(changed, False)
    assert (library.get("sum_invoices").always_allow, library.get("sum_invoices").approved_hash) == (False, changed.hash())


def test_d09_damaged_and_unfinished_folders(library: Library, tmp_path: Path) -> None:
    library.save(plan(), GOOD, "import skill\n")
    good = json.loads((tmp_path / "skills" / "sum_invoices" / "skill.json").read_text(encoding="utf-8"))

    def folder(name: str, meta: str | None, code: bytes | None = GOOD.encode()) -> None:
        made = tmp_path / "skills" / name
        made.mkdir()
        if meta is not None:
            (made / "skill.json").write_text(meta, encoding="utf-8")
        if code is not None:
            (made / "skill.py").write_bytes(code)

    folder(".new-x", json.dumps({**good, "name": ".new-x"}))
    folder("broken", "{broken")
    folder("wrong_shape", json.dumps(["x"]))
    folder("wrong_type", json.dumps({**good, "name": "wrong_type", "inputs": "x"}))
    folder("another_name", json.dumps(good))
    folder("no_code", json.dumps({**good, "name": "no_code"}), code=None)
    folder("no_json", None)
    folder("copied_in", json.dumps({k: v for k, v in good.items() if k != "approved_hash"} | {"name": "copied_in"}))
    (tmp_path / "skills" / "a file.txt").write_text("x")
    before = {p: p.read_bytes() for p in (tmp_path / "skills").rglob("*") if p.is_file()}
    assert sorted(s.name for s in library.all()) == ["copied_in", "sum_invoices"]
    assert sorted(library.damaged()) == ["another_name", "broken", "no_code", "no_json", "wrong_shape", "wrong_type"]
    assert library.get("copied_in").approved_hash != library.get("copied_in").hash()
    assert library.get("broken") is None
    assert {p: p.read_bytes() for p in (tmp_path / "skills").rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("name", ["..", ".", "", "..\\skills\\sum_invoices", "sum_invoices\\", "sum_invoices/.", "SUM_INVOICES ", "C:\\x", ".new-x", "nul"])
def test_d09_a_name_never_leads_out_of_the_folder(library: Library, name: str) -> None:
    """`run_skill` takes the name from the model."""
    library.save(plan(), GOOD, "import skill\n")
    assert library.get(name) is None


def test_the_skill_is_frozen(library: Library) -> None:
    skill = library.save(plan(), GOOD, "import skill\n")
    with pytest.raises(dataclasses.FrozenInstanceError):
        skill.always_allow = True
