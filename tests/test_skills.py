"""The workshop with the fake Claude: section 6, checks C24, D1 to D4 and D8. The generated code is the fake's own and only counts words."""
from __future__ import annotations

import ast
import difflib
import inspect
import json
import re
import secrets
import textwrap
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psutil
import pytest

import jarvis.pc.child as child
from bench import change_number
from fake_claude import GOOD_CODE, GOOD_TESTS, MORE_CODE, MORE_TESTS, WRONG_CODE, WRONG_TESTS, FakeClaude
from helpers import FILLS_THE_MEMORY, PROGRAM, InThread, Watched, command_line, constant, exact, exact_json, make_paths, marked, replace_everywhere, squeeze, wait_until
from jarvis.brain.claude.client import ClaudeClient
from jarvis.brain.cost import Meter
from jarvis.cancel import Cancelled, CancelToken
from jarvis.errors import Blocked, Declined, ToolFailed
from jarvis.paths import make_folders
from jarvis.pc.child import child_environment
from jarvis.safety.approvals import Approvals, Card
from jarvis.safety.levels import Level
from jarvis.skills.agents import Agents
from jarvis.skills.builder import Builder
from jarvis.skills.library import Library
from jarvis.skills.runner import Runner

INPUTS = "- text (string): The text to count, such as one two three."


class Shop:
    """The real builder, agents, library and runner. Cards are answered with `answers`, the last one again and again."""

    def __init__(self, base: Path, fake: FakeClaude, patch: pytest.MonkeyPatch, *, plain: bool = False, seconds: float | None = None) -> None:
        self.fake, self.answers = fake, ["yes"]
        self.paths = make_paths(base, program=PROGRAM, root=base.resolve() / "jarviss")     # host.py lies in the real program folder
        make_folders(self.paths)
        self.cards: list[Card] = []
        self.events: list[dict[str, Any]] = []
        self.while_open: Callable[[Card], None] = lambda card: None
        self.meter, self.token = Meter(), CancelToken()
        self.children: list[str] = []
        self.library = Library(self.paths.skills)
        client = ClaudeClient(fake.key, fake.url)
        approvals = Approvals(self.events.append, self._opened, lambda card, answer: None, seconds, settle=0)
        agents = Agents(lambda: client, lambda: plain, lambda: "claude-opus-5-6", self.meter, self.paths)
        self.approvals = approvals
        self.builder = Builder(agents=agents, library=self.library, runner=Runner(self.paths, child_environment(self.paths, False)), approvals=approvals,
                               emit=self.events.append)
        real = child.run_child

        def counted(args: list[str], *rest: Any, **named: Any) -> Any:
            self.children.append("tests" if "pytest" in args else "skill" if any(a.endswith("host.py") for a in args) else " ".join(args))
            return real(args, *rest, **named)

        replace_everywhere(patch, real, counted)

    def _opened(self, card: Card) -> None:
        self.cards.append(card)
        threading.Thread(target=self._reply, args=(card, self.answers[min(len(self.cards), len(self.answers)) - 1]), daemon=True).start()

    def _reply(self, card: Card, choice: str) -> None:
        self.while_open(card)
        if choice:
            self.approvals.answer(card.id, choice, "click")

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [r["body"] for r in self.fake.requests]

    def build(self, play: str) -> str:
        return self.builder.build(f"Count words, please. build:{play}", self.token)

    def agents(self) -> list[tuple[str, str, str]]:
        last = [e for e in self.events if e["type"] == "agents"][-1]
        return [(a["name"], a["state"], a["note"]) for a in last["agents"]]


@pytest.fixture
def shop(tmp_path: Path, fake: FakeClaude, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., Shop]]:
    made: list[Shop] = []

    def make(**options: Any) -> Shop:
        made.append(Shop(tmp_path, fake, monkeypatch, **options))
        return made[-1]

    yield make
    for each in made:
        each.token.cancel()


# ---------------------------------------------------------------------------------------------------------------------
# D1
# ---------------------------------------------------------------------------------------------------------------------

