"""Opening Jarvis by itself when the owner signs in to Windows."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from jarvis.lines import START_WITH_WINDOWS
from jarvis.safety.approvals import make_card
from jarvis.safety.levels import ALLOWED, Level, Ruling

if TYPE_CHECKING:
    from jarvis.tools.registry import Services

OPENS_BY_ITSELF = Ruling(Level.ASK, "Jarvis would open by itself from then on.")
WHAT_HAPPENS = (
    "Jarvis opens by itself, minimised, whenever you sign in. If the microphone is on, it listens for "
    '"Hey Jarvis" from then on. It needs about 700 MB of memory.'
)
TO_UNDO_IT = "Tell Jarvis, or switch it off in Windows under Settings, Apps, Startup. It may be called Python there."


def tools(s: Services) -> list[Any]:
    from anthropic import beta_tool

    @beta_tool(eager_input_streaming=True)
    def start_with_windows(on: bool) -> str:
        """Have Jarvis open by itself, minimised, whenever the owner signs in to Windows, or stop that. Reminders sound only while Jarvis is open.

        Args:
            on: true to start with Windows, false to stop it.
        """
        if s.pc.starts_with_windows() == on:
            return "Jarvis already starts with Windows." if on else "Jarvis doesn't start with Windows anyway."
        s.require(
            OPENS_BY_ITSELF if on else ALLOWED,
            lambda level: make_card(
                tool="start_with_windows",
                level=level,
                title="Start Jarvis with Windows?",
                rows=[("What happens", WHAT_HAPPENS), ("To undo it", TO_UNDO_IT)],
                yes="Yes, start it with Windows",
                spoken=START_WITH_WINDOWS.en,
                spoken_hindi=START_WITH_WINDOWS.hi,
            ),
        )
        s.pc.start_with_windows(on)
        if on:
            return "Jarvis will open by itself, minimised, whenever the owner signs in to Windows."
        return "Jarvis won't open by itself any more."

    return [start_with_windows]
