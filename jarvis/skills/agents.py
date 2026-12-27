"""The workshop's four agents. Each method is one call to Claude that has to answer in a fixed form."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from jarvis.brain.client import CallFailed
from jarvis.brain.problems import problem_from
from jarvis.errors import ToolFailed
from jarvis.reminders import spelled_out
from jarvis.skills import prompts
from jarvis.skills.library import SkillInput

if TYPE_CHECKING:
    from collections.abc import Callable

    from jarvis.brain.client import ClaudeClient, Reply
    from jarvis.brain.cost import Meter
    from jarvis.cancel import CancelToken
    from jarvis.paths import Paths
    from jarvis.settings import Settings
    from jarvis.skills.runner import SkillRun

MAX_TOKENS = 64_000
EFFORT = "high"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
TRIES = 2


@dataclass(frozen=True)
class Plan:
    feasible: bool
    reason: str
    name: str
    summary: str
    inputs: tuple[SkillInput, ...]
    approach: str
    packages: tuple[str, ...]
    files: str
    network: str
    apps: str
    test_ideas: tuple[str, ...]


@dataclass(frozen=True)
class Diagnosis:
    diagnosis: str
    at_fault: Literal["code", "tests"]
    instructions: str
    tests: str


@dataclass(frozen=True)
class Values:
    """What the Executor chose: a text for each input, and the names of those it couldn't know."""

    values: dict[str, str]
    missing: tuple[str, ...]


@dataclass(frozen=True)
class Verdict:
    worked: bool
    message: str
    change_needed: str