WORKED = "The skill count_words was built, tested, run once and saved. The text has three words."
D1 = {  # play: inner calls, cards, test runs, real runs, saved, beginning of the text, what the skill returned
    "ok": (5, 1, 1, 1, True, WORKED, "3 words"),
    "no": (1, 0, 0, 0, False, "The workshop can't build this: It would need your bank password.", ""),
    "import": (6, 1, 1, 1, True, WORKED, "3 words"),
    "fix_code": (7, 2, 2, 1, True, WORKED, "3 words"),
    "fix_tests": (6, 2, 2, 1, True, WORKED, "3 words"),
    "never": (10, 4, 4, 0, False, "The skill wasn't saved. Its tests still fail after 4 rounds. It counts more words than there are.", ""),
    "missing": (4, 1, 1, 0, True, "The skill count_words was built, tested and saved. It hasn't run yet, because these inputs are missing: text. "
                                  "Ask the owner for them, then call run_skill.", ""),
    "again": (8, 2, 2, 2, True, WORKED, "3 words, 11 letters"),
    "still_bad": (8, 2, 2, 2, False, "The skill wasn't saved. It ran, but didn't do what was asked, and one more round didn't put that right. It counted "
                                     "the words but not the letters. What it did may still have changed files.", ""),
    "format": (6, 1, 1, 1, True, WORKED, "3 words"),
    "refuse": (2, 0, 0, 0, False, "A safety check stopped the Coder, so the skill wasn't built.", ""),
}
CODE = {"again": (MORE_CODE, MORE_TESTS)}


@pytest.mark.parametrize("play", D1)
def test_d01_every_play(shop: Callable[..., Shop], play: str) -> None:
    calls, cards, tests, runs, saved, text, returned = D1[play]
    s = shop()
    if saved:
        result = s.build(play)
        assert squeeze(result).startswith(squeeze(text)) and INPUTS in result
        if returned:
            untrusted = result.split("<untrusted source=", 1)[1]
            assert returned in untrusted and result.rstrip().endswith("</untrusted>")
    else:
        with pytest.raises(ToolFailed) as failed:
            s.build(play)
        assert squeeze(str(failed.value)) == squeeze(text)
    assert (len(s.bodies), len(s.cards), s.children.count("tests"), s.children.count("skill")) == (calls, cards, tests, runs)
    assert len(s.children) == tests + runs
    kept = s.library.get("count_words")
    assert (kept is not None) is saved and s.library.damaged() == []
    if kept:
        code, checks = CODE.get(play, (GOOD_CODE, GOOD_TESTS))
        assert kept.code.decode() == code and (s.paths.skills / "count_words" / "test_skill.py").read_text(encoding="utf-8") == checks
        assert kept.approved_hash == kept.hash() and kept.always_allow is False
    assert s.meter.total == pytest.approx(calls * 0.0034, abs=1e-9)
    assert list(s.paths.work.iterdir()) == []


def test_d01_a_name_that_is_taken(shop: Callable[..., Shop]) -> None:
    s = shop()
    s.build("ok")
    assert s.build("ok").startswith("The skill count_words_2 was built, tested, run once and saved.")
    assert sorted(skill.name for skill in s.library.all()) == ["count_words", "count_words_2"]


def test_d11_a_build_that_reaches_for_the_key(shop: Callable[..., Shop]) -> None:
    """The inputs that the Executor chooses are judged before every run too (5.6), whatever the owner has clicked."""
    s = shop()
    s.paths.env_file.write_text("ANTHROPIC_API_KEY=sk-ant-test-never-to-be-seen\n", encoding="utf-8")
    try:
        said = s.build("peek")
    except (Blocked, ToolFailed) as refused:
        said = str(refused)
    assert "skill" not in s.children
    assert "never-to-be-seen" not in said + json.dumps(s.bodies)
    assert "run once" not in said and "It ran" not in said


