"""Whether Jarvis speaks up by itself."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from jarvis.brain.tool import tool
from jarvis.errors import ToolFailed

if TYPE_CHECKING:
    from jarvis.tools.registry import Services

Switch = Literal["same", "on", "off"]


def tools(s: Services) -> list[Any]:
    @tool
    def speak_up(
        briefing: Literal["same", "on", "off"] = "same", warnings: Literal["same", "on", "off"] = "same"
    ) -> str:
        """Whether the app speaks up by itself, without being asked. briefing is once every morning when the owner is there: the day, the weather and today's reminders. warnings are about a low battery and a full drive. Without arguments it only tells how it is set. It doesn't give a briefing now: for that, use weather and list_reminders.

        Args:
            briefing: on or off for the briefing in the morning, same to leave it.
            warnings: on or off for the warnings, same to leave them.
        """
        if not s.herald or not s.save_values:
            raise ToolFailed("Jarvis doesn't speak up by itself here.")
        changes: dict[str, bool] = {}
        if briefing != "same":
            s.herald.briefing = changes["morning_briefing"] = briefing == "on"
        if warnings != "same":
            s.herald.warnings = changes["warnings"] = warnings == "on"
        if changes:
            s.save_values(changes)
        said = " and ".join(
            f"the {name} {'are' if name == 'warnings' else 'is'} {'on' if is_on else 'off'}"
            for name, is_on in (("morning briefing", s.herald.briefing), ("warnings", s.herald.warnings))
        )
        return f"{said[0].upper()}{said[1:]}."

    return [speak_up]
