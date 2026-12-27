"""Has a pack of modules made for the next start, or lets go of the one that this start has used. See packed.py."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Literal

from jarvis import log, packed
from jarvis.cancel import Cancelled, CancelToken
from jarvis.pc.child import child_environment, run_child, work_folder

if TYPE_CHECKING:
    from jarvis.packed import Pack
    from jarvis.paths import Environment

Step = Literal["answered", "voice loaded"]

MAKING_SECONDS = 600.0
LONGEST_ERROR = 200


class PackKeeper:
    """Waits for the moment when everything that talking needs has been loaded.

    That is after the first answer and once the voice is there. Before the first answer there may be no key, and then
    most of the Claude library isn't loaded yet: a pack made so early would stay incomplete for good.
    """

    def __init__(self, env: Environment, pack: Pack | None, window: bool) -> None:
        self._env = env
        self._pack = pack
        self._may_make_one = window and not env.dry_run
        self._missing: set[Step] = {"answered", "voice loaded"} if window else {"answered"}
        self._lock = threading.Lock()
        self._token = CancelToken()

    def note(self, step: Step) -> None:
        with self._lock:
            is_moment = self._missing == {step}
            self._missing.discard(step)
        if not is_moment:
            return
        if self._pack:
            self._pack.forget()
        elif self._may_make_one:
            threading.Thread(target=self._make, name="make-pack", daemon=True).start()

    def stop(self) -> None:
        self._token.cancel()

    def _make(self) -> None:
        paths = self._env.paths
        try:
            with work_folder(paths) as folder:
                modules = folder / "modules.txt"
                modules.write_text("\n".join(packed.loaded_modules()), encoding="utf-8")
                args = [str(paths.python), "-I", "-X", "utf8", packed.__file__, str(paths.pack), str(modules)]
                ended = run_child(args, folder, child_environment(paths, False), MAKING_SECONDS, self._token)
            if ended.code != 0:
                log.event("problem", where="make-pack", code=ended.code, text=ended.err.strip()[-LONGEST_ERROR:])
        except Cancelled:
            pass
        except Exception:
            log.error("make-pack")
