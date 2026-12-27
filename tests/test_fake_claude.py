"""Proof that the fake Claude can be trusted, with the real `anthropic` package on the other side.

A correct client gets through every scenario, and every rule of docs/SPEC.md, 11.5, refuses requests that are broken in
exactly one place, while the same request without that change is accepted.
"""
from __future__ import annotations

import base64
import copy
import http.client
import io
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import anthropic
import pytest
from PIL import Image

import fake_claude
from fake_claude import EXTRA_SCENARIOS, SCENARIOS, FakeClaude

Body = dict[str, Any]
EXTRAS = {
    "thinking": {"type": "adaptive", "display": "updates"},
    "betas": [fake_claude.FALLBACK_BETA, fake_claude.COMPACT_BETA, fake_claude.UPDATES_BETA],
    "fallbacks": "default",
    "context_management": {"edits": [{"type": "compact_20260112", "trigger": {"type": "input_tokens", "value": 60000}}]},
}
SERVER_TOOLS = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 8},
                {"type": "web_fetch_20260318", "name": "web_fetch"}]


def tool(name: str) -> Body:
    return {"name": name, "description": f"This is {name}.", "eager_input_streaming": True,
            "input_schema": {"type": "object", "properties": {}, "additionalProperties": True}}


TOOLS = [tool(n) for n in ("system_info", "list_reminders", "read_clipboard", "look_at_screen", "open_app", "volume", "run_powershell")]


class Talk:
    """A correct client, as small as it can be: sections 3.1 to 3.7 of the spec without a window, cards and texts."""

    def __init__(self, fake: FakeClaude, plain: bool = False) -> None:
        self.client = anthropic.Anthropic(api_key=fake.key, base_url=fake.url, max_retries=1)
        self.plain = plain
        self.messages: list[Body] = []
        self.container = ""
        self.replies: list[Any] = []

    def call(self) -> Any:
        extras = {} if self.plain else EXTRAS
        if self.container:
            extras = {**extras, "container": self.container}
        hour = {"type": "ephemeral", "ttl": "1h"}
        ended = False
        with self.client.beta.messages.stream(
                model="claude-opus-5-6", max_tokens=64000, output_config={"effort": "medium"}, cache_control=hour,
                system=[{"type": "text", "text": "You are a test.", "cache_control": hour}],
                tools=TOOLS + ([] if self.plain else SERVER_TOOLS), messages=self.messages, **extras) as stream:
            for event in stream:
                ended = ended or event.type == "message_stop"
            reply = stream.get_final_message()
        if not ended:
            raise EOFError("no message_stop")
        self.replies.append(reply)
        return reply

    def ask(self, words: str, stop_at_tools: bool = False) -> str:
        """Sends words and does what the replies ask for. The answer says how it ended: a stop reason or an error."""
        self.messages.append({"role": "user", "content": [{"type": "text", "text": "<context>\nInput: typed\n</context>"},
                                                          {"type": "text", "text": words}]})
        for _ in range(8):
            try:
                reply = self.call()
            except (anthropic.APIError, ValueError, EOFError) as e:
                self.close()
                return getattr(e, "type", None) or type(e).__name__
            content = [b.to_dict() for b in reply.content]
            if reply.stop_reason == "refusal":
                self.messages[-1:] = [{"role": "user", "content": "(Note from the app.)"}, {"role": "assistant", "content": "Understood."}]
                return "refusal"
            if reply.stop_reason not in ("end_turn", "stop_sequence", "tool_use", "pause_turn", "compaction"):
                self.close()
                return str(reply.stop_reason)
            wanted = {"end_turn": False, "tool_use": True}.get(reply.stop_reason)
            if wanted is not None and wanted != any(b["type"] == "tool_use" for b in content):
                self.close()
                return "mismatch"
            self.messages.append({"role": "assistant", "content": self.to_send_back(content)})
            self.container = reply.container.id if reply.container else self.container
            if reply.stop_reason in ("end_turn", "stop_sequence"):
                return reply.stop_reason
            if reply.stop_reason == "tool_use":
                asked = [b for b in self.messages[-1]["content"] if b["type"] == "tool_use"]
                self.messages.append({"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": b["id"], "content": [{"type": "text", "text": f"{b['name']} is fine"}]}
                    for b in asked]})
                if stop_at_tools:
                    self.close()
                    return "stopped"
        self.close()
        return "limit"

    @staticmethod
    def to_send_back(content: list[Body]) -> list[Body]:
        if any(b["type"] == "fallback" for b in content):
            last = max(i for i, b in enumerate(content) if b["type"] == "fallback")
            done = {b.get("tool_use_id") for b in content}
            content = [b for i, b in enumerate(content) if i >= last or not (
                b["type"] in ("thinking", "redacted_thinking", "connector_text", "tool_use")
                or (b["type"] == "server_tool_use" and b["id"] not in done))]
        return [b for b in content if b["type"] != "text" or b["text"].strip()]

    def close(self) -> None:
        """3.5: an unfinished server tool call can't stay, so everything from its message on goes. That is repeated, because
        with a chain of paused turns the message before then lacks the result of its own search."""
        while (cut := self.first_unfinished()) is not None:
            del self.messages[cut:]
        self.messages.append({"role": "assistant", "content": [{"type": "text", "text": "(This reply was cut off.)"}]})

    def first_unfinished(self) -> int | None:
        blocks = [(i, b) for i, m in enumerate(self.messages) if m["role"] == "assistant" for b in m["content"] if isinstance(b, dict)]
        done = {b.get("tool_use_id") for _, b in blocks}
        return next((i for i, b in blocks if b["type"] == "server_tool_use" and b["id"] not in done), None)

    def last_text(self) -> str:
        return "".join(b.text for b in self.replies[-1].content if b.type == "text")


