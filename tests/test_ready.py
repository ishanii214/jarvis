"""jarvis/brain/ready.py: a connection is open and Claude has read the instructions before the owner asks for something. When that happens, what it costs, and that nobody ever notices when it fails."""
from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest

from fake_claude import FakeClaude
from helpers import wait_until
from jarvis.brain.claude.client import ClaudeClient
from jarvis.brain.claude.wire import to_wire, to_wire_ahead
from jarvis.brain.cost import Meter
from jarvis.brain.mind import CallFailed, Reply, Request
from jarvis.brain.ready import CONNECTION_LASTS, OWNER_IS_AWAY, READ_AGAIN_AFTER, Ready
from jarvis.cancel import CancelToken

TOOLS = [{"name": "open_app", "description": "Opens an app.", "input_schema": {"type": "object", "properties": {}}}]
FRONT = Request("claude-opus-5-6", "medium", "You are Jarvis.", [], TOOLS, web=True, notes=True, shorten="Sum it up.", keep=60)


class Mind:
    """Writes down what is wanted of it. problem: what goes wrong from now on."""

    def __init__(self) -> None:
        self.done: list[Any] = []
        self.problem: str | None = None
        self.gate = threading.Event()
        self.gate.set()

    def prepare(self, request: Request, token: CancelToken) -> Reply:
        self._do(request)
        return Reply([], "max_tokens", request.model, {}, None, 0.14)

    def check_model(self, model: str, token: CancelToken) -> None:
        self._do(model)

    def _do(self, what: Any) -> None:
        self.done.append(what)
        self.gate.wait(5)
        if self.problem:
            raise CallFailed(ConnectionError(), False, self.problem)


class Bench:
    def __init__(self) -> None:
        self.time = 1000.0
        self.front: Request | None = FRONT
        self.mind, self.meter = Mind(), Meter()
        self.ready = Ready(lambda: self.front, self.meter, lambda: self.time)
        self.ready.start()

    def goes_by(self, seconds: float) -> None:
        self.time += seconds
        with self.ready._changed:
            self.ready._changed.notify_all()

    def does(self, *expected: Any) -> None:
        """Just that, and nothing more in the next moment."""
        wait_until(lambda: len(self.mind.done) >= len(expected), 3, f"{len(expected)} calls")
        time.sleep(0.05)
        assert self.mind.done == list(expected)
        self.mind.done.clear()


@pytest.fixture
def b() -> Iterator[Bench]:
    bench = Bench()
    yield bench
    bench.ready.stop()
    bench.ready.threads[0].join(3)
    assert not bench.ready.threads[0].is_alive()


def test_it_reads_as_soon_as_there_is_a_key(b: Bench) -> None:
    b.ready.expect()
    b.does()
    b.ready.set_client(b.mind)
    b.does(FRONT)
    assert b.meter.total == 0.14, "it has a price, so the owner sees it"
    b.ready.expect()
    b.does()


def test_before_there_are_tools_it_waits(b: Bench) -> None:
    b.front = None
    b.ready.set_client(b.mind)
    b.does()
    b.front = FRONT
    b.ready.expect()
    b.does(FRONT)


def test_when_the_owner_calls_after_a_while_only_the_connection_is_opened(b: Bench) -> None:
    b.ready.set_client(b.mind)
    b.does(FRONT)
    b.goes_by(CONNECTION_LASTS + 1)
    b.does()
    b.ready.expect()
    b.does("claude-opus-5-6")
    b.ready.expect()
    b.does()


def test_as_long_as_the_owner_is_there_it_stays_at_hand(b: Bench) -> None:
    b.ready.set_client(b.mind)
    b.does(FRONT)
    b.goes_by(READ_AGAIN_AFTER)
    b.does(FRONT)
    b.goes_by(READ_AGAIN_AFTER)
    b.does(FRONT)
    b.goes_by(READ_AGAIN_AFTER)
    b.does()
    b.goes_by(OWNER_IS_AWAY)
    b.does()
    b.ready.expect()
    b.does(FRONT)


def test_a_request_does_it_all_by_itself(b: Bench) -> None:
    b.ready.set_client(b.mind)
    b.does(FRONT)
    b.goes_by(READ_AGAIN_AFTER - 10)
    b.ready.is_asked(replace(FRONT, messages=[{"role": "user", "content": "Hello."}], container="c-1"))
    b.goes_by(20)
    b.ready.expect()
    b.does()


def test_another_beginning_is_read_anew(b: Bench) -> None:
    b.ready.set_client(b.mind)
    b.does(FRONT)
    for b.front in (replace(FRONT, system="You are Jarvis. The owner likes tea."), replace(FRONT, model="claude-sonnet-5-6"), replace(FRONT, effort="low")):
        b.ready.expect()
        b.does(b.front)


def test_after_a_stop_there_is_a_connection_again(b: Bench) -> None:
    b.ready.set_client(b.mind)
    b.does(FRONT)
    b.ready.was_cut_off()
    b.does("claude-opus-5-6")


@pytest.mark.parametrize("problem", ["offline", "no_credit", "bad_request"])
def test_a_failure_is_left_to_the_request(b: Bench, problem: str) -> None:
    b.mind.problem = problem
    b.ready.set_client(b.mind)
    b.does(FRONT)
    b.goes_by(READ_AGAIN_AFTER)
    b.does()
    b.mind.problem = None
    b.ready.expect()
    b.does(FRONT)
    assert b.meter.total == 0.14


def test_without_a_key_it_does_nothing(b: Bench) -> None:
    b.ready.set_client(b.mind)
    b.does(FRONT)
    b.ready.set_client(None)
    b.goes_by(READ_AGAIN_AFTER)
    b.ready.expect()
    b.does()


# ---------------------------------------------------------------------------------------------------------------------
# What Claude gets
# ---------------------------------------------------------------------------------------------------------------------

def test_the_beginning_is_the_same_to_the_letter() -> None:
    real = to_wire(replace(FRONT, messages=[{"role": "user", "content": [{"type": "text", "text": "Hello."}]}]))
    ahead = to_wire_ahead(FRONT)
    assert ahead["max_tokens"] == 0 and "cache_control" not in ahead and "container" not in ahead
    same = ("model", "system", "tools", "output_config", "thinking", "fallbacks", "betas", "context_management")
    assert {name: ahead[name] for name in same} == {name: real[name] for name in same}
    assert ahead["system"][0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}


def test_the_connection_is_used_again() -> None:
    with FakeClaude() as fake:
        client, token = ClaudeClient(fake.key, fake.url), CancelToken()
        assert client.prepare(FRONT, token).content == []
        assert len(fake._server.connections) == 1
        client.check_model("claude-opus-5-6", token)
        request = replace(FRONT, messages=[{"role": "user", "content": [{"type": "text", "text": "Good evening"}]}])
        assert client.call(request, token).content
        assert len(fake._server.connections) == 1, "one connection for all three"
        assert len(fake.prepared) == 1 and len(fake.requests) == 2 and fake.violations == []
        client.close()
