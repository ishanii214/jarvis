"""The conversation that is sent to Claude: sections 3.1, 3.3, 3.5 and 3.7, seen from `Conversation` alone."""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from fake_claude import to_send_back
from helpers import compaction_text, squeeze
from jarvis.brain.claude.wire import to_wire
from jarvis.brain.history import Action, Conversation, replayable
from jarvis.brain.mind import Reply
from jarvis.brain.prompts import context_block

HOUR = {"type": "ephemeral", "ttl": "1h"}
TOOLS = [{"name": "system_info", "description": "x", "input_schema": {"type": "object"}}]
WEB = [{"type": "web_search_20260318", "name": "web_search", "max_uses": 8}, {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 8}]
NOW = datetime(2026, 12, 24, 14, 32, 45, tzinfo=timezone(timedelta(hours=5, minutes=30)))
CONTEXT = "<context>\nNow: Thursday 24 December 2026, 14:32 (UTC+05:30)\nInput: {}\n</context>"
THINKING = {"type": "thinking", "thinking": "", "signature": "s"}
FALLBACK = {"type": "fallback", "from": {"model": "claude-opus-5-6"}, "to": {"model": "claude-opus-4-8"}, "trigger": None}


def text(words: str) -> dict[str, Any]:
    return {"type": "text", "text": words}


def call(id: str, name: str = "system_info") -> dict[str, Any]:
    return {"type": "tool_use", "id": id, "name": name, "input": {}}


def search(id: str) -> dict[str, Any]:
    return {"type": "server_tool_use", "id": id, "name": "web_search", "input": {"query": "x"}}


def found(id: str) -> dict[str, Any]:
    return {"type": "web_search_tool_result", "tool_use_id": id, "content": []}


def result(id: str) -> dict[str, Any]:
    return {"type": "tool_result", "tool_use_id": id, "content": [text("fine")]}


def reply(*content: dict[str, Any], stop: str = "end_turn", container: str | None = None) -> Reply:
    return Reply(content=list(content), stop_reason=stop, model="claude-opus-5-6", usage={}, container=container)


def conversation(plain: bool = False) -> Conversation:
    return Conversation(model="claude-opus-5-6", effort="medium", system="You are Jarvis.", tools=TOOLS, plain=plain)


def sent(talk: Conversation) -> dict[str, Any]:
    return to_wire(talk.to_request())


def started(words: str = "Hello") -> Conversation:
    talk = conversation()
    talk.start_request(words, False, NOW)
    return talk


# ---------------------------------------------------------------------------------------------------------------------
# 3.1: what every call sends
# ---------------------------------------------------------------------------------------------------------------------

def test_b02_exactly_these_arguments() -> None:
    talk = started("  Hello, \n Jarvis ")
    request = sent(talk)
    edits = request["context_management"]["edits"]
    assert squeeze(edits[0].pop("instructions")) == squeeze(compaction_text())
    assert request == {
        "model": "claude-opus-5-6", "max_tokens": 64000, "output_config": {"effort": "medium"},
        "thinking": {"type": "adaptive", "display": "updates"},
        "betas": ["server-side-fallback-2026-07-01", "compact-2026-01-12", "thinking-display-updates-2026-08-18"],
        "fallbacks": "default",
        "context_management": {"edits": [{"type": "compact_20260112", "trigger": {"type": "input_tokens", "value": 60000}}]},
        "cache_control": HOUR,
        "system": [{"type": "text", "text": "You are Jarvis.", "cache_control": HOUR}],
        "tools": [*TOOLS, *WEB],
        "messages": [{"role": "user", "content": [text(CONTEXT.format("typed")), text("  Hello, \n Jarvis ")]}],
    }


def test_b15_plain_mode_leaves_the_extras_out() -> None:
    talk = conversation(plain=True)
    talk.start_request("Hello", True, NOW)
    assert sent(talk) == {
        "model": "claude-opus-5-6", "max_tokens": 64000, "output_config": {"effort": "medium"}, "cache_control": HOUR,
        "system": [{"type": "text", "text": "You are Jarvis.", "cache_control": HOUR}], "tools": TOOLS,
        "messages": [{"role": "user", "content": [text(CONTEXT.format("spoken")), text("Hello")]}]}