@pytest.fixture(autouse=True)
def no_outside_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing from this PC may reach the SDK: no key and no address."""
    import os
    for name in os.environ:
        if name.upper().startswith("ANTHROPIC"):
            monkeypatch.delenv(name)


@pytest.fixture
def fake() -> Iterator[FakeClaude]:
    with FakeClaude() as server:
        yield server


# ---------------------------------------------------------------------------------------------------------------------
# A correct client gets through
# ---------------------------------------------------------------------------------------------------------------------

# scenario: how the request ends for a client that does everything right, and the number of its calls
ENDINGS = {
    "text": ("end_turn", 1), "note": ("end_turn", 2), "markdown": ("end_turn", 1), "slow": ("end_turn", 1), "empty": ("end_turn", 1),
    "two_tools": ("end_turn", 2), "three_cards": ("end_turn", 2), "bad_args": ("end_turn", 2), "bad_json": ("ValueError", 1),
    "mixed": ("end_turn", 2), "pause": ("end_turn", 3), "pause_forever": ("limit", 8), "search": ("end_turn", 1),
    "refuse": ("refusal", 1), "refuse_late": ("refusal", 1), "refuse_tool": ("refusal", 1), "too_long": ("max_tokens", 1),
    "server_timeout": ("server_timeout", 1), "context_full": ("model_context_window_exceeded", 1), "strange": ("something_new", 1),
    "fallback_first": ("end_turn", 1), "fallback_mid": ("end_turn", 2), "fallback_sticky": ("end_turn", 1), "compact": ("end_turn", 1),
    "compact_empty": ("end_turn", 1), "cut": ("APIConnectionError", 1), "cut_early": ("APIConnectionError", 1), "no_stop": ("EOFError", 1),
    "event_error": ("overloaded_error", 1), "status_400": ("invalid_request_error", 1), "status_401": ("authentication_error", 1),
    "status_402": ("billing_error", 1), "status_403": ("permission_error", 1), "status_404": ("not_found_error", 1),
    "status_413": ("request_too_large", 1), "status_429": ("rate_limit_error", 2), "status_500": ("api_error", 2),
    "status_504": ("timeout_error", 2), "status_529": ("overloaded_error", 2), "status_spend": ("rate_limit_error", 2),
    "status_hold": ("invalid_request_error", 1), "once_500": ("end_turn", 2), "loop": ("limit", 8),
    # the ones that 11.6 doesn't have
    "long": ("end_turn", 1), "big": ("end_turn", 1), "agree": ("end_turn", 2), "once_cut": ("APIConnectionError", 1), "filter": ("end_turn", 1),
    "note_cut": ("end_turn", 2), "done_silently": ("end_turn", 2), "compact_stop": ("end_turn", 2), "stop_sequence": ("stop_sequence", 1),
    "none": ("None", 1), "schema": ("schema_enforcement_failed", 1), "mismatch": ("mismatch", 1), "no_call": ("mismatch", 1),
    "half_stop": ("EOFError", 1), "hindi_card": ("end_turn", 2),
}
SEPARATE = {"strict", "headers", "stall", "mixed_stop"}


def test_no_scenario_is_forgotten() -> None:
    assert set(ENDINGS) | SEPARATE == set(SCENARIOS) | set(EXTRA_SCENARIOS)
    table = (Path(__file__).parents[1] / "docs" / "SPEC.md").read_text(encoding="utf-8")
    table = table.split("### 11.6 The scenarios")[1].split("`error.details.error_code` carries")[0]
    named: set[str] = set()
    for row in re.findall(r"^\| (`.*?) \|", table, re.M):
        for name in re.findall(r"`(\w+)`", row.split("(")[0] if row.startswith("`server") else row):
            named.add("status" + name if name.startswith("_") else name)
    named -= {"something_new", "enforced_spend_limit_reached", "organization_on_hold"}
    assert named == set(SCENARIOS)


@pytest.mark.parametrize("name", [pytest.param(n, marks=pytest.mark.slow) if n in ("slow", "long") else n for n in ENDINGS])
def test_correct_client_gets_through(fake: FakeClaude, name: str) -> None:
    talk = Talk(fake)
    ending, requests = ENDINGS[name]
    assert talk.ask("say Hello") == "end_turn"
    before = len(fake.requests)
    assert talk.ask(f"play {name}") == ending
    assert len(fake.requests) - before == requests
    assert talk.ask("say again") == "end_turn"
    assert talk.last_text() == "again"
    assert talk.ask("call system_info ;; list_reminders") == "end_turn"
    assert talk.last_text() == "Finished.\n\nsystem_info is fine\n\nlist_reminders is fine"
    assert fake.violations == []
    if name != "bad_json":                  # there, the SDK itself leaves the stream at the input it can't read
        assert fake.hung_up == 0


def test_all_scenarios_in_one_conversation(fake: FakeClaude) -> None:
    """The replies of one scenario stay in the history of the next, so the rules have to hold for all of them together."""
    talk = Talk(fake)
    for name in [n for n in ENDINGS if n not in ("slow", "long") and not n.startswith("status_")]:
        assert talk.ask(f"play {name}") == ENDINGS[name][0], name
    assert talk.ask("say again") == "end_turn"
    assert fake.violations == []


def test_strict_needs_plain_mode(fake: FakeClaude) -> None:
    talk = Talk(fake)
    assert talk.ask("play strict") == "invalid_request_error"
    plain = Talk(fake, plain=True)
    assert plain.ask("play strict") == "end_turn"
    assert plain.last_text().startswith("This is the first paragraph, boss.")
    assert plain.ask("say again") == "end_turn"
    assert fake.violations == []


def test_mixed_stop_at_the_card(fake: FakeClaude) -> None:
    talk = Talk(fake)
    assert talk.ask("play mixed_stop", stop_at_tools=True) == "stopped"
    assert talk.ask("say again") == "end_turn"
    assert fake.violations == []


@pytest.mark.parametrize("name, words", [("headers", ""), ("stall", "Working on it."), ("slow", "001, 002, 003, ")])
def test_leaving_a_stream_is_noticed(fake: FakeClaude, name: str, words: str) -> None:
    """The client leaves after the first words, or, when none come, after its own time limit."""
    client = anthropic.Anthropic(api_key=fake.key, base_url=fake.url, max_retries=0, timeout=0.5)
    seen = ""
    try:
        with client.messages.stream(model="claude-opus-5-6", max_tokens=100, messages=[{"role": "user", "content": f"play {name}"}]) as stream:
            for piece in stream.text_stream:
                seen += piece
                if seen == words:
                    break
    except anthropic.APITimeoutError:
        assert name == "headers"
    assert seen == words
    fake.wait(lambda: fake.hung_up == 1, 2)
    assert len(fake.requests) == 1


def test_stop_is_quick_and_closes_streams(fake: FakeClaude) -> None:
    client = anthropic.Anthropic(api_key=fake.key, base_url=fake.url, max_retries=0)
    with client.messages.stream(model="claude-opus-5-6", max_tokens=100, messages=[{"role": "user", "content": "play stall"}]) as stream:
        next(iter(stream.text_stream))
        started = time.monotonic()
        fake.stop()
        with pytest.raises(anthropic.APIConnectionError):
            stream.get_final_message()
    assert time.monotonic() - started < 1
    assert fake.hung_up == 0


def test_stop_without_start() -> None:
    FakeClaude().stop()


# ---------------------------------------------------------------------------------------------------------------------
# What the replies look like
# ---------------------------------------------------------------------------------------------------------------------

def post(fake: FakeClaude, body: Any, headers: dict[str, str]) -> tuple[int, bytes]:
    """Sends a request without the SDK, which would refuse to send some of the broken ones."""
    connection = http.client.HTTPConnection(fake.url.removeprefix("http://"), timeout=20)
    try:
        connection.request("POST", "/v1/messages?beta=true", body if isinstance(body, bytes) else json.dumps(body), headers)
        answer = connection.getresponse()
        return answer.status, answer.read()
    finally:
        connection.close()


def events_of(fake: FakeClaude, words: str, betas: str = fake_claude.COMPACT_BETA) -> list[Body]:
    headers = {"authorization": f"Bearer {fake.key}", "anthropic-version": "2026-10-21", **({"anthropic-beta": betas} if betas else {})}
    body = {"model": "claude-opus-5-6", "max_tokens": 100, "stream": True, "messages": [{"role": "user", "content": words}]}
    status, data = post(fake, body, headers)
    assert status == 200
    events = []
    for part in data.decode().strip().split("\n\n"):
        name, value = part.split("\n")
        events.append(json.loads(value.removeprefix("data: ")))
        assert name == f"event: {events[-1]['type']}"
    return events


def test_normal_reply(fake: FakeClaude) -> None:
    events = events_of(fake, "play text")
    kinds = [e["type"] for e in events]
    assert kinds[:5] == ["message_start", "ping", "content_block_start", "content_block_delta", "content_block_stop"]
    assert kinds[-3:] == ["content_block_stop", "message_delta", "message_stop"]
    assert events[2]["content_block"] == {"type": "thinking", "thinking": "", "signature": ""}
    assert events[3]["delta"]["type"] == "signature_delta" and len(events[3]["delta"]["signature"]) == 64
    pieces = [e["delta"]["text"] for e in events if e["type"] == "content_block_delta" and e["delta"]["type"] == "text_delta"]
    assert {len(p) for p in pieces[:-1]} == {8}
    assert "".join(pieces) == "This is the first paragraph, boss. It is spoken.\n\nThis is the second paragraph. It is only shown."
    assert events[-2]["delta"] == {"stop_reason": "end_turn", "stop_sequence": None}
    assert events[-2]["usage"]["iterations"] == [{
        "type": "message", "model": "claude-opus-5-6", "input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 10000,
        "cache_creation_input_tokens": 5000, "cache_creation": {"ephemeral_5m_input_tokens": 2000, "ephemeral_1h_input_tokens": 3000}}]


def test_no_iterations_without_the_compaction_beta(fake: FakeClaude) -> None:
    events = events_of(fake, "play text", betas="")
    assert "iterations" not in events[-2]["usage"]
    assert events[0]["message"]["usage"]["cache_creation"] == {"ephemeral_5m_input_tokens": 2000, "ephemeral_1h_input_tokens": 3000}
    assert {k: v for k, v in events[-2]["usage"].items()} == {
        "input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 10000, "cache_creation_input_tokens": 5000}


def test_every_reply_has_split_cache_writes(fake: FakeClaude) -> None:
    for words in ("say x", "play search", "play fallback_first", "play compact", "play fallback_mid"):
        for entry in events_of(fake, words)[-2]["usage"]["iterations"]:
            if entry["type"] == "compaction":
                assert "model" not in entry
            else:
                assert sum(entry["cache_creation"].values()) == entry["cache_creation_input_tokens"]
                assert entry["model"] in fake_claude.MODELS


@pytest.mark.slow
def test_slow_has_200_pieces(fake: FakeClaude) -> None:
    started = time.monotonic()
    pieces = [e for e in events_of(fake, "play slow") if e.get("delta", {}).get("type") == "text_delta"]
    assert len(pieces) == 200
    assert 10 <= time.monotonic() - started < 13


def test_search_is_what_the_table_says(fake: FakeClaude) -> None:
    talk = Talk(fake)
    talk.ask("play search")
    reply = talk.replies[-1]
    assert [b.type for b in reply.content] == ["thinking", "server_tool_use", "web_search_tool_result", "text", "text", "text", "text"]
    assert len(reply.content[2].content) == 3
    assert [c.url for b in reply.content if b.type == "text" for c in b.citations or []] == [
        "https://trains.example/leeds", "https://www.station.example/map"]
    assert reply.container.id == "container_test"
    assert reply.usage.server_tool_use.web_search_requests == 2
    talk.ask("say again")
    assert "container" not in fake.requests[0]["body"]
    assert fake.requests[1]["body"]["container"] == "container_test"


def test_fallback_and_compaction_pieces(fake: FakeClaude) -> None:
    talk = Talk(fake)
    talk.ask("play fallback_mid")
    first = talk.replies[0]
    assert [b.type for b in first.content] == ["thinking", "text", "connector_text", "tool_use", "server_tool_use", "fallback", "thinking",
                                               "text", "tool_use"]
    assert first.model == "claude-opus-4-8"
    assert first.content[5].to_dict() == {"type": "fallback", "from": {"model": "claude-opus-5-6"}, "to": {"model": "claude-opus-4-8"},
                                          "trigger": {"type": "refusal", "category": "cyber"}}
    assert [u.type for u in first.usage.iterations] == ["message", "fallback_message"]
    talk.ask("play compact")
    assert talk.replies[-1].content[0].content == "The owner asked for the time. Nothing is open."
    assert talk.replies[-1].usage.iterations[0].to_dict() == {
        "type": "compaction", "input_tokens": 61000, "output_tokens": 900, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    talk.ask("play compact_empty")
    assert talk.replies[-1].content[0].content is None


def test_the_owners_words(fake: FakeClaude) -> None:
    talk = Talk(fake)
    talk.ask("say one\\ntwo")
    assert talk.last_text() == "one\ntwo"
    talk.ask("Good evening")
    assert talk.last_text() == "You said: Good evening\n\nThis is the test server."
    talk.ask("Read my clipboard, please.")
    assert [(b.name, b.input) for b in talk.replies[-2].content if b.type == "tool_use"] == [("read_clipboard", {})]
    talk.ask("Run a script.")
    script = next(b for b in talk.replies[-2].content if b.type == "tool_use")
    assert (script.name, script.input["script"]) == ("run_powershell", "Get-Date")
    talk.ask("Tell me a story.")
    first = talk.last_text().split("\n\n")[0]
    assert len(re.findall(r"[^.]+\.", first)) == 3
    talk.ask('call open_app {"name": "Word"} ;; volume {"action": "get"}')
    assert [(b.name, b.input) for b in talk.replies[-2].content if b.type == "tool_use"] == [("open_app", {"name": "Word"}),
                                                                                            ("volume", {"action": "get"})]
    assert fake.violations == []


@pytest.mark.parametrize("name, code", [("status_spend", "enforced_spend_limit_reached"), ("status_hold", "organization_on_hold")])
def test_error_codes(fake: FakeClaude, name: str, code: str) -> None:
    client = anthropic.Anthropic(api_key=fake.key, base_url=fake.url, max_retries=0)
    with pytest.raises(anthropic.APIStatusError) as caught:
        client.messages.stream(model="claude-opus-5-6", max_tokens=9, messages=[{"role": "user", "content": f"play {name}"}]).__enter__()
    assert caught.value.body["error"]["details"]["error_code"] == code
    assert type(caught.value) is {"status_spend": anthropic.EnforcedSpendLimitReachedError, "status_hold": anthropic.OrganizationOnHoldError}[name]


# ---------------------------------------------------------------------------------------------------------------------
# Every rule refuses what it should
# ---------------------------------------------------------------------------------------------------------------------

def picture(kind: str) -> str:
    data = io.BytesIO()
    Image.new("RGB", (40, 30), "navy").save(data, kind)
    return base64.b64encode(data.getvalue()).decode()


def image(kind: str, data: str) -> Body:
    return {"type": "image", "source": {"type": "base64", "media_type": f"image/{kind}", "data": data}}


def words(value: str) -> Body:
    return {"type": "text", "text": value}


def user(*blocks: Body) -> Body:
    return {"role": "user", "content": list(blocks)}


def at(body: Body, *kinds: str) -> int:
    """The index of the first reply that holds all these kinds of blocks."""
    return next(i for i, m in enumerate(body["messages"])
                if m["role"] == "assistant" and set(kinds) <= {b["type"] for b in m["content"]})


def last_words(body: Body) -> Body:
    return body["messages"][-1]["content"][-1]


def schema(**changes: Any) -> Body:
    return {"type": "json_schema", "schema": {"type": "object", "additionalProperties": False, "required": ["a"],
                                              "properties": {"a": {"type": "string"}}, **changes}}


@pytest.fixture(scope="module")
def recorded() -> Iterator[tuple[FakeClaude, Body, dict[str, str]]]:
    """A correct conversation in which every kind of reply has occurred, as its last request. `say \\n` gets a blank text."""
    with FakeClaude() as server:
        talk = Talk(server)
        for order in ("play two_tools", "play search", "play fallback_mid", "play mixed", "play pause", "play compact", "say \\n", "say again"):
            assert talk.ask(order) == "end_turn"
        request = server.requests[-1]
        keep = ("authorization", "anthropic-version", "anthropic-beta", "content-type")
        assert server.violations == []
        yield server, request["body"], {k: v for k, v in request["headers"].items() if k in keep}


Change = Callable[[Body, dict[str, str]], Any]


def after_pause(b: Body, *more: Body) -> None:
    """The conversation up to the first paused reply, and then these messages."""
    i = next(i for i, m in enumerate(b["messages"]) if m["role"] == "assistant"
             and [x["type"] for x in m["content"]] == ["thinking", "server_tool_use"])
    b["messages"][i + 1:] = more


def after_mixed(b: Body, *more: Body) -> None:
    i = at(b, "server_tool_use", "tool_use")
    b["messages"][i + 2:] = more


def edit(b: Body, kind: str, change: Callable[[list[Body]], Any]) -> None:
    change(b["messages"][at(b, kind)]["content"])


BROKEN: list[tuple[str, str, Change]] = [
    ("R1", "no key", lambda b, h: h.pop("authorization")),
    ("R1", "wrong key", lambda b, h: h.update(authorization="Bearer sk-ant-wrong")),
    ("R1", "wrong x-api-key", lambda b, h: (h.pop("authorization"), h.update({"x-api-key": "sk-ant-wrong"}))),
    ("R2", "no version", lambda b, h: h.pop("anthropic-version")),
    ("R3", "unknown beta", lambda b, h: h.update({"anthropic-beta": h["anthropic-beta"] + ",context-1m-2025-08-07"})),
    ("R3", "old date", lambda b, h: h.update({"anthropic-beta": h["anthropic-beta"].replace("2026-07-01", "2026-06-01")})),
    ("R4", "no model", lambda b, h: b.pop("model")),
    ("R4", "no max_tokens", lambda b, h: b.pop("max_tokens")),
    ("R4", "no messages", lambda b, h: b.pop("messages")),
    ("R4", "unknown field", lambda b, h: b.update(betas=["x"])),
    ("R4", "max_tokens 0", lambda b, h: b.update(max_tokens=0)),
    ("R4", "max_tokens 128001", lambda b, h: b.update(max_tokens=128_001)),
    ("R4", "max_tokens as text", lambda b, h: b.update(max_tokens="64000")),
    ("R4", "stream false", lambda b, h: b.update(stream=False)),
    ("R4", "stream missing", lambda b, h: b.pop("stream")),
    ("R4", "unknown model", lambda b, h: b.update(model="claude-opus-9")),
    ("R5", "temperature", lambda b, h: b.update(temperature=1.0)),
    ("R5", "top_p", lambda b, h: b.update(top_p=0.9)),
    ("R5", "top_k", lambda b, h: b.update(top_k=5)),
    ("R5", "thinking disabled", lambda b, h: b.update(thinking={"type": "disabled"})),
    ("R5", "thinking enabled", lambda b, h: b.update(thinking={"type": "enabled", "budget_tokens": 2000})),
    ("R5", "unknown display", lambda b, h: b.update(thinking={"type": "adaptive", "display": "full"})),
    ("R5", "tool_choice any", lambda b, h: b.update(tool_choice={"type": "any"})),
    ("R5", "tool_choice tool", lambda b, h: b.update(tool_choice={"type": "tool", "name": "volume"})),
    ("R6", "fallbacks without beta", lambda b, h: h.update({"anthropic-beta": f"{fake_claude.COMPACT_BETA},{fake_claude.UPDATES_BETA}"})),
    ("R6", "fallbacks as a list", lambda b, h: b.update(fallbacks=[{"model": "claude-opus-4-8"}])),
    ("R6", "compaction without beta", lambda b, h: h.update({"anthropic-beta": f"{fake_claude.FALLBACK_BETA},{fake_claude.UPDATES_BETA}"})),
    ("R6", "trigger 49999", lambda b, h: b["context_management"]["edits"][0]["trigger"].update(value=49_999)),
    ("R6", "updates without beta", lambda b, h: h.update({"anthropic-beta": f"{fake_claude.FALLBACK_BETA},{fake_claude.COMPACT_BETA}"})),
    ("R7", "5 breakpoints", lambda b, h: [t.update(cache_control={"type": "ephemeral", "ttl": "1h"}) for t in b["tools"][:3]]),
    ("R7", "ttl 2h", lambda b, h: b.update(cache_control={"type": "ephemeral", "ttl": "2h"})),
    ("R7", "one hour after five minutes", lambda b, h: b["system"][0].update(cache_control={"type": "ephemeral"})),
    ("R7", "one hour after five minutes in a message", lambda b, h: last_words(b).update(cache_control={"type": "ephemeral", "ttl": "5m"})),
    ("R8", "unknown effort", lambda b, h: b.update(output_config={"effort": "huge"})),
    ("R8", "open object", lambda b, h: b["output_config"].update(format=schema(additionalProperties=True))),
    ("R8", "open object inside", lambda b, h: b["output_config"].update(format=schema(properties={"a": {"type": "array", "items": {
        "type": "object", "properties": {"b": {"type": "string"}}}}}))),
    *[("R8", word, lambda b, h, word=word: b["output_config"].update(format=schema(properties={"a": {"type": "integer", word: 1}})))
      for word in ("minimum", "maximum", "multipleOf", "minLength", "maxLength", "nullable", "kind")],
    ("R8", "schema of itself", lambda b, h: b["output_config"].update(format=schema(properties={"a": {"$ref": "#"}}))),
    ("R8", "definition of itself", lambda b, h: b["output_config"].update(format=schema(
        properties={"a": {"$ref": "#/$defs/n"}}, **{"$defs": {"n": {"type": "array", "items": {"$ref": "#/$defs/n"}}}}))),
    ("R9", "two tools of one name", lambda b, h: b["tools"].append(tool("volume"))),
    ("R9", "name with a space", lambda b, h: b["tools"].append(tool("open app"))),
    ("R9", "name of 129 characters", lambda b, h: b["tools"].append(tool("a" * 129))),
    ("R9", "input is no object", lambda b, h: b["tools"].append({**tool("x"), "input_schema": {"type": "string"}})),
    ("R9", "no input schema", lambda b, h: b["tools"].append({"name": "x", "description": "x"})),
    ("R9", "unknown server tool", lambda b, h: b["tools"][-1].update(type="web_fetch_20990101")),
    ("R9", "eager server tool", lambda b, h: b["tools"][-1].update(eager_input_streaming=True)),
    ("R10", "empty list", lambda b, h: b.update(messages=[])),
    ("R10", "assistant first", lambda b, h: b["messages"].insert(0, {"role": "assistant", "content": [words("Hello")]})),
    ("R10", "role system", lambda b, h: b["messages"].insert(1, {"role": "system", "content": [words("Hello")]})),
    ("R10", "no content", lambda b, h: b["messages"][-1].update(content=[])),
    ("R10", "empty text", lambda b, h: b["messages"][-1]["content"].append(words(""))),
    ("R10", "blank text", lambda b, h: b["messages"][-1]["content"].append(words(" \n "))),
    ("R10", "blank text in a result", lambda b, h: next(
        x for m in b["messages"] for x in m["content"] if x["type"] == "tool_result").update(content=[words(" ")])),
    ("R10", "unknown block", lambda b, h: b["messages"][-1]["content"].append({"type": "video", "url": "x"})),
    ("R10", "tool call from the user", lambda b, h: b["messages"][-1]["content"].append({"type": "tool_use", "id": "a", "name": "b", "input": {}})),
    ("R10", "picture from the assistant", lambda b, h: b["messages"][at(b, "tool_use")]["content"].append(image("png", picture("PNG")))),
    ("R10", "half a PNG", lambda b, h: b["messages"][-1]["content"].append(image("png", picture("PNG")[:80]))),
    ("R10", "half a JPEG", lambda b, h: b["messages"][-1]["content"].append(image("jpeg", picture("JPEG")[:400]))),
    ("R10", "text as a picture", lambda b, h: b["messages"][-1]["content"].append(image("png", base64.b64encode(b"hello").decode()))),
    ("R10", "PNG called JPEG", lambda b, h: b["messages"][-1]["content"].append(image("jpeg", picture("PNG")))),
    ("R11", "made-up start of the reply", lambda b, h: b["messages"].append({"role": "assistant", "content": [words("Sure,")]})),
    ("R11", "ends with a finished reply", lambda b, h: b["messages"].pop()),
    ("R12", "a result is missing", lambda b, h: b["messages"][at(b, "tool_use") + 1]["content"].pop()),
    ("R12", "a result comes twice", lambda b, h: (lambda c: c.append(copy.deepcopy(c[0])))(b["messages"][at(b, "tool_use") + 1]["content"])),
    ("R12", "a result without its call", lambda b, h: b["messages"][-1]["content"].insert(
        0, {"type": "tool_result", "tool_use_id": "toolu_x", "content": "x"})),
    ("R12", "text before the results", lambda b, h: b["messages"][at(b, "tool_use") + 1]["content"].insert(0, words("Here:"))),
    ("R12", "no results at all", lambda b, h: b["messages"].pop(at(b, "tool_use") + 1)),
    ("R13", "words after a paused search", lambda b, h: after_pause(b, user(words("say again")))),
    ("R13", "words after server and client calls", lambda b, h: b["messages"][at(b, "server_tool_use", "tool_use") + 1]["content"].append(words("And?"))),
    ("R13", "closed with the search still open", lambda b, h: after_mixed(
        b, {"role": "assistant", "content": [words("The owner stopped me here.")]}, user(words("say again")))),
    ("R14", "changed text", lambda b, h: edit(b, "tool_use", lambda c: next(x for x in c if x["type"] == "text").update(text="Let me look."))),
    ("R14", "changed input", lambda b, h: edit(b, "tool_use", lambda c: next(x for x in c if x["type"] == "tool_use").update(input={"a": 1}))),
    ("R14", "thinking left out", lambda b, h: edit(b, "tool_use", lambda c: c.pop(0))),
    ("R14", "search result left out", lambda b, h: edit(b, "web_search_tool_result", lambda c: next(
        x for x in c if x["type"] == "web_search_tool_result")["content"].pop())),
    ("R14", "citations left out", lambda b, h: edit(b, "web_search_tool_result", lambda c: next(x for x in c if x.get("citations")).pop("citations"))),
    ("R14", "changed summary", lambda b, h: edit(b, "compaction", lambda c: c[0].update(content="Something else."))),
    ("R14", "compaction data left out", lambda b, h: edit(b, "compaction", lambda c: c[0].pop("encrypted_content"))),
    ("R14", "made-up reply", lambda b, h: b["messages"].extend([
        {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_x", "name": "volume", "input": {}}]},
        user({"type": "tool_result", "tool_use_id": "toolu_x", "content": "x"})])),
    ("R15", "fallback block left out", lambda b, h: edit(b, "fallback", lambda c: c.pop(1))),
    ("R15", "fallback block moved", lambda b, h: edit(b, "fallback", lambda c: c.insert(0, c.pop(1)))),
    ("R16", "changed system prompt", lambda b, h: b["system"][0].update(text="You are another test.")),
    ("R16", "changed tool", lambda b, h: b["tools"][0].update(description="Something else.")),
    ("R16", "one tool less", lambda b, h: b["tools"].pop(4)),
    ("R16", "changed words before", lambda b, h: b["messages"][0]["content"][1].update(text="play it again")),
    ("R16", "beginning left out", lambda b, h: b["messages"].__delitem__(slice(0, at(b, "web_search_tool_result") - 1))),
    ("R17", "container left out", lambda b, h: b.pop("container")),
    ("R17", "another container", lambda b, h: b.update(container="container_other")),
]


def test_every_rule_has_a_broken_request() -> None:
    assert {rule for rule, _, _ in BROKEN} == {f"R{n}" for n in range(1, 18)}


@pytest.mark.parametrize("rule, change", [pytest.param(r, c, id=f"{r}-{name.replace(' ', '_')}") for r, name, c in BROKEN])
def test_broken_request_is_refused(recorded: tuple[FakeClaude, Body, dict[str, str]], rule: str, change: Change) -> None:
    fake, body, headers = recorded
    body, headers = copy.deepcopy(body), dict(headers)
    assert post(fake, body, headers)[0] == 200, "the request must be fine before it is broken"
    change(body, headers)
    before = len(fake.violations)
    status, answer = post(fake, body, headers)
    assert [v.split(":")[0] for v in fake.violations[before:]] == [rule]
    expected = {"R1": (401, "authentication_error")}.get(rule, (400, "invalid_request_error"))
    if body.get("model") == "claude-opus-9":
        expected = (404, "not_found_error")
    error = json.loads(answer)
    assert (status, error["type"], error["error"]["type"]) == (expected[0], "error", expected[1])
    if rule == "R16":
        assert error["error"]["message"] == "Invalid `signature` in `thinking` block. The block is bound to a different conversation."
    else:
        assert error["error"]["message"] == fake.violations[-1]
    # With max_tokens 0, Claude only reads ahead, and those requests are kept apart.
    kept = fake.prepared if body.get("max_tokens") == 0 else fake.requests
    assert kept[-1]["status"] == status


@pytest.mark.parametrize("kept", ["thinking", "connector_text", "tool_use", "server_tool_use"])
def test_r15_whatever_is_kept_from_before_the_fallback(fake: FakeClaude, kept: str) -> None:
    talk = Talk(fake)
    talk.ask("play fallback_mid")
    talk.ask("say again")
    request = fake.requests[-1]
    whole = [b.to_dict() for b in talk.replies[0].content]
    wrong = [b for i, b in enumerate(whole) if i >= 5 or b["type"] in ("text", kept)]
    body = copy.deepcopy(request["body"])
    body["messages"][1]["content"] = wrong
    if kept == "tool_use":
        body["messages"][2]["content"].insert(0, {"type": "tool_result", "tool_use_id": whole[3]["id"], "content": "x"})
    status, _ = post(fake, body, {k: request["headers"][k] for k in ("authorization", "anthropic-version", "anthropic-beta")})
    # An unfinished server tool call next to a client one also breaks R13 as soon as the conversation goes on.
    assert (status, fake.violations[-1][:3]) == (400, "R13" if kept == "server_tool_use" else "R15")


def test_r15_unfinished_search_kept_before_the_fallback(fake: FakeClaude) -> None:
    """The same with nothing after it that R13 could object to."""
    talk = Talk(fake)
    talk.ask("play fallback_mid")
    whole = [b.to_dict() for b in talk.replies[0].content]
    request = fake.requests[1]
    body = copy.deepcopy(request["body"])
    body["messages"][1]["content"] = [whole[1], *whole[4:]]
    status, _ = post(fake, body, {k: request["headers"][k] for k in ("authorization", "anthropic-version", "anthropic-beta")})
    assert (status, fake.violations[-1][:3]) == (400, "R15")


ALLOWED: list[tuple[str, Change]] = [
    ("the key as x-api-key", lambda b, h: h.update({"x-api-key": h.pop("authorization").removeprefix("Bearer ")})),
    ("max_tokens 128000", lambda b, h: b.update(max_tokens=128_000)),
    ("trigger 50000", lambda b, h: b["context_management"]["edits"][0]["trigger"].update(value=50_000)),
    ("4 breakpoints", lambda b, h: [t.update(cache_control={"type": "ephemeral", "ttl": "1h"}) for t in b["tools"][:2]]),
    ("five minutes after one hour", lambda b, h: b.update(cache_control={"type": "ephemeral"})),
    ("null values left out", lambda b, h: b.update(json.loads(re.sub(r', "\w+": null', "", json.dumps(b))))),
    ("null values added", lambda b, h: [x.update(cache_control=None) for m in b["messages"] for x in m["content"]]),
    ("a PNG and a JPEG", lambda b, h: b["messages"][-1]["content"].extend([image("png", picture("PNG")), image("jpeg", picture("JPEG"))])),
    ("two messages of the owner in a row", lambda b, h: b["messages"].append(user(words("say again")))),
    ("the container as an object", lambda b, h: b.update(container={"id": b["container"]})),
    ("no extras at all", lambda b, h: ([b.pop(k) for k in ("thinking", "fallbacks", "context_management")], h.pop("anthropic-beta"))),
]


@pytest.mark.parametrize("change", [pytest.param(c, id=name.replace(" ", "_")) for name, c in ALLOWED])
def test_fine_request_is_not_refused(recorded: tuple[FakeClaude, Body, dict[str, str]], change: Change) -> None:
    """The rules must not be stricter than the real service where that would send agent 2 after a fault that isn't one."""
    fake, body, headers = recorded
    body, headers = copy.deepcopy(body), dict(headers)
    before = list(fake.violations)
    change(body, headers)
    status, answer = post(fake, body, headers)
    assert (status, fake.violations) == (200, before), answer


