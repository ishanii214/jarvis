"""Working on a web page in Jarvis's own browser window. How that is done is in jarvis\\browser."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from jarvis.brain.tool import tool
from jarvis.errors import ToolFailed

if TYPE_CHECKING:
    from jarvis.tools.registry import Services

NO_BROWSER = "Jarvis's own browser isn't there right now."


def tools(s: Services) -> list[Any]:
    @tool
    def use_browser(task: str, address: str = "") -> str:
        """Do something on a web site in your own browser window, by yourself: find, compare and read things there, fill in forms, press buttons, save files. The owner sees the window. They are asked before anything is booked, deleted or agreed to, and before anything is sent or saved that they haven't said themselves. Sign-ins made in it last. It can't sign in, pay, or use passwords and codes. For a quick fact use web_search, and for a page the owner only wants to see, open_website.

        Args:
            task: Everything it needs, because it can't see this conversation: what to do, the exact names, texts and values, a message word for word as the owner said it, what to report back, and where to stop.
            address: Where to begin, such as "https://www.irctc.co.in". Without it the work goes on with the page that is open there.
        """
        if s.web is None:
            raise ToolFailed(NO_BROWSER)
        return s.web.browse(address, task, s)

    return [use_browser]