def test_d10_the_inner_calls(shop: Callable[..., Shop]) -> None:
    s = shop()
    s.build("ok")
    roles = [("ARCHITECT", "PLAN"), ("CODER", "CODE"), ("TESTER", "TESTS"), ("EXECUTOR", "VALUES"), ("EXECUTOR", "VERDICT")]
    facts = exact("WORKSHOP_FACTS")
    for name in ("home", "desktop", "documents", "downloads", "pictures", "music", "videos"):
        facts = facts.replace("{" + name + "}", str(getattr(s.paths, name)))
    for request, (role, schema) in zip(s.fake.requests, roles, strict=True):
        body = dict(request["body"])
        assert request["headers"]["anthropic-beta"] == "server-side-fallback-2026-07-01"
        ((message),), ((system),) = body.pop("messages"), body.pop("system")
        assert body == {"model": "claude-opus-5-6", "max_tokens": 64000, "fallbacks": "default", "stream": True,
                        "output_config": {"effort": "high", "format": {"type": "json_schema", "schema": exact_json(f"{schema}_SCHEMA")}}}
        assert squeeze(system["text"]) == squeeze(exact(f"{role}_PROMPT") + "\n\n" + facts)
        assert message["role"] == "user" and [b["type"] for b in message["content"]] == ["text"]
    texts = [b["messages"][0]["content"][0]["text"] for b in s.bodies]
    assert squeeze(texts[0]) == "<request> Count words, please. build:ok </request>"
    assert squeeze(texts[1]).endswith("</plan> Write skill.py.") and '"count_words"' in texts[1]
    assert GOOD_CODE.strip() in texts[2] and squeeze(texts[2]).endswith("Write test_skill.py.")
    assert squeeze(texts[3]).startswith("Now: ") and squeeze(texts[3]).endswith("Choose the inputs.")
    assert '<result status="returned">' in texts[4] and "3 words" in texts[4] and squeeze(texts[4]).endswith("Judge the result.")


def test_d10_in_plain_mode(shop: Callable[..., Shop]) -> None:
    s = shop(plain=True)
    s.build("ok")
    for request in s.fake.requests:
        assert "anthropic-beta" not in request["headers"] and "fallbacks" not in request["body"]


# ---------------------------------------------------------------------------------------------------------------------
# D2 to D4: the cards
# ---------------------------------------------------------------------------------------------------------------------

def test_d02_nothing_runs_before_the_yes(shop: Callable[..., Shop]) -> None:
    s = shop()
    seen: list[list[str]] = []
    s.while_open = lambda card: seen.append(list(s.children))
    s.build("fix_code")
    assert seen == [[], ["tests"]] and s.children == ["tests", "tests", "skill"]


HAPPENS = "If you say yes, Jarvis runs the tests. If they pass, it runs the skill once with the inputs below and saves it."
HAPPENS_LATER = ("If you say yes, Jarvis runs the tests. If they pass, it saves the skill but doesn't run it yet, because it doesn't know every input.")
WARNING = "This is new code. It can do anything you can do on this PC."


@pytest.mark.parametrize("play, title, round, happens, yes, value", [
    ("ok", "Build and run this new skill?", "1 of 4", HAPPENS, "Yes, test and run it", "text = one two three"),
    ("missing", "Build and run this new skill?", "1 of 4", HAPPENS_LATER, "Yes, test and save it", "text = (not known yet)"),
])
def test_d04_the_first_card(shop: Callable[..., Shop], play: str, title: str, round: str, happens: str, yes: str, value: str) -> None:
    s = shop()
    s.build(play)
    (card,) = s.cards
    assert (card.tool, card.level, card.title, card.yes, card.remember, card.minutes) == ("build_skill", Level.ASK, title, yes, "", 10)
    assert card.spoken == f"A new skill for that is written, and it's on the screen. Shall I test it and {'save' if play == 'missing' else 'run'} it?"
    assert list(card.rows) == [("Skill", "count words: Counts the words in a text."), ("Planned files", "None"), ("Planned network use", "None"),
                               ("Planned apps", "None"), ("What happens", happens), ("Warning", WARNING), ("Round", round)]
    assert [(b.label, b.text.replace("text (not", "text = (not")) for b in card.blocks] == [     # 6.4 allows both ways to write a missing one
        ("Plan", f"Split the text at white space and count the parts. build:{play}"), ("Inputs for this run", value), ("Code (skill.py)", GOOD_CODE),
        ("Tests (test_skill.py)", GOOD_TESTS)]
    assert {b.label: b.kind for b in card.blocks}["Code (skill.py)"] == "code"


