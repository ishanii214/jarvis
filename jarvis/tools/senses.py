"""Looking at the screen or through the camera, and the clipboard. What they show was not meant for Jarvis, and what is
copied takes the place of something, so it asks, unless the owner has just asked for it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from jarvis import pictures
from jarvis.brain.tool import tool
from jarvis.errors import ToolFailed
from jarvis.lines import COPY_TEXT, LOOK_AT_SCREEN, LOOK_THROUGH_CAMERA, READ_CLIPBOARD
from jarvis.safety.approvals import Block, make_card
from jarvis.safety.levels import ALLOWED, Level, Ruling
from jarvis.safety.untrusted import untrusted

if TYPE_CHECKING:
    from jarvis.lines import Line
    from jarvis.tools.registry import Services

SENDS_PICTURE = Ruling(
    Level.ASK, "One picture of your main screen is sent to Anthropic, with everything that is on it.", "look"
)
SENDS_VIEW = Ruling(
    Level.ASK,
    "The camera is on for about two seconds. One picture is sent to Anthropic, and none is kept here.",
    "camera",
)
SENDS_TEXT = Ruling(Level.ASK, "The copied text is sent to Anthropic.", "clipboard")
REPLACES = Ruling(Level.ASK, "It takes the place of what you last copied.", "clipboard")
CAMERA_SEES = (
    "What the camera of this PC sees now, {size}. It isn't mirrored: whoever sits in front of the PC has on their "
    "right what is on the left here."
)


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
    def look_through_camera() -> list:
        """Take one picture with the camera of this PC and look at it. Use it when the owner wants you to see them, something they hold up, or what is in front of the PC."""
        s.require(
            SENDS_VIEW,
            lambda level: make_card(
                tool="look_through_camera",
                level=level,
                title="Look through the camera?",
                rows=[("What happens", SENDS_VIEW.reason)],
                yes="Yes, look once",
                spoken=LOOK_THROUGH_CAMERA.en,
                spoken_hindi=LOOK_THROUGH_CAMERA.hi,
            ),
        )
        picture = s.pc.camera_picture(s.token)
        width, height = pictures.size_of(picture)
        return pictures.as_result(CAMERA_SEES.format(size=f"{width} x {height}"), picture)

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

    @tool
    def copy_text(text: str) -> str:
        """Put a text on the clipboard, so that the owner can paste it anywhere with Ctrl+V. Use it when they want something copied, or ready to paste, such as a message, a caption or an address.

        Args:
            text: Exactly what they will paste, without markdown.
        """
        if not text.strip():
            raise ToolFailed("There is nothing to copy.")
        s.require(
            REPLACES,
            lambda level: make_card(
                tool="copy_text",
                level=level,
                title="Copy this text?",
                rows=[("What happens", REPLACES.reason)],
                blocks=[Block("Text", "text", text)],
                yes="Yes, copy it",
                spoken=COPY_TEXT.en,
                spoken_hindi=COPY_TEXT.hi,
            ),
        )
        s.pc.copy_text(text)
        return f"Copied {len(text):,} characters. The owner can paste them with Ctrl+V."

    return [look_at_screen, look_through_camera, read_clipboard, copy_text]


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