def test_the_context_block() -> None:
    assert context_block(True, NOW) == CONTEXT.format("spoken")
    assert context_block(False, NOW) == CONTEXT.format("typed")
    early = datetime(2027, 1, 3, 8, 5, tzinfo=timezone(timedelta(hours=-3, minutes=-30)))
    assert "Now: Sunday 3 January 2027, 08:05 (UTC-03:30)\n" in context_block(False, early)
    assert "(UTC+00:00)" in context_block(False, datetime(2027, 1, 3, 8, 5, tzinfo=timezone.utc))


def test_b10_the_container_is_sent_once_a_reply_has_carried_one() -> None:
    talk = started()
    assert "container" not in sent(talk)
    talk.add_reply(reply(text("a"), container="container_1"))
    talk.start_request("more", False, NOW)
    assert sent(talk)["container"] == "container_1"
    talk.add_reply(reply(text("b")))
    assert sent(talk)["container"] == "container_1"
    talk.add_reply(reply(text("c"), container="container_2"))
    assert sent(talk)["container"] == "container_2"


def test_b03_system_and_tools_stay_the_same_objects() -> None:
    talk = started()
    first = copy.deepcopy(sent(talk))
    talk.add_reply(reply(THINKING, call("a"), stop="tool_use"))
    talk.add_results([result("a")])
    second = sent(talk)
    assert (second["system"], second["tools"]) == (first["system"], first["tools"])
    assert second["messages"][:1] == first["messages"]


# ---------------------------------------------------------------------------------------------------------------------
# 3.3 and 3.7: what is kept of a reply
# ---------------------------------------------------------------------------------------------------------------------

def test_replies_are_kept_block_for_block_without_blank_text() -> None:
    talk = started()
    note = {"type": "thinking", "thinking": "I'll look.", "signature": "t"}
    talk.add_reply(reply(THINKING, text(""), note, text(" \n"), text("Now."), {"type": "compaction", "content": None}, call("a"), stop="tool_use"))
    assert talk.messages[1] == {"role": "assistant", "content": [THINKING, note, text("Now."), {"type": "compaction", "content": None}, call("a")]}
    talk.add_results([result("a"), result("b")])
    assert talk.messages[2] == {"role": "user", "content": [result("a"), result("b")]}


CHANGED = [
    [text("a"), THINKING],
    [FALLBACK, THINKING, text("a")],
    [THINKING, text("a"), {"type": "connector_text", "text": "x"}, call("t1"), search("s1"), FALLBACK, THINKING, text("b"), call("t2")],
    [{"type": "redacted_thinking", "data": "x"}, search("s1"), found("s1"), text("a"), FALLBACK, search("s2")],
    [THINKING, FALLBACK, THINKING, text("a"), search("s1"), FALLBACK, call("t1")],
    [{"type": "compaction", "content": "x"}, FALLBACK, text("a")],
]


@pytest.mark.parametrize("content", CHANGED)
def test_replayable(content: list[dict[str, Any]]) -> None:
    before = copy.deepcopy(content)
    assert replayable(content) == to_send_back(content)
    assert content == before


def test_replayable_by_hand() -> None:
    """The reply of `fallback_mid`, without help from the fake."""
    assert replayable(CHANGED[2]) == [text("a"), FALLBACK, THINKING, text("b"), call("t2")]
    assert replayable(CHANGED[4]) == [FALLBACK, text("a"), FALLBACK, call("t1")]


# ---------------------------------------------------------------------------------------------------------------------
# 3.5: closing and removing
# ---------------------------------------------------------------------------------------------------------------------

def test_closing_adds_one_assistant_message() -> None:
    talk = started()
    talk.add_reply(reply(THINKING, call("a"), stop="tool_use"))
    talk.add_results([result("a")])
    before = copy.deepcopy(talk.messages)
    talk.close_request("The owner stopped me before I went any further.", [Action("a", "open_app (Word)", "done")])
    assert talk.messages == [*before, {"role": "assistant", "content": [text("The owner stopped me before I went any further.")]}]


