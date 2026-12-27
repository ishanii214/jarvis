"""A request in the form that Claude's servers want."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from jarvis.brain.claude.prices import known
from jarvis.brain.mind import STAYS

if TYPE_CHECKING:
    from jarvis.brain.mind import Request

FALLBACK_BETA = "server-side-fallback-2026-07-01"
SHORTEN_BETA = "compact-2026-01-12"
NOTES_BETA = "thinking-display-updates-2026-08-18"
SHORTEN_FROM = 60_000
# What Claude keeps ready for more than this many minutes costs a little more, and it keeps it for an hour.
SHORT_KEEP = 5

WEB_TOOLS = (
    {"type": "web_search_20260318", "name": "web_search", "max_uses": 8},
    {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 8},
)


def to_wire(request: Request) -> dict[str, Any]:
    """The arguments of the SDK's stream(). Whatever stands in front of a message must stay the same to the letter from
    one call to the next, because Claude compares it with what it has kept."""
    system: dict[str, Any] = {"type": "text", "text": request.system}
    output: dict[str, Any] = {"effort": request.effort}
    if request.form:
        output["format"] = {"type": "json_schema", "schema": request.form}
    wire: dict[str, Any] = {
        "model": request.model,
        "max_tokens": request.most_tokens,
        "output_config": output,
        "system": [system],
        "messages": [_marked(message) for message in request.messages],
    }
    if request.keep:
        cache = {"type": "ephemeral"} | ({} if request.keep <= SHORT_KEEP else {"ttl": "1h"})
        system["cache_control"] = cache
        wire["cache_control"] = dict(cache)
    tools = [*request.tools, *(WEB_TOOLS if request.web and not request.plain else ())]
    if tools:
        wire["tools"] = tools
    if request.container:
        wire["container"] = request.container
    if not request.plain:
        wire |= _extras(request)
    return wire


def to_wire_ahead(request: Request) -> dict[str, Any]:
    """The arguments of the SDK's create() that have Claude read what stands in front of the messages, and keep it. It
    doesn't answer when it may not write anything, but it wants a message."""
    wire = to_wire(replace(request, messages=[{"role": "user", "content": "."}], most_tokens=0, container=None))
    # Or it would keep the message, too.
    wire.pop("cache_control", None)
    return wire


def _marked(message: dict[str, Any]) -> dict[str, Any]:
    """What comes again in other requests is marked in Claude's way, so that it keeps it for a few minutes."""
    blocks = message["content"]
    if isinstance(blocks, str) or not any(STAYS in block for block in blocks):
        return message
    kept = {"cache_control": {"type": "ephemeral"}}
    return message | {
        "content": [
            {key: value for key, value in block.items() if key != STAYS} | (kept if block.get(STAYS) else {})
            for block in blocks
        ]
    }


def _extras(request: Request) -> dict[str, Any]:
    """What an account may lack: another model that takes over, shortening, and notes about the work."""
    betas = [FALLBACK_BETA]
    extras: dict[str, Any] = {"fallbacks": "default", "betas": betas}
    if request.shorten:
        betas.append(SHORTEN_BETA)
        edit = {
            "type": "compact_20260112",
            "trigger": {"type": "input_tokens", "value": SHORTEN_FROM},
            "instructions": request.shorten,
        }
        extras["context_management"] = {"edits": [edit]}
    if request.notes:
        extras["thinking"] = {"type": "adaptive"}
        if known(request.model).shows_notes:
            betas.append(NOTES_BETA)
            extras["thinking"]["display"] = "updates"
    return extras