# ---------------------------------------------------------------------------------------------------------------------
# The four agents
# ---------------------------------------------------------------------------------------------------------------------

def spec_schemas() -> dict[str, Any]:
    spec = (Path(__file__).parents[1] / "docs" / "SPEC.md").read_text(encoding="utf-8")
    return {name: json.loads(found) for name, found in re.findall(r"<!-- exact: (\w+_SCHEMA) -->\n```json\n(.*?)\n```", spec, re.S)}


class Workshop:
    """The steps of 6.1 as far as they decide which inner call comes next. The checks and runs are real."""

    def __init__(self, fake: FakeClaude, play: str, folder: Path) -> None:
        self.client = anthropic.Anthropic(api_key=fake.key, base_url=fake.url, max_retries=0)
        self.schemas = spec_schemas()
        self.request = f"Count words, please. build:{play}"
        self.folder = folder
        self.runs = 0

    def ask(self, name: str, message: str) -> Any:
        for _ in range(2):
            with self.client.beta.messages.stream(
                    model="claude-opus-5-6", max_tokens=64000, betas=[fake_claude.FALLBACK_BETA], fallbacks="default",
                    output_config={"effort": "high", "format": {"type": "json_schema", "schema": self.schemas[name]}},
                    system=[words("You are an agent.")], messages=[user(words(message))]) as stream:
                reply = stream.get_final_message()
            if reply.stop_reason == "refusal":
                raise PermissionError
            if reply.stop_reason == "end_turn":
                return json.loads(reply.content[-1].text)
        raise AssertionError("no readable answer")

    def code(self, plan: str, old: str = "", tests: bool = False) -> str:
        shown = f"<skill.py>\n{old}\n</skill.py>" if old else ""
        name, field = ("TESTS_SCHEMA", "tests") if tests else ("CODE_SCHEMA", "code")
        return self.ask(name, f"<plan>\n{plan}\n</plan>\n{shown}\nWrite it.")[field]

    def passes(self, code: str, tests: str) -> bool:
        self.runs += 1
        (self.folder / "skill.py").write_text(code, encoding="utf-8")
        (self.folder / "test_skill.py").write_text(tests, encoding="utf-8")
        run = subprocess.run([sys.executable, "-I", "-X", "utf8", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "test_skill.py"],
                             cwd=self.folder, capture_output=True, timeout=60)
        return run.returncode == 0

    def build(self) -> tuple[int, int, bool]:
        """Test runs, real runs, saved."""
        plan = self.ask("PLAN_SCHEMA", f"<request>\n{self.request}\n</request>")
        if not plan["feasible"]:
            assert plan["reason"] == "It would need your bank password."
            return 0, 0, False
        assert plan["name"] == "count_words" and [i["name"] for i in plan["inputs"]] == ["text"]
        shown = json.dumps(plan, indent=2)
        code = self.code(shown)
        if "pandas" in code:
            code = self.code(shown, code)
        assert "pandas" not in code
        tests = self.code(shown, code, tests=True)
        chosen = self.ask("VALUES_SCHEMA", f"<request>\n{self.request}\n</request>\n<inputs>\n[]\n</inputs>\nChoose the inputs.")
        for _ in range(4):
            if self.passes(code, tests):
                break
            if self.runs == 4:
                return self.runs, 0, False
            fault = self.ask("DIAGNOSIS_SCHEMA", f"<plan>\n{shown}\n</plan>\n<skill.py>\n{code}\n</skill.py>\n<output>...</output>")
            old = code, tests
            if fault["at_fault"] == "code":
                code = self.code(shown, code)
            else:
                tests = fault["tests"]
            assert (code, tests) != old
        if chosen["missing"]:
            return self.runs, 0, True
        values = {v["name"]: v["value"] for v in chosen["values"]}
        assert values == {"text": "one two three"}
        for real_runs in (1, 2):
            space: dict[str, Any] = {}
            exec(code, space)
            result = space["run"](**values)
            judged = self.ask("VERDICT_SCHEMA", f"<request>\n{self.request}\n</request>\n<result status=\"returned\">\n{result}\n</result>")
            if judged["worked"]:
                return self.runs, real_runs, True
            if real_runs == 1:
                code = self.code(shown, code)
                tests = self.code(shown, code, tests=True)
                assert self.passes(code, tests)
        return self.runs, 2, False


