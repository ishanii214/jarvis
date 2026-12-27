"""Making videos on a thread of their own: a short one is waited for, a long one goes on beside the conversation."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from jarvis import log
from jarvis.cancel import Cancelled, CancelToken, run_blocking
from jarvis.lines import VIDEO_FAILED, VIDEO_READY

if TYPE_CHECKING:
    from collections.abc import Callable

    from jarvis.lines import Line

# What comes next often needs the new video, such as sending it. So the conversation waits for it that long.
PATIENCE = 60.0
# When it is certain that the next step needs it
LONG_PATIENCE = 1200.0


@dataclass(eq=False)
class _Job:
    token: CancelToken = field(default_factory=CancelToken)
    over: threading.Event = field(default_factory=threading.Event)
    result: str = ""
    error: BaseException | None = None


def _not_told(line: Line) -> None:
    pass


class Studio:
    def __init__(self, announce: Callable[[Line], None] = _not_told) -> None:
        self._announce = announce
        self._lock = threading.Lock()
        # Those that nobody waits for any more
        self._beside: list[_Job] = []

    def make(self, work: Callable[[CancelToken], str], token: CancelToken, is_needed: bool = False) -> str | None:
        """What work returns, or None when it takes long. Then it goes on, and the owner is told when it is ready.
        is_needed: whether something is to be done with it right away, which is worth a longer wait.

        A stop ends it as long as it is waited for.
        """
        job = _Job()
        unregister = token.on_cancel(job.token.cancel)
        threading.Thread(target=self._run, args=(job, work), name="studio", daemon=True).start()
        try:
            job.over.wait(LONG_PATIENCE if is_needed else PATIENCE)
            with self._lock:
                if not job.over.is_set():
                    self._beside.append(job)
                    return None
        finally:
            unregister()
        if job.error:
            raise job.error
        return job.result

    def stop(self) -> bool:
        """Ends what goes on beside the conversation. Whether there was something."""
        with self._lock:
            jobs = list(self._beside)
        for job in jobs:
            job.token.cancel()
        return bool(jobs)

    def _run(self, job: _Job, work: Callable[[CancelToken], str]) -> None:
        try:
            job.result = run_blocking(lambda: work(job.token), job.token, "video")
        except BaseException as error:
            job.error = error
        with self._lock:
            job.over.set()
            is_beside = job in self._beside
            if is_beside:
                self._beside.remove(job)
        if is_beside and not isinstance(job.error, Cancelled):
            if job.error:
                log.event("problem", where="video", text=str(job.error)[:300])
            self._announce(VIDEO_FAILED if job.error else VIDEO_READY)