class Agents:
    def __init__(
        self,
        client: Callable[[], ClaudeClient],
        plain: Callable[[], bool],
        settings: Settings,
        meter: Meter,
        paths: Paths,
    ) -> None:
        self._client = client
        self._plain = plain
        self._model = settings.model
        self._meter = meter
        self._facts = prompts.workshop_facts(paths)
        self._notes = ""

    def plan(self, request: str, problem: str, token: CancelToken) -> Plan:
        message = _tagged("request", request)
        if problem:
            message += (
                f"\n\nYour last plan couldn't be used: {problem} Send the whole plan again with that put right."
            )
        answer = self._ask("Architect", prompts.ARCHITECT_PROMPT, prompts.PLAN_SCHEMA, message, token)
        lists = {
            "inputs": tuple(SkillInput(**item) for item in answer["inputs"]),
            "packages": tuple(answer["packages"]),
            "test_ideas": tuple(answer["test_ideas"]),
        }
        return Plan(**(answer | lists))

    def write_code(self, plan: Plan, token: CancelToken) -> str:
        return self._code(f"{_shown(plan)}\n\nWrite skill.py.", token)

    def fix_code(self, plan: Plan, code: str, reason: str, token: CancelToken) -> str:
        message = (
            f"{_shown(plan)}\n\n{_tagged('skill.py', code)}\n\n"
            f"This has to change: {reason} Send the complete corrected skill.py, and change only what that needs."
        )
        return self._code(message, token)

    def write_tests(self, plan: Plan, code: str, reason: str, token: CancelToken) -> str:
        """Without a reason of its own, the Tester gets what the Coder noted about the code."""
        message = f"{_shown(plan)}\n\n{_tagged('skill.py', code)}\n\nWrite test_skill.py."
        if reason or self._notes:
            message += f"\n\nTake this into account: {reason or self._notes}"
        return self._ask("Tester", prompts.TESTER_PROMPT, prompts.TESTS_SCHEMA, message, token)["tests"]

    def diagnose(self, plan: Plan, code: str, tests: str, output: str, token: CancelToken) -> Diagnosis:
        parts = [
            _shown(plan),
            _tagged("skill.py", code),
            _tagged("test_skill.py", tests),
            _tagged("output", output),
            "The tests failed. Decide what is wrong and put it right.",
        ]
        answer = self._ask("Tester", prompts.TESTER_PROMPT, prompts.DIAGNOSIS_SCHEMA, "\n\n".join(parts), token)
        return Diagnosis(**answer)

    def choose_inputs(self, request: str, plan: Plan, token: CancelToken) -> Values:
        inputs = json.dumps([asdict(known) for known in plan.inputs], ensure_ascii=False, indent=2)
        parts = [_now(), _tagged("request", request), _tagged("inputs", inputs), "Choose the inputs."]
        answer = self._ask("Executor", prompts.EXECUTOR_PROMPT, prompts.VALUES_SCHEMA, "\n\n".join(parts), token)
        return Values({item["name"]: item["value"] for item in answer["values"]}, tuple(answer["missing"]))

    def judge(self, request: str, plan: Plan, inputs: dict[str, str], run: SkillRun, token: CancelToken) -> Verdict:
        status = "returned" if run.ok else "failed"
        parts = [
            _now(),
            _tagged("request", request),
            _tagged("skill", f"{plan.name}: {plan.summary}"),
            _tagged("inputs", json.dumps(inputs, ensure_ascii=False, indent=2)),
            f'<result status="{status}">\n{run.text}\n</result>',
            _tagged("log", run.log),
            "Judge the result.",
        ]
        answer = self._ask("Executor", prompts.EXECUTOR_PROMPT, prompts.VERDICT_SCHEMA, "\n\n".join(parts), token)
        return Verdict(**answer)

    def _code(self, message: str, token: CancelToken) -> str:
        answer = self._ask("Coder", prompts.CODER_PROMPT, prompts.CODE_SCHEMA, message, token)
        self._notes = answer["notes"].strip()
        return answer["code"]

    def _ask(self, role: str, prompt: str, schema: dict[str, Any], message: str, token: CancelToken) -> dict[str, Any]:
        """Makes the call, and once more when the answer isn't in the form it has to have."""
        request: dict[str, Any] = {
            "model": self._model,
            "max_tokens": MAX_TOKENS,
            "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": schema}},
            "system": [{"type": "text", "text": f"{prompt}\n\n{self._facts}"}],
            "messages": [{"role": "user", "content": [{"type": "text", "text": message}]}],
        }
        if not self._plain():
            request |= {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        for _ in range(TRIES):
            answer = self._answer(role, request, schema, token)
            if answer is not None:
                return answer
        raise ToolFailed(f"The {role} gave an answer Jarvis couldn't read.")

    def _answer(
        self, role: str, request: dict[str, Any], schema: dict[str, Any], token: CancelToken
    ) -> dict[str, Any] | None:
        """Makes one call. None means that the answer can't be read, which is worth another try."""
        try:
            reply = self._client().call(request, token)
        except CallFailed as failed:
            raise ToolFailed(problem_from(failed, first_call=True, model=self._model).text) from failed
        self._meter.add(reply)
        if reply.stop_reason == "refusal":
            raise ToolFailed(f"A safety check stopped the {role}, so the skill wasn't built.")
        if reply.stop_reason == "max_tokens":
            raise ToolFailed(f"The {role}'s answer was too long and was cut off.")
        if reply.stop_reason not in ("end_turn", "schema_enforcement_failed"):
            raise ToolFailed(f"The {role}'s answer ended too early.")
        return _read_answer(reply, schema) if reply.stop_reason == "end_turn" else None


def _read_answer(reply: Reply, schema: dict[str, Any]) -> dict[str, Any] | None:
    texts = [block["text"] for block in reply.content if block["type"] == "text"]
    try:
        answer = json.loads(texts[-1]) if texts else None
    except ValueError:
        return None
    if not _fits(answer, schema):
        return None
    return {name: answer[name] for name in schema["required"]}


def _fits(value: Any, schema: dict[str, Any]) -> bool:
    """Whether a value has the form that a schema of the workshop asks for."""
    if schema["type"] == "object":
        return isinstance(value, dict) and all(
            name in value and _fits(value[name], schema["properties"][name]) for name in schema["required"]
        )
    if schema["type"] == "array":
        return isinstance(value, list) and all(_fits(item, schema["items"]) for item in value)
    if schema["type"] == "boolean":
        return isinstance(value, bool)
    return isinstance(value, str) and value in schema.get("enum", [value])


def _tagged(tag: str, text: str) -> str:
    return f"<{tag}>\n{text}\n</{tag}>"


def _shown(plan: Plan) -> str:
    return _tagged("plan", json.dumps(asdict(plan), ensure_ascii=False, indent=2))


def _now() -> str:
    return f"Now: {spelled_out(datetime.now())}"
