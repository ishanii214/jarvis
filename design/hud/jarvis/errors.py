"""Exceptions that tools use to say how a call ended."""

from __future__ import annotations

from typing import Literal

# Goes with a failure when nobody knows how far the tool got, so that the model looks before it repeats anything.
PARTLY_DONE = "Part of it may have been done."


class ToolFailed(Exception):
    """The tool couldn't do its work. The message goes to the model."""


class Blocked(Exception):
    """The rules forbid it. The message is the reason."""


class Declined(Exception):
    """The owner didn't agree. A text replaces the standard sentence for that answer."""

    def __init__(self, answer: Literal["no", "timeout", "stopped"], text: str = "") -> None:
        super().__init__(answer, text)
        self.answer = answer
        self.text = text