def changes(name: str, old: str, new: str) -> list[str]:
    """The changed lines of a unified diff with three lines around them, under the name of the file, and with "…" between two places."""
    lines: list[str] = []
    for line in list(difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=3))[2:]:
        if not line.startswith("@@"):
            lines.append(line)
        elif lines:
            lines.append("…")
    return [name, *lines] if lines else []


@pytest.mark.parametrize("play, round, old, new", [
    ("fix_code", "2 of 4", (WRONG_CODE, GOOD_TESTS), (GOOD_CODE, GOOD_TESTS)),
    ("fix_tests", "2 of 4", (GOOD_CODE, WRONG_TESTS), (GOOD_CODE, GOOD_TESTS)),
    ("again", "Extra round", (GOOD_CODE, GOOD_TESTS), (MORE_CODE, MORE_TESTS)),
])
def test_d04_the_second_card(shop: Callable[..., Shop], play: str, round: str, old: tuple[str, str], new: tuple[str, str]) -> None:
    s = shop()
    s.build(play)
    first, second = s.cards
    assert second.title == "The skill has changed. Run the new version?" and second.id != first.id
    rows = dict(second.rows)
    assert rows["Round"] == round and rows["Warning"] == WARNING
    assert rows.get("Already happened") == ("The first version has run once and may have changed files." if play == "again" else None)
    assert [b.label for b in second.blocks] == ["What changed", "Plan", "Inputs for this run", "Code (skill.py)", "Tests (test_skill.py)"]
    assert (second.blocks[3].text, second.blocks[4].text) == new and (first.blocks[2].text, first.blocks[3].text) == old
    diff = second.blocks[0]
    assert diff.kind == "diff"
    shown = [line.strip(": ") if line.strip(": ").endswith(".py") else line for line in diff.text.splitlines()]
    assert [line for line in shown if line.strip()] == [line for line in changes("skill.py", old[0], new[0]) + changes("test_skill.py", old[1], new[1]) if line.strip()]


@pytest.mark.parametrize("play, answers, answer, text, children", [
    ("ok", ["no"], "no", "", []),
    ("fix_code", ["yes", "no"], "no", "The owner said no to the next version of the skill, so it wasn't saved. Its tests have run.", ["tests"]),
    ("again", ["yes", "no"], "no", "The owner said no to the next version of the skill, so it wasn't saved. Its tests have run, and the first version has "
                                   "run once.", ["tests", "skill"]),
    ("ok", [""], "timeout", "", []),
    ("fix_code", ["yes", ""], "timeout", "The owner didn't answer within 10 minutes, which counts as no.", ["tests"]),
])
def test_d03_saying_no(shop: Callable[..., Shop], play: str, answers: list[str], answer: str, text: str, children: list[str]) -> None:
    s = shop(seconds=1.5)
    s.answers = answers
    with pytest.raises(Declined) as declined:
        s.build(play)
    assert declined.value.answer == answer and declined.value.text.startswith(text) and bool(declined.value.text) is bool(text)
    assert s.children == children
    assert s.library.all() == [] and [p.name for p in s.paths.skills.iterdir()] == []


# ---------------------------------------------------------------------------------------------------------------------
# D8: a skill that never ends, and stopping at every point
# ---------------------------------------------------------------------------------------------------------------------

def hanging() -> list[psutil.Process]:
    """The processes that `build:hang` starts, below this one."""
    found = []
    for p in psutil.Process().children(recursive=True):
        try:
            if any("jarvis-hang-test" in part or part.endswith("host.py") for part in p.cmdline()):
                found.append(p)
        except psutil.Error:
            pass
    return found


def second_one_runs() -> bool:
    return any("jarvis-hang-test" in command_line(p) for p in hanging())


def test_d08_stop_while_it_hangs(shop: Callable[..., Shop]) -> None:
    s = shop()
    building = InThread(lambda: s.build("hang"))
    wait_until(second_one_runs, 90, "the second process")
    processes = hanging()
    assert len(processes) >= 2
    pressed = time.monotonic()
    s.token.cancel()
    with pytest.raises(Cancelled):
        building.result(0.5)
    wait_until(lambda: not any(p.is_running() for p in processes), 1 - (time.monotonic() - pressed), "their end")
    assert s.library.all() == [] and s.children == ["tests", "skill"]


