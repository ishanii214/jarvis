"""Where Jarvis shows a page to the owner, without asking them to open it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from jarvis.pc.base import Pc


class Viewer(Protocol):
    def show(self, address: str, title: str = "") -> None:
        """Brings the page to the front. The address is one that Jarvis has made or that the rules have let through."""


class OwnersBrowser:
    """The owner's own browser, as long as Jarvis has no window of its own for pages."""

    def __init__(self, pc: Pc) -> None:
        self._pc = pc

    def show(self, address: str, title: str = "") -> None:
        self._pc.open_url(address)