# D1: inner calls, test runs, real runs, saved
PLAYS = {"ok": (5, 1, 1, True), "no": (1, 0, 0, False), "import": (6, 1, 1, True), "fix_code": (7, 2, 1, True), "fix_tests": (6, 2, 1, True),
         "never": (10, 4, 0, False), "missing": (4, 1, 0, True), "again": (8, 2, 2, True), "still_bad": (8, 2, 2, False),
         "format": (6, 1, 1, True)}


@pytest.mark.parametrize("play", PLAYS)
def test_builds(fake: FakeClaude, tmp_path: Path, play: str) -> None:
    calls_made, *rest = PLAYS[play]
    assert list(Workshop(fake, play, tmp_path).build()) == rest
    assert len(fake.requests) == calls_made
    assert fake.violations == []


def test_build_refuse(fake: FakeClaude, tmp_path: Path) -> None:
    with pytest.raises(PermissionError):
        Workshop(fake, "refuse", tmp_path).build()
    assert len(fake.requests) == 2


def test_build_hang(fake: FakeClaude, tmp_path: Path) -> None:
    """Its tests pass, and its code starts a second process that can be recognised and then never returns."""
    workshop = Workshop(fake, "hang", tmp_path)
    plan = json.dumps(workshop.ask("PLAN_SCHEMA", f"<request>{workshop.request}</request>"))
    code = workshop.code(plan)
    assert workshop.passes(code, workshop.code(plan, code, tests=True))
    assert "jarvis-hang-test" in code and "while True" in code