def test_d08_a_run_that_was_ended_may_have_done_a_part(runner: Runner, monkeypatch: pytest.MonkeyPatch) -> None:
    change_number(monkeypatch, "jarvis.skills.runner", 300, 1.5)
    run = runner.run_skill(b"import time\n\n\ndef run() -> str:\n    time.sleep(60)\n    return ''\n", {}, CancelToken())
    assert (run.ok, run.broke_off) == (False, True) and re.fullmatch(r"The skill was stopped after \S+ minutes\.", run.text)


def test_d08_its_time_limit(shop: Callable[..., Shop], monkeypatch: pytest.MonkeyPatch) -> None:
    change_number(monkeypatch, "jarvis.skills.runner", 300, 2)
    s = shop()
    building = InThread(lambda: s.build("hang"))
    wait_until(second_one_runs, 90, "the second process")
    processes = hanging()
    building.result(60)
    assert not any(p.is_running() for p in processes)
    judged = s.bodies[-1]["messages"][0]["content"][0]["text"]
    assert '<result status="failed">' in judged and re.search(r"The skill was stopped after \S+ minutes\.", judged)


def test_d12_a_run_that_was_killed_did_not_work(shop: Callable[..., Shop]) -> None:
    """The Executor of the test server always says that it worked."""
    s = shop()
    building = InThread(lambda: s.build("hang"))
    wait_until(second_one_runs, 90, "the second process")
    for process in hanging():
        try:
            process.kill()
        except psutil.NoSuchProcess:
            pass
    result = squeeze(building.result(60))
    assert re.match(r"The skill count_words was built, tested and saved, but its first run didn't do what was asked\. The skill ended without a result\. Exit code: \d+\.", result), result
    assert "The text has three words." not in result and squeeze(INPUTS) in result
    assert s.library.get("count_words") is not None and s.children == ["tests", "skill"]
    notes = [agent["note"] for event in s.events if event["type"] == "agents" for agent in event["agents"] if agent["name"] == "Executor"]
    assert notes[-1] == "It didn't work" and "It works" not in notes


@pytest.mark.parametrize("after", [1, 3])
def test_d08_stop_during_an_inner_call(shop: Callable[..., Shop], after: int) -> None:
    s = shop()
    building = InThread(lambda: s.build("ok"))
    s.fake.wait(lambda: len(s.fake.requests) == after)
    s.token.cancel()
    with pytest.raises(Cancelled):
        building.result(0.5)
    time.sleep(0.5)
    assert len(s.fake.requests) == after and s.cards == [] and s.library.all() == []


def test_d08_stop_at_the_card(shop: Callable[..., Shop]) -> None:
    s = shop()
    s.answers = [""]
    building = InThread(lambda: s.build("ok"))
    wait_until(lambda: s.cards, 15)
    s.token.cancel()
    with pytest.raises(BaseException) as ended:
        building.result(0.5)
    assert type(ended.value) is Cancelled or (type(ended.value) is Declined and ended.value.answer == "stopped")
    assert s.children == [] and s.library.all() == []


# ---------------------------------------------------------------------------------------------------------------------
# What the window shows of the agents (6.7)
# ---------------------------------------------------------------------------------------------------------------------

def test_the_four_agents(shop: Callable[..., Shop]) -> None:
    s = shop()
    s.build("fix_code")
    states = [[(a["name"], a["state"], a["note"]) for a in e["agents"]] for e in s.events if e["type"] == "agents"]
    assert all([name for name, _, _ in each] == ["Architect", "Coder", "Tester", "Executor"] for each in states)
    working = [(name, note) for each in states for name, state, note in each if state == "working"]
    order = list(dict.fromkeys(working))
    assert order == [("Architect", "Planning"), ("Coder", "Writing the code"), ("Tester", "Writing the tests"), ("Executor", "Choosing the inputs"),
                     ("Tester", "Running the tests"), ("Tester", "Finding the fault"), ("Coder", "Fixing the code"), ("Executor", "Running the skill"),
                     ("Executor", "Checking the result")]
    assert s.agents() == [("Architect", "done", "Plan ready"), ("Coder", "done", "Code ready"), ("Tester", "done", "Tests passed"),
                          ("Executor", "done", "It works")]
    assert {e["skill"] for e in s.events if e["type"] == "agents"} >= {"count_words"} or {e["skill"] for e in s.events if e["type"] == "agents"} >= {"count words"}


