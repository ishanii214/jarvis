"""What makes one of Jarvis's functions a tool for the model."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


def tool(function: Callable[..., Any]) -> Any:
    # Imported here, because that takes seconds.
    from anthropic import beta_tool

    return beta_tool(eager_input_streaming=True)(function)
