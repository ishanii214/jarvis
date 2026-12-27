"""What a reply costs: section 3.9, the calculated part of check B9."""
from __future__ import annotations

from typing import Any

import pytest

from jarvis.brain.claude.prices import cost_of
from jarvis.brain.cost import Meter
from jarvis.brain.mind import Reply

# dollars per million tokens: input, output, cache read, cache write for 5 minutes, cache write for 1 hour
PRICES = {
    "claude-opus-5-6": (4, 20, 0.20, 5, 8), "claude-opus-5-5": (4, 20, 0.20, 5, 8),
    "claude-opus-5": (5, 25, 0.50, 6.25, 10), "claude-opus-4-8": (5, 25, 0.50, 6.25, 10),
    "claude-sonnet-5-6": (2, 10, 0.10, 2.50, 4), "claude-sonnet-5-5": (2, 10, 0.10, 2.50, 4),
    "claude-sonnet-5": (2, 10, 0.20, 2.50, 4),
}


def entry(given: int = 0, written: int = 0, read: int = 0, five: int = 0, hour: int = 0, **more: Any) -> dict[str, Any]:
    return {"input_tokens": given, "output_tokens": written, "cache_read_input_tokens": read, "cache_creation_input_tokens": five + hour,
            "cache_creation": {"ephemeral_5m_input_tokens": five, "ephemeral_1h_input_tokens": hour}, **more}


def reply(usage: dict[str, Any], model: str = "claude-opus-5-6") -> Reply:
    return Reply(content=[{"type": "text", "text": "x"}], stop_reason="end_turn", model=model, usage=usage, container=None, dollars=cost_of(model, usage))


def dollars(usage: dict[str, Any], model: str = "claude-opus-5-6") -> float:
    return cost_of(model, usage)


def exactly(dollars: float) -> Any:
    return pytest.approx(dollars, abs=1e-9)


@pytest.mark.parametrize("model", PRICES)
def test_b09_every_price(model: str) -> None:
    for i, price in enumerate(PRICES[model]):
        counts = [0] * 5
        counts[i] = 1_000_000
        assert dollars({"iterations": [entry(*counts, type="message", model=model)]}) == exactly(price)
        assert dollars(entry(*counts), model) == exactly(price)


def test_b09_the_replies_of_the_fake_worked_out_by_hand() -> None:
    text = {"iterations": [entry(1000, 200, 10000, 2000, 3000, type="message", model="claude-opus-5-6")]}
    assert dollars(text) == exactly(0.044)
    search = {"iterations": [entry(3000, 100, 8000, 0, 1000, type="message", model="claude-opus-5-6"),
                             entry(500, 300, 9000, 6000, 0, type="message", model="claude-opus-5-6")],
              "server_tool_use": {"web_search_requests": 2, "web_fetch_requests": 5}}
    assert dollars(search) == exactly(0.0834)
    fallback = {"iterations": [entry(1000, type="message", model="claude-opus-5-6"),
                               entry(2000, 100, 4000, 1000, 500, type="fallback_message", model="claude-opus-4-8")]}
    assert dollars(fallback, "claude-opus-4-8") == exactly(0.02975)
    compact = {"iterations": [{"type": "compaction", "input_tokens": 61000, "output_tokens": 900, "cache_read_input_tokens": 0,
                               "cache_creation_input_tokens": 0}, entry(1500, 40, 0, 0, 2500, type="message", model="claude-opus-5-6")]}
    assert dollars(compact) == exactly(0.2888)

    meter = Meter()
    assert meter.total == 0
    for usage, model in ((text, ""), (search, ""), (fallback, "claude-opus-4-8"), (compact, "")):
        meter.add(reply(usage, model or "claude-opus-5-6"))
    assert meter.total == exactly(0.44595)


def test_b09_iterations_count_and_the_totals_do_not() -> None:
    usage = {**entry(9_000_000, 9_000_000), "iterations": [entry(1000, type="message", model="claude-sonnet-5-6")]}
    assert dollars(usage) == exactly(0.002)


@pytest.mark.parametrize("model", ["claude-opus-9", "", None])
def test_b09_an_unknown_model_uses_the_first_row(model: str | None) -> None:
    assert dollars({"iterations": [entry(1_000_000, type="message", model=model)]}, "claude-sonnet-5") == exactly(4)
    assert dollars(entry(1_000_000), model or "claude-unknown") == exactly(4)


@pytest.mark.parametrize("split", [None, "missing"])
def test_b09_cache_writes_without_a_split_count_as_one_hour(split: str | None) -> None:
    usage = entry(hour=1_000_000)
    if split is None:
        usage["cache_creation"] = None
    else:
        del usage["cache_creation"]
    assert dollars(usage) == exactly(8)
    assert dollars({"iterations": [{**usage, "type": "message", "model": "claude-opus-4-8"}]}) == exactly(10)


@pytest.mark.parametrize("usage", [{}, {"input_tokens": None, "output_tokens": 0}, {"server_tool_use": None}, {"iterations": None, "output_tokens": 0}])
def test_b09_missing_counts_are_nothing(usage: dict[str, Any]) -> None:
    assert dollars(usage) == 0


def test_b09_searches() -> None:
    assert dollars({"output_tokens": 0, "server_tool_use": {"web_search_requests": 3, "web_fetch_requests": 9}}) == exactly(0.03)