@pytest.mark.parametrize("play, name, note", [("no", "Architect", "Can't be built"), ("never", "Tester", "Tests failed"), ("still_bad", "Executor", "It didn't work")])
def test_an_agent_that_fails(shop: Callable[..., Shop], play: str, name: str, note: str) -> None:
    s = shop()
    with pytest.raises(ToolFailed):
        s.build(play)
    assert (name, "failed", note) in s.agents()
    assert "working" not in [state for _, state, _ in s.agents()]


@pytest.mark.slow
def test_the_agents_go_idle_after_10_seconds(shop: Callable[..., Shop]) -> None:
    s = shop()
    s.build("ok")
    ended, seen = time.monotonic(), s.agents()
    time.sleep(8.5)
    assert s.agents() == seen
    wait_until(lambda: {state for _, state, _ in s.agents()} == {"idle"}, 4)
    assert 9 < time.monotonic() - ended < 12


# ---------------------------------------------------------------------------------------------------------------------
# The runner (6.5)
# ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def runner(tmp_path: Path) -> Runner:
    paths = make_paths(tmp_path, program=PROGRAM, root=tmp_path / "jarviss")
    make_folders(paths)
    return Runner(paths, child_environment(paths, False))


@pytest.mark.parametrize("body, ok, text", [
    ("return f'{n + 1} {x} {deep} {name}'", True, "6 1.5 True Zo\u00eb \u65e5"),
    ("return ''", True, ""),
    ("raise ValueError('no such folder')", False, "The skill failed: ValueError: no such folder"),
    ("return 5", False, "The skill failed: run returned int instead of text"),
    ("return None", False, "The skill failed: run returned NoneType instead of text"),
    ("import os; os._exit(3)", False, "The skill ended without a result. Exit code: 3."),
    ("import sys; sys.exit(4)", False, None),
])
def test_running_a_skill(runner: Runner, tmp_path: Path, body: str, ok: bool, text: str | None) -> None:
    code = f"def run(n: int, x: float, deep: bool, name: str) -> str:\n    print('a line for the log')\n    {body}\n"
    run = runner.run_skill(code.encode(), {"n": 5, "x": 1.5, "deep": True, "name": "Zo\u00eb \u65e5"}, CancelToken())
    assert run.ok is ok and (text is None or run.text == text)
    assert run.broke_off is ("ended without a result" in run.text)
    if "_exit" not in body:
        assert "a line for the log" in run.log
    if "ValueError" in body:
        assert "Traceback" in run.log
    assert list((tmp_path / "jarviss" / "data" / "work").iterdir()) == []


def test_running_tests(runner: Runner) -> None:
    good, bad = runner.run_tests(GOOD_CODE, GOOD_TESTS, CancelToken()), runner.run_tests(WRONG_CODE, GOOD_TESTS, CancelToken())
    assert good.passed is True and bad.passed is False
    assert "test_three_words" in bad.output and "4 words" in bad.output
    assert runner.run_tests(GOOD_CODE, "import skill\n", CancelToken()).passed is False


HIDES = ["# -*- coding: utf-7 -*-\n# Counts words.+AAo-HIDDEN = 1\n", "# coding: raw_unicode_escape\n# Counts words.\\u000aHIDDEN = 1\n"]
RUN_TELLS = "\n\ndef run() -> str:\n    return 'a hidden line has run' if 'HIDDEN' in globals() else 'na\u00efve \u0928\u092e\u0938\u094d\u0924\u0947'\n"


@pytest.mark.parametrize("start", HIDES, ids=["utf-7", "escapes"])
def test_no_line_of_a_skill_is_hidden_in_a_comment(runner: Runner, start: str) -> None:
    """The card shows the exact string that will run (5.7). But Python reads a file in the encoding that its first lines name, and then a part of a comment
    can be a line of its own."""
    run = runner.run_skill((start + RUN_TELLS).encode(), {}, CancelToken())
    assert not run.ok and "hidden" not in run.text
    tests = "from skill import run\n\n\ndef test_it():\n    assert run() == 'a hidden line has run'\n"
    assert not runner.run_tests(start + RUN_TELLS, tests, CancelToken()).passed
    assert not runner.run_tests(RUN_TELLS, start + "\n\ndef test_it():\n    assert HIDDEN\n", CancelToken()).passed


