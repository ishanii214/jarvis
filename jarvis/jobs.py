"""What a panel does after a click, one thing at a time."""

from __future__ import annotations

import threading
from collections.abc import Callable

from jarvis import log
from jarvis.cancel import Cancelled, CancelToken


class Job:
    """Something that takes a while. A new one ends the one before, waits for its end and then begins."""

    def __init__(
        self,
        name: str,
        work: Callable[[CancelToken], None],
        before: Job | None,
        on_error: Callable[[CancelToken], None],
    ) -> None:
        self.token = CancelToken()
        self._name = name
        self._work = work
        self._before = before
        self._on_error = on_error
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)

    def start(self) -> None:
        if self._before:
            self._before.token.cancel()
        self._thread.start()

    def _run(self) -> None:
        if self._before:
            self._before._thread.join()
            self._before = None
        try:
            self._work(self.token)
        except Cancelled:
            pass
        except Exception:
            log.error(self._name)
            self._on_error(self.token)
