"""Looking at the screen and reading the clipboard. Both show things that were not meant for Jarvis, so it asks, unless
the owner has just asked for it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from jarvis import pictures
from jarvis.brain.tool import tool
from jarvis.lines import LOOK_AT_SCREEN, READ_CLIPBOARD
from jarvis.safety.approvals import make_card
from jarvis.safety.levels import ALLOWED, Level, Ruling
from jarvis.safety.untrusted import untrusted

if TYPE_CHECKING:
    from jarvis.lines import Line
    from jarvis.tools.registry import Services

SENDS_PICTURE = Ruling(
    Level.ASK, "One picture of your main screen is sent to Anthropic, with everything that is on it.", "look"
)
SENDS_TEXT = Ruling(Level.ASK, "The copied text is sent to Anthropic.", "clipboard")


def tools(s: Services) -> list[Any]:
    @tool
    def look_at_screen() -> list:
        """Take one picture of the owner's main screen and look at it. Use it only when the request is about something on the screen."""
        _ask_unless_allowed(
            s,
            tool="look_at_screen",
            title="Look at your screen?",
            asks=SENDS_PICTURE,
            yes="Yes, look once",
            question=LOOK_AT_SCREEN,
        )
        picture = s.pc.screenshot()
        width, height = pictures.size_of(picture)
        return pictures.as_result(f"The owner's main screen, {width} x {height}.", picture)

    @tool
    def read_clipboard() -> str:
        """Read the text the owner last copied. Use it only when the request is about something they copied."""
        _ask_unless_allowed(
            s,
            tool="read_clipboard",
            title="Read what you last copied?",
            asks=SENDS_TEXT,
            yes="Yes, read it",
            question=READ_CLIPBOARD,
        )
        text = s.pc.clipboard_text()
        return untrusted("the clipboard", text) if text else "There is no text on the clipboard."

    return [look_at_screen, read_clipboard]


def _ask_unless_allowed(s: Services, *, tool: str, title: str, asks: Ruling, yes: str, question: Line) -> None:
    """Asks every time, unless the owner chose "until Jarvis closes" for this tool."""
    answer = s.require(
        ALLOWED if s.approvals.allowed_for_session(tool) else asks,
        lambda level: make_card(
            tool=tool,
            level=level,
            title=title,
            rows=[("What happens", asks.reason)],
            yes=yes,
            remember="session",
            spoken=question.en,
            spoken_hindi=question.hi,
        ),
    )
    if answer == "session":
        s.approvals.allow_for_session(tool)
