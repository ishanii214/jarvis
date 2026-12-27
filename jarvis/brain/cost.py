"""What the calls to Claude cost, worked out from the token counts in the replies."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from jarvis.brain.client import Reply


@dataclass(frozen=True)
class Price:
    """Dollars per million tokens."""

    input: float
    output: float
    cache_read: float
    cache_write_5m: float
    cache_write_1h: float


OPUS_5_6 = Price(4, 20, 0.20, 5, 8)
OPUS_5 = Price(5, 25, 0.50, 6.25, 10)
SONNET_5_6 = Price(2, 10, 0.10, 2.50, 4)
SONNET_5 = Price(2, 10, 0.20, 2.50, 4)

PRICES = {
    "claude-opus-5-6": OPUS_5_6,
    "claude-opus-5-5": OPUS_5_6,
    "claude-opus-5": OPUS_5,
    "claude-opus-4-8": OPUS_5,
    "claude-sonnet-5-6": SONNET_5_6,
    "claude-sonnet-5-5": SONNET_5_6,
    "claude-sonnet-5": SONNET_5,
}
WEB_SEARCH = 0.01


class Meter:
    """Adds up the cost since Jarvis started."""

    def __init__(self) -> None:
        self.total = 0.0
        self._lock = threading.Lock()

    def add(self, reply: Reply) -> None:
        cost = cost_of(reply)
        with self._lock:
            self.total += cost


def cost_of(reply: Reply) -> float:
    """Dollars for one reply. Each model that took part in it has its own price."""
    parts = reply.usage.get("iterations") or [reply.usage | {"model": reply.model}]
    searches = (reply.usage.get("server_tool_use") or {}).get("web_search_requests") or 0
    return sum(_cost_of_part(part) for part in parts) + searches * WEB_SEARCH


def _cost_of_part(part: dict[str, Any]) -> float:
    price = PRICES.get(part.get("model") or "", OPUS_5_6)
    lifetimes = part.get("cache_creation")
    if lifetimes:
        written_5m = lifetimes.get("ephemeral_5m_input_tokens") or 0
        written_1h = lifetimes.get("ephemeral_1h_input_tokens") or 0
    else:
        written_5m, written_1h = 0, part.get("cache_creation_input_tokens") or 0
    millionths = (
        (part.get("input_tokens") or 0) * price.input
        + (part.get("output_tokens") or 0) * price.output
        + (part.get("cache_read_input_tokens") or 0) * price.cache_read
        + written_5m * price.cache_write_5m
        + written_1h * price.cache_write_1h
    )
    return millionths / 1_000_000
