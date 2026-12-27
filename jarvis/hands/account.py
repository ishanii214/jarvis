"""What was done in an app, for the main conversation.

It hears "done" only about a step after which the window has been read. For any other one it hears that nobody knows, so
that nothing is sent twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from jarvis.safety.untrusted import untrusted

Outcome = Literal["not done", "the owner didn't agree", "may or may not have been done", "done"]

LAST_STEPS = 10
UNSURE: Outcome = "may or may not have been done"
MAY_HAVE_HAPPENED = (
    "The last step may or may not have been done. Tell the owner, and don't repeat it before they have looked."
)


@dataclass
class Taken:
    """A step that changes something in the window. short: in words, such as: press "Send"."""

    short: str
    is_agreed: bool = False
    outcome: Outcome = "not done"
    # How much of a text was typed, if not all of it.
    note: str = ""

    @property
    def agreed(self) -> str:
        """As a step that the owner has said yes to. The yes alone doesn't say that it was done."""
        return f"{self.short} ({UNSURE})" if self.outcome == UNSURE else self.short


class Account:
    def __init__(self) -> None:
        self.steps: list[Taken] = []

    def begin(self, short: str) -> Taken:
        self.steps.append(Taken(short))
        return self.steps[-1]

    def told(self, app: str, head: str, report: str = "", with_steps: bool = True) -> str:
        """Names out of the window stand between the marks, and so does the report."""
        agreed = [step.agreed for step in self.steps if step.is_agreed and step.outcome != "not done"]
        parts = [f"The owner agreed to: {'; '.join(agreed) or 'nothing, because nothing needed it'}."]
        if with_steps and self.steps:
            lines = [f"- {step.short}: {step.outcome}{step.note}" for step in self.steps[-LAST_STEPS:]]
            parts.append("\n".join(["The last steps:", *lines]))
            if self.steps[-1].outcome == UNSURE:
                head = f"{head} {MAY_HAVE_HAPPENED}"
        if report:
            parts.append(f"The report:\n{report}")
        body = "\n\n".join(parts)
        return f"{head}\n{untrusted(app, body)}"
