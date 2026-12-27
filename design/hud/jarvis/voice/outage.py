"""How long Jarvis does without ElevenLabs after a failure, and what the owner is told meanwhile."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from jarvis.voice.problems import CONCERNS_BOTH, PASSING

if TYPE_CHECKING:
    from jarvis.voice.elevenlabs import ServiceProblem

Side = Literal["speak", "hear"]
BOTH: tuple[Side, ...] = ("speak", "hear")

FIRST_REST = 60.0
LONGEST_REST = 15 * 60.0
CREDIT_REST = 60 * 60.0
UNTIL_THE_NEXT_START = math.inf


@dataclass
class _State:
    """Of speaking or of listening. problem is what began the outage, or None when there is none."""

    problem: ServiceProblem | None = None
    is_shared: bool = False
    is_told: bool = False
    rest: float = 0.0
    rests_until: float = 0.0
    failed_at: float = 0.0


class Outages:
    """An outage begins with a failure and ends with the next success. During its rests nothing is sent.

    All times are those of time.monotonic(). Whoever owns this sees to it that one thread uses it at a time.
    """

    def __init__(self) -> None:
        self._states: dict[Side, _State] = {side: _State() for side in BOTH}

    def is_out(self, side: Side) -> bool:
        return self._states[side].problem is not None

    def is_resting(self, side: Side) -> bool:
        return time.monotonic() < self._states[side].rests_until

    def fail(self, problem: ServiceProblem, sides: tuple[Side, ...], began: float, is_told: bool) -> None:
        """began: when the request was sent. is_told: the owner gets a notice, unless they have one already."""
        now = time.monotonic()
        for side in sides:
            state = self._states[side]
            # Requests that were on their way together have failed together, which counts as one failure.
            if problem.reason in PASSING and (began >= state.failed_at or not state.rest):
                state.rest = min(LONGEST_REST, 2 * state.rest) or FIRST_REST
            state.rests_until = max(state.rests_until, now + _length_of(problem, state.rest))
            state.failed_at = now
            if state.problem is None or not state.is_told or _weight(problem) > _weight(state.problem):
                state.problem, state.is_shared = problem, sides == BOTH
            state.is_told = state.is_told or is_told

    def work(self, side: Side, began: float) -> None:
        """A request has succeeded. If it was sent before the last failure, that says nothing about now."""
        if began < self._states[side].failed_at:
            return
        for name, state in self._states.items():
            if name == side or state.is_shared:
                self._states[name] = _State()

    def told(self) -> dict[str, ServiceProblem]:
        """The problems that the owner should know about now, each under the id of its notice."""
        return {
            "elevenlabs" if state.is_shared else f"elevenlabs-{side}": state.problem
            for side, state in self._states.items()
            if state.problem and state.is_told
        }


def sides_of(problem: ServiceProblem) -> tuple[Side, ...]:
    """Without the list of voices, it is speaking that isn't possible."""
    if problem.reason in CONCERNS_BOTH:
        return BOTH
    return ("hear",) if problem.use == "hear" else ("speak",)


def _length_of(problem: ServiceProblem, rest: float) -> float:
    if problem.reason in PASSING:
        return rest
    return CREDIT_REST if problem.reason == "no_credit" else UNTIL_THE_NEXT_START


def _weight(problem: ServiceProblem) -> int:
    """Of two problems, the owner should know about the one that weighs more."""
    if problem.reason in PASSING:
        return 0
    return 1 if problem.reason == "no_credit" else 2
