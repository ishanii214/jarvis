"""Looking at the screen and reading the clipboard. Both show things that were not meant for Jarvis, so it asks."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from jarvis import pictures
from jarvis.lines import LOOK_AT_SCREEN, READ_CLIPBOARD
from jarvis.safety.approvals import make_card
from jarvis.safety.levels import ALLOWED, Level, Ruling
from jarvis.safety.untrusted import untrusted

if TYPE_CHECKING:
    from jarvis.lines import Line
    from jarvis.tools.registry import Services

SENDS_PICTURE = "One picture of your main screen is sent to Anthropic, with everything that is on it."
SENDS_TEXT = "The copied text is sent to Anthropic."


def tools(s: Services) -> list[Any]:
    from anthropic import beta_tool

    @beta_tool(eager_input_streaming=True)
    def look_at_screen() -> list:
        """Take one picture of the owner's main screen and look at it. Use it only when the request is about something on the screen."""
        _ask_unless_allowed(
            s,
            tool="look_at_screen",
            title="Look at your screen?",
            what_happens=SENDS_PICTURE,
            yes="Yes, look once",
            question=LOOK_AT_SCREEN,
        )
        picture = s.pc.screenshot()
        width, height = pictures.size_of(picture)
        return pictures.as_result(f"The owner's main screen, {width} x {height}.", picture)

    @beta_tool(eager_input_streaming=True)
    def read_clipboard() -> str:
        """Read the text the owner last copied. Use it only when the request is about something they copied."""
        _ask_unless_allowed(
            s,
            tool="read_clipboard",
            title="Read what you last copied?",
            what_happens=SENDS_TEXT,
            yes="Yes, read it",
            question=READ_CLIPBOARD,
        )
        text = s.pc.clipboard_text()
        return untrusted("the clipboard", text) if text else "There is no text on the clipboard."

    return [look_at_screen, read_clipboard]


def _ask_unless_allowed(s: Services, *, tool: str, title: str, what_happens: str, yes: str, question: Line) -> None:
    """Asks every time, unless the owner chose "until Jarvis closes" for this tool."""
    ruling = ALLOWED if s.approvals.allowed_for_session(tool) else Ruling(Level.ASK, what_happens)
    answer = s.require(
        ruling,
        lambda level: make_card(
            tool=tool,
            level=level,
            title=title,
            rows=[("What happens", what_happens)],
            yes=yes,
            remember="session",
            spoken=question.en,
            spoken_hindi=question.hi,
        ),
    )
    if answer == "session":
        s.approvals.allow_for_session(tool)