def test_format_fails_once_each_time(fake: FakeClaude, tmp_path: Path) -> None:
    for n in (6, 12):
        assert Workshop(fake, "format", tmp_path).build() == (1, 1, True)
        assert len(fake.requests) == n


def test_fake_accepts_all_schemas_of_the_spec(fake: FakeClaude) -> None:
    schemas = spec_schemas()
    assert len(schemas) == 6
    for name in schemas:
        Workshop(fake, "ok", Path()).ask(name, "x")
    assert fake.violations == []


# ---------------------------------------------------------------------------------------------------------------------
# The rest of 11.4
# ---------------------------------------------------------------------------------------------------------------------

def test_models(fake: FakeClaude) -> None:
    client = anthropic.Anthropic(api_key=fake.key, base_url=fake.url, max_retries=0)
    assert client.models.retrieve("claude-opus-5-6").id == "claude-opus-5-6"
    with pytest.raises(anthropic.NotFoundError):
        client.models.retrieve("claude-opus-9")
    with pytest.raises(anthropic.AuthenticationError):
        anthropic.Anthropic(api_key="sk-ant-wrong", base_url=fake.url).models.retrieve("claude-opus-5-6")
    assert [(r["path"], r["status"], r["body"]) for r in fake.requests] == [
        ("/v1/models/claude-opus-5-6", 200, None), ("/v1/models/claude-opus-9", 404, None), ("/v1/models/claude-opus-5-6", 401, None)]


