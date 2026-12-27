"""Which model thinks for Jarvis, which one did before, and the way back."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from jarvis import log

if TYPE_CHECKING:
    from jarvis.settings import Settings


class ModelChoice:
    """before: the model to go back to, or "" if there is none. is_new: the present one hasn't answered yet.

    Whoever needs the model asks here when they need it. Can be used from any thread.
    """

    def __init__(self, settings: Settings, save: Callable[[dict[str, Any]], None]) -> None:
        self.model = settings.model
        self.before = settings.model_before if settings.model_before != settings.model else ""
        self.is_new = settings.model_is_new and bool(self.before)
        # Called without the lock, because it leads to the panel, which has a lock of its own and calls choose() with it.
        self.on_change: Callable[[], None] = lambda: None
        self._save = save
        self._lock = threading.Lock()

    def choose(self, model: str) -> None:
        with self._lock:
            if model == self.model:
                return
            # A model that hasn't answered yet is nothing to go back to.
            is_untried = self.is_new and model != self.before
            self._change(model, before=self.before if is_untried else self.model, is_new=True, why="chosen")
        self.on_change()

    def go_back(self) -> None:
        """Swaps the two, so that it can be done again the other way round."""
        with self._lock:
            if not self.before:
                return
            self._change(self.before, before=self.model, is_new=False, why="back")
        self.on_change()

    def has_answered(self, model: str) -> None:
        with self._lock:
            if self.is_new and model == self.model:
                self.is_new = False
                self._save({"model_is_new": False})

    def turned_down(self, model: str) -> None:
        """This new model doesn't work, so the one before it is back, unless the owner has chosen yet another."""
        with self._lock:
            if not self.before or model != self.model:
                return
            self._change(self.before, before="", is_new=False, why="turned_down")
        self.on_change()

    def _change(self, model: str, *, before: str, is_new: bool, why: str) -> None:
        self.model, self.before, self.is_new = model, before, is_new
        log.event("model", now=model, before=before, why=why)
        self._save({"model": model, "model_before": before, "model_is_new": is_new})