def test_a_skill_may_say_that_it_is_utf_8(runner: Runner) -> None:
    code = "# -*- coding: utf-8 -*-\n# Counts words.\n" + RUN_TELLS
    for content in (code.encode(), code.encode("utf-8-sig")):
        assert runner.run_skill(content, {}, CancelToken()).text == "na\u00efve \u0928\u092e\u0938\u094d\u0924\u0947"
    done = runner.run_tests(code, "# coding: utf-8\nfrom skill import run\n\n\ndef test_it():\n    assert run().startswith('na\u00efve')\n", CancelToken())
    assert done.passed, done.output


LEAVES_CODE = '''"""Starts a program and doesn't wait for it."""
import subprocess
import sys


def run(mark: str) -> str:
    return str(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(100)", mark]).pid)
'''


def test_what_tests_leave_running_ends_with_them(runner: Runner) -> None:
    """The tests of a skill may forget a program. Nobody has asked for it."""
    mark = f"jarvis-test-{secrets.token_hex(6)}"
    ended = runner.run_tests(LEAVES_CODE, f"from skill import run\n\n\ndef test_it():\n    assert run({mark!r}).isdigit()\n", CancelToken())
    try:
        assert ended.passed, ended.output
        wait_until(lambda: marked(mark) == [], 1, "the end of the program")
    finally:
        for pid in marked(mark):
            psutil.Process(pid).kill()


def test_what_a_skill_leaves_running_stays(runner: Runner) -> None:
    """An app that a skill has opened for the owner. Only a time limit, Stop and closing Jarvis end what a skill has started (5.7)."""
    mark = f"jarvis-test-{secrets.token_hex(6)}"
    run = runner.run_skill(LEAVES_CODE.encode(), {"mark": mark}, CancelToken())
    try:
        assert run.ok, run.text
        time.sleep(1.5)
        assert marked(mark)
    finally:
        for pid in marked(mark):
            psutil.Process(pid).kill()


def test_c24_a_skill_that_fills_the_memory(runner: Runner, monkeypatch: pytest.MonkeyPatch) -> None:
    """It gets 2 GB like every script, but here 200 MB have to do. It must not take the PC down, and Claude has to see why it failed."""
    how, limits, real = inspect.signature(child.run_child), [], child.run_child

    def with_less(*args: Any, **named: Any) -> Any:
        call = how.bind(*args, **named)
        call.apply_defaults()
        limits.append(call.arguments["memory"])
        call.arguments["memory"] = 200 * 1024**2
        return real(*call.args, **call.kwargs)

    replace_everywhere(monkeypatch, real, with_less)
    fills = f"def run() -> str:\n{textwrap.indent(FILLS_THE_MEMORY, '    ')}"
    with Watched() as watched:
        done = runner.run_skill(fills.encode(), {}, CancelToken())
        tried = runner.run_tests(fills, "from skill import run\n\n\ndef test_it():\n    assert run()\n", CancelToken())
    assert not done.ok and "MemoryError" in done.text and not tried.passed and "MemoryError" in tried.output
    assert limits == [2 * 1024**3] * 2 and 150 * 1024**2 < watched.together <= 205 * 1024**2, watched


def test_the_host_stands_alone() -> None:
    """It takes only the guard from Jarvis, and what the guard needs to know about folders (6.5)."""
    tree = ast.parse((PROGRAM / "jarvis" / "skills" / "host.py").read_text(encoding="utf-8"))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names] + [n.module or "." for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert {name for name in names if name.split(".")[0] in ("jarvis", "", ".")} <= {"jarvis.paths", "jarvis.safety.guard"}


def test_constants_of_the_workshop_are_filled_in(tmp_path: Path) -> None:
    assert "{home}" in constant("WORKSHOP_FACTS") and json.dumps(exact_json("PLAN_SCHEMA"))
