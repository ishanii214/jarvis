"""The countdown before the PC shuts down, restarts or goes to sleep, at once or at a time that was set for it."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Literal

from jarvis import log
from jarvis.cancel import CancelToken
from jarvis.lines import COUNTDOWN
from jarvis.pc.base import PcProblem

if TYPE_CHECKING:
    from jarvis.events import Event
    from jarvis.lines import Line
    from jarvis.pc.base import Pc

SECONDS = 30
TEXTS = {"shut_down": "Shutting down", "restart": "Restarting", "sleep": "Going to sleep"}
STOPPED = "Stopped. The PC stays on."
ASLEEP = "The PC was asleep at {at:%H:%M}, so it stays on."

# Nobody wants the PC to shut down right after they have opened it again.
MOST_LATE = timedelta(minutes=1)
# Whoever is speaking when the time has come may be about to stop it. After "Hey Jarvis" that is almost certain.
LONGEST_HOLD = 15.0
# While the PC sleeps the clock goes on, but a thread that waits doesn't notice.
LONGEST_WAIT = 20.0


@dataclass(eq=False)
class _Plan:
    action: str
    at: datetime
    is_running: bool = False
    token: CancelToken = field(default_factory=CancelToken)


class PowerCountdown:
    """Only the last seconds count as running. Until then it is a plan, which keeps nothing busy."""

    def __init__(self, pc: Pc, emit: Callable[[Event], None], seconds: int = SECONDS) -> None:
        self.on_last_seconds: Callable[[Line], None] = lambda line: None
        self.was_called: Callable[[], bool] = lambda: False
        self._pc = pc
        self._emit = emit
        self._seconds = seconds
        # Events go out while it is held, so that the bar never closes before it has opened.
        self._lock = threading.Lock()
        self._plan: _Plan | None = None
        self._nobody_speaks = threading.Event()
        self._nobody_speaks.set()

    @property
    def running(self) -> bool:
        plan = self._plan
        return plan is not None and plan.is_running

    def start(self, action: Literal["shut_down", "restart", "sleep"], at: datetime | None = None) -> None:
        """Starts a countdown, or plans one that ends at the given time, in place of the one before."""
        soonest = datetime.now() + timedelta(seconds=self._seconds)
        plan = _Plan(action, soonest if at is None else at)
        with self._lock:
            if self._plan:
                self._plan.token.cancel()
            self._plan = plan
            if plan.at > soonest:
                self._show(plan, f"{plan.at:%H:%M}")
            else:
                self._begin(plan)
        threading.Thread(target=self._run, args=(plan,), name="power", daemon=True).start()

    def owner_speaks(self, speaks: bool) -> None:
        if speaks:
            self._nobody_speaks.clear()
        else:
            self._nobody_speaks.set()

    def cancel(self) -> bool:
        """Ends the countdown, also one that is only planned. Returns whether there was one."""
        with self._lock:
            plan, self._plan = self._plan, None
            if plan is None:
                return False
            plan.token.cancel()
            self._emit({"type": "countdown_close"})
            if plan.is_running:
                self._emit({"type": "hint", "text": STOPPED})
        return True

    def _run(self, plan: _Plan) -> None:
        try:
            if not plan.is_running:
                self._wait_for_last_seconds(plan)
                with self._lock:
                    if not self._still_counts(plan):
                        return
                    self._begin(plan)
                self.on_last_seconds(COUNTDOWN[plan.action])
            plan.token.wait(self._seconds)
            if not self._nobody_speaks.wait(LONGEST_HOLD) and self.was_called() and self._plan is plan:
                self.cancel()
                return
            with self._lock:
                # Whoever takes the plan away first decides: this thread, or cancel().
                if not self._still_counts(plan):
                    return
                self._plan = None
                self._emit({"type": "countdown_close"})
            self._pc.power(plan.action)
        except PcProblem as problem:
            self._emit({"type": "hint", "text": str(problem)})
        except Exception:
            log.error("power")

    def _wait_for_last_seconds(self, plan: _Plan) -> None:
        begin = plan.at - timedelta(seconds=self._seconds)
        while (left := (begin - datetime.now()).total_seconds()) > 0 and not plan.token.wait(min(left, LONGEST_WAIT)):
            pass

    def _still_counts(self, plan: _Plan) -> bool:
        if self._plan is not plan:
            return False
        if datetime.now() - plan.at <= MOST_LATE:
            return True
        self._plan = None
        self._emit({"type": "countdown_close"})
        self._emit({"type": "hint", "text": ASLEEP.format(at=plan.at)})
        return False

    def _begin(self, plan: _Plan) -> None:
        plan.at = datetime.now() + timedelta(seconds=self._seconds)
        plan.is_running = True
        self._show(plan, "")

    def _show(self, plan: _Plan, at: str) -> None:
        self._emit({"type": "countdown", "text": TEXTS[plan.action], "seconds": self._seconds, "at": at})