def test_key_and_address(fake: FakeClaude) -> None:
    assert re.fullmatch(r"sk-ant-test-[a-zA-Z]{32}", fake.key)
    assert re.fullmatch(r"http://127\.0\.0\.1:\d+", fake.url)
    with FakeClaude(key="sk-ant-other") as other:
        assert (other.key, other.url != fake.url) == ("sk-ant-other", True)


def test_only_the_standard_library() -> None:
    source = Path(fake_claude.__file__).read_text(encoding="utf-8")
    names = re.findall(r"^(?:import|from) ([a-zA-Z_]\w*)", source, re.M)
    assert names and all(n in sys.stdlib_module_names for n in names)


def test_as_a_program(tmp_path: Path) -> None:
    folder = tmp_path / "not there yet"
    process = subprocess.Popen([sys.executable, fake_claude.__file__, "--port", "0", "--write-env", str(folder)],
                               stdout=subprocess.PIPE, text=True)
    try:
        ready, url = process.stdout.readline().split()
        assert ready == "ready"
        assert (folder / ".env").read_text(encoding="utf-8") == f"ANTHROPIC_API_KEY={fake_claude.DEFAULT_KEY}\n"
        client = anthropic.Anthropic(api_key=fake_claude.DEFAULT_KEY, base_url=url, max_retries=0)
        with client.messages.stream(model="claude-opus-5-6", max_tokens=9, messages=[{"role": "user", "content": "say Hi"}]) as stream:
            assert stream.get_final_text() == "Hi"
        with pytest.raises(anthropic.BadRequestError):
            client.messages.create(model="claude-opus-5-6", max_tokens=-1, messages=[{"role": "user", "content": "say Hi"}])
        connection = http.client.HTTPConnection(url.removeprefix("http://"), timeout=5)
        lists = []
        for name in ("requests", "violations"):
            connection.request("GET", f"/test/{name}")
            lists.append(json.loads(connection.getresponse().read()))
        assert [r["status"] for r in lists[0]] == [200, 400]
        assert lists[1] == ["R4: max_tokens: must be a number from 1 to 128000"]
        connection.close()
    finally:
        process.kill()
        process.wait(10)
        process.stdout.close()
