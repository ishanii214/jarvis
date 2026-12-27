"""The conversation as Claude gets it with every call.

Claude keeps nothing between calls, so each one carries the whole conversation. Its replies go back unchanged, and
nothing before the running request is ever altered: Claude checks both.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from jarvis.brain.prompts import COMPACTION_INSTRUCTIONS, context_block

if TYPE_CHECKING:
    from datetime import datetime

    from jarvis.brain.client import Reply

Block = dict[str, Any]

MAX_TOKENS = 64_000
COMPACT_FROM = 60_000
BETAS = ("server-side-fallback-2026-07-01", "compact-2026-01-12", "thinking-display-updates-2026-08-18")
CACHE = {"type": "ephemeral", "ttl": "1h"}

# What another model may not get back when it has taken over a reply half-way.
BOUND_TO_A_MODEL = {"thinking", "redacted_thinking", "connector_text", "tool_use"}

REMOVED = (
    "(Note from the app, not from the owner. An automated safety check stopped the reply to the owner's last message, "
    "and that message has been removed. This was not a tool or connection error. Assume the stop was right. Don't guess "
    "why it happened and don't try to bring the content back.)"
)


@dataclass(frozen=True)
class Action:
    """A tool call that changed something, or may have."""

    tool_use_id: str
    summary: str
    outcome: Literal["done", "stopped, may not have finished"]


class Conversation:
    def __init__(self, *, model: str, effort: str, system: str, tools: list[dict[str, Any]], plain: bool) -> None:
        self.messages: list[dict[str, Any]] = []
        self.container: str | None = None
        self._request_start = 0
        self._fixed: dict[str, Any] = {
            "model": model,
            "max_tokens": MAX_TOKENS,
            "output_config": {"effort": effort},
        }
        if not plain:
            compact = {
                "type": "compact_20260112",
                "trigger": {"type": "input_tokens", "value": COMPACT_FROM},
                "instructions": COMPACTION_INSTRUCTIONS,
            }
            self._fixed |= {
                "thinking": {"type": "adaptive", "display": "updates"},
                "betas": list(BETAS),
                "fallbacks": "default",
                "context_management": {"edits": [compact]},
            }
        self._fixed |= {
            "cache_control": dict(CACHE),
            "system": [{"type": "text", "text": system, "cache_control": dict(CACHE)}],
            "tools": tools,
        }

    def start_request(self, text: str, spoken: bool, now: datetime, english_only: bool = False) -> None:
        self._request_start = len(self.messages)
        self._add("user", [_text(context_block(spoken, now, english_only)), _text(text)])

    def add_reply(self, reply: Reply) -> None:
        """Stores a reply. Blank text is left out, because Claude refuses to take it back."""
        content = [block for block in replayable(reply.content) if not _is_blank(block)]
        if content:
            self._add("assistant", content)
        if reply.container:
            self.container = reply.container

    def add_results(self, results: list[dict[str, Any]]) -> None:
        self._add("user", results)

    def close_request(self, text: str, actions: list[Action]) -> None:
        """Ends a request that didn't end by itself, so that the last message is one of Jarvis's."""
        removed = self._cut_at_unfinished_server_tool()
        said = visible_text([block for message in removed for block in message["content"]])
        if said:
            text = f"{said}\n\n{text}"
        lost = {call["id"] for message in removed for call in tool_calls(message["content"])}
        done = [action for action in actions if action.tool_use_id in lost]
        if done:
            text += f" Already done for this request: {_describe(done)}"
        self._add("assistant", [_text(text)])

    def remove_request(self, actions: list[Action]) -> None:
        """Takes out a request that a safety check stopped, and leaves a note in its place."""
        del self.messages[self._request_start :]
        note = REMOVED
        if actions:
            note += f" (Already done before the stop: {_describe(actions)})"
        self._add("user", [_text(note)])
        self._add("assistant", [_text("Understood.")])

    def to_request(self) -> dict[str, Any]:
        request = self._fixed | {"messages": list(self.messages)}
        if self.container:
            request["container"] = self.container
        return request

    def without_extras(self, tools: list[dict[str, Any]]) -> Conversation:
        """The same conversation in plain mode. This works only before the first reply, which is bound to the tools."""
        fixed = self._fixed
        plain = Conversation(
            model=fixed["model"],
            effort=fixed["output_config"]["effort"],
            system=fixed["system"][0]["text"],
            tools=tools,
            plain=True,
        )
        plain.messages = list(self.messages)
        plain._request_start = self._request_start
        return plain

    def _add(self, role: str, content: list[Block]) -> None:
        self.messages.append({"role": role, "content": content})

    def _cut_at_unfinished_server_tool(self) -> list[dict[str, Any]]:
        """Removes everything from the first unfinished server tool on: only its own continuation may follow it.

        What is removed may hold the result of an earlier one, which is then unfinished too.
        """
        removed: list[dict[str, Any]] = []
        while (start := self._first_unfinished()) is not None:
            removed = self.messages[start:] + removed
            del self.messages[start:]
        return removed

    def _first_unfinished(self) -> int | None:
        for index in range(self._request_start, len(self.messages)):
            later = [block for message in self.messages[index:] for block in message["content"]]
            finished = _finished_ids(later)
            if any(is_open_server_tool(block, finished) for block in self.messages[index]["content"]):
                return index
        return None


def replayable(content: list[Block]) -> list[Block]:
    """The blocks of a reply that may be sent back. Only a reply that changed models loses some."""
    changes = [index for index, block in enumerate(content) if block["type"] == "fallback"]
    if not changes:
        return content
    finished = _finished_ids(content)
    before, after = content[: changes[-1]], content[changes[-1] :]
    kept = [
        block for block in before if block["type"] not in BOUND_TO_A_MODEL and not is_open_server_tool(block, finished)
    ]
    return kept + after


def visible_text(content: list[Block]) -> str:
    """What the owner sees of a reply. Text on both sides of a tool call is kept apart by a blank line."""
    parts: list[str] = []
    joins = False
    for block in content:
        if block["type"] != "text":
            joins = False
        elif joins:
            parts[-1] += block["text"]
        else:
            parts.append(block["text"])
            joins = True
    return "\n\n".join(part.strip() for part in parts if part.strip())


def tool_calls(content: list[Block]) -> list[Block]:
    return [block for block in content if block["type"] == "tool_use"]


def is_open_server_tool(block: Block, finished: set[str]) -> bool:
    return block["type"] == "server_tool_use" and block["id"] not in finished


def _finished_ids(content: list[Block]) -> set[str]:
    return {block["tool_use_id"] for block in content if block["type"].endswith("_tool_result")}


def _text(text: str) -> Block:
    return {"type": "text", "text": text}


def _is_blank(block: Block) -> bool:
    return block["type"] == "text" and not block["text"].strip()


def _describe(actions: list[Action]) -> str:
    return "; ".join(f"{action.summary}: {action.outcome}" for action in actions)
