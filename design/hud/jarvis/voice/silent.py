"""What takes the place of the voice in --text."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


class Silent:
    """Stands in for the speaker, the engine, the speech feed, ElevenLabs and its panel.

    Its methods do nothing, and it is never busy.
    """

    speaking = on = said_something = is_wanted = False
    current = ""
    threads = ()

    def __getattr__(self, name: str) -> Callable[..., None]:
        def do_nothing(*args: Any) -> None:
            pass

        return do_nothing
