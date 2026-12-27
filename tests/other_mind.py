"""A made-up second maker of models. It knows nothing of Claude's library, and plays a script.

    mind = OtherMind([say("Good evening, sir."), use("open_app", name="Notepad"), refuse("no_model")])
    App(env, window=False, connect=lambda key, url: mind)
"""
from __future__ import annotations

import itertools
import threading
from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from typing import Any

from jarvis.brain.mind import BlockEnd, BlockStart, CallFailed, Item, Model, Reply, Request, TextDelta
from jarvis.cancel import CancelToken

_numbers = itertools.count(1)


@dataclass(frozen=True)
class Refusal:
    code: str


def say(text: str) -> Reply:
    return _reply([{"type": "text", "text": text}], "end_turn")


def use(name: str, **given: Any) -> Reply:
    return _reply([{"type": "tool_use", "id": f"call-{next(_numbers)}", "name": name, "input": given}], "tool_use")


def use_all(*calls: Reply) -> Reply:
    return _reply([block for call in calls for block in call.content], "tool_use")


def end(reason: str) -> Reply:
    return _reply([], reason)


def refuse(code: str) -> Refusal:
    return Refusal(code)


def _reply(content: list[dict[str, Any]], reason: str) -> Reply:
    return Reply(content, reason, "other-1", {"input_tokens": 1000, "output_tokens": 10}, None, 0.01)


class OtherMind:
    """script: what it answers, in order, or one list for each model. requests holds what it was asked."""

    def __init__(self, script: list[Reply | Refusal] | dict[str, list[Reply | Refusal]]) -> None:
        self.script = script
        self.requests: list[Request] = []
        self.checked: list[str] = []
        self.prepared: list[Request] = []
        self.missing: set[str] = set()              # models that check_model() doesn't find
        self.list: list[Model] | Refusal = refuse("offline")
        self.gate, self.slow = threading.Event(), threading.Event()     # while one isn't set, calls, or the questions about models, wait
        self.gate.set()
        self.slow.set()
        self.closed = 0

    def call(self, request: Request, token: CancelToken, on_item: Callable[[Item], None] | None = None) -> Reply:
        self.requests.append(replace(request, messages=[*request.messages]))
        self._wait(token, self.gate)
        script = self.script[request.model] if isinstance(self.script, dict) else self.script
        answer = script.pop(0)
        if isinstance(answer, Refusal):
            raise CallFailed(ConnectionError(), False, answer.code)
        for block in answer.content if on_item else []:
            token.check()
            on_item(BlockStart(block))
            if block["type"] == "text":
                on_item(TextDelta(block["text"]))
            on_item(BlockEnd(block))
        return replace(answer, model=request.model)

    def prepare(self, request: Request, token: CancelToken) -> Reply:
        self.prepared.append(request)
        token.check()
        return Reply([], "max_tokens", request.model, {}, None, 0.0)

    def check_model(self, model: str, token: CancelToken) -> None:
        self.checked.append(model)
        self._wait(token, self.slow)
        if model in self.missing:
            raise CallFailed(ConnectionError(), False, "no_model")

    def models(self, token: CancelToken, always: Collection[str] = ()) -> list[Model]:
        self._wait(token, self.slow)
        if isinstance(self.list, Refusal):
            raise CallFailed(ConnectionError(), False, self.list.code)
        return self.list

    def known_models(self) -> list[Model]:
        return [Model("claude-opus-5-6", "Opus 5.6", "Strong.", 0.13, 0.014), Model("claude-sonnet-5-6", "Sonnet 5.6", "Quicker.", 0.065, 0.007)]

    def close(self) -> None:
        self.closed += 1

    def _wait(self, token: CancelToken, gate: threading.Event) -> None:
        while not gate.wait(0.01):
            token.check()
        token.check()