def test_closing_takes_an_unfinished_search_out() -> None:
    talk = started()
    talk.add_reply(reply(THINKING, text("Let me look."), search("s"), call("a"), call("b"), stop="tool_use"))
    talk.add_results([result("a"), result("b")])
    talk.close_request("The owner stopped me here.", [Action("a", "open_app (Word)", "done"),
                                                      Action("b", "volume (set)", "stopped, may not have finished"), Action("z", "x (y)", "done")])
    assert len(talk.messages) == 2
    closing = talk.messages[1]["content"]
    assert talk.messages[1]["role"] == "assistant" and [b["type"] for b in closing] == ["text"]
    assert closing[0]["text"].startswith("Let me look.")
    assert "The owner stopped me here. Already done for this request: open_app (Word): done; volume (set): stopped, may not have finished" \
        in closing[0]["text"]
    assert "x (y)" not in closing[0]["text"]


def test_closing_keeps_what_was_finished_before() -> None:
    talk = started()
    talk.add_reply(reply(search("s1"), found("s1"), call("a"), stop="tool_use"))
    talk.add_results([result("a")])
    talk.add_reply(reply(search("s2"), call("b"), stop="tool_use"))
    talk.add_results([result("b")])
    kept = copy.deepcopy(talk.messages[:3])
    talk.close_request("Stopped.", [Action("a", "open_app (Word)", "done"), Action("b", "close_app (Word)", "done")])
    assert talk.messages[:3] == kept
    assert len(talk.messages) == 4
    assert "close_app (Word): done" in talk.messages[3]["content"][0]["text"]
    assert "open_app" not in talk.messages[3]["content"][0]["text"]


def test_closing_a_chain_of_paused_searches() -> None:
    """Each reply holds the result of the search before it. Taking out only the last one leaves the one before without its result,
    and Claude refuses the next request."""
    talk = started()
    talk.add_reply(reply(THINKING, search("s0"), stop="pause_turn"))
    for n in range(5):
        talk.add_reply(reply(found(f"s{n}"), THINKING, search(f"s{n + 1}"), stop="pause_turn"))
    talk.close_request("The web search went on too long, so I stopped it.", [])
    asked = {b["id"] for m in talk.messages for b in m["content"] if b["type"] == "server_tool_use"}
    answered = {b["tool_use_id"] for m in talk.messages for b in m["content"] if b["type"] == "web_search_tool_result"}
    assert asked == answered
    assert talk.messages[-1] == {"role": "assistant", "content": [text("The web search went on too long, so I stopped it.")]}


def test_closing_never_touches_earlier_requests() -> None:
    talk = started()
    talk.add_reply(reply(search("s"), text("Odd, but over.")))
    talk.start_request("Next", False, NOW)
    before = copy.deepcopy(talk.messages)
    talk.close_request("Stopped.", [])
    assert talk.messages[:3] == before


NOTE = ("(Note from the app, not from the owner. An automated safety check stopped the reply to the owner's last message, and that message has "
        "been removed. This was not a tool or connection error. Assume the stop was right. Don't guess why it happened and don't try to bring "
        "the content back.)")


@pytest.mark.parametrize("actions, addition", [
    ([], ""),
    ([Action("a", "open_app (Word)", "done"), Action("b", "volume (set)", "stopped, may not have finished")],
     " (Already done before the stop: open_app (Word): done; volume (set): stopped, may not have finished)"),
])
def test_b14_a_refusal_removes_the_whole_request(actions: list[Action], addition: str) -> None:
    talk = started("One")
    talk.add_reply(reply(text("1")))
    before = copy.deepcopy(talk.messages)
    talk.start_request("Something refused", False, NOW)
    talk.add_reply(reply(THINKING, call("a"), stop="tool_use"))
    talk.add_results([result("a")])
    talk.remove_request(actions)
    assert talk.messages == [*before, {"role": "user", "content": [text(NOTE + addition)]}, {"role": "assistant", "content": [text("Understood.")]}]
