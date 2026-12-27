"""The stand-in for WhatsApp Web at its real address, for the tests and for trials with the real Claude."""
from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from edge_wire import PAGES, Site
from jarvis.tools import browsing, whatsapp
from web_bench import WebBench

ADDRESS = "https://web.whatsapp.com"


class WhatsAppBench(WebBench):
    """scene says how the page looks and behaves. See tests\\pages\\whatsapp.html."""

    def __init__(self, edge: Any, site: Site, base: Path, monkeypatch: pytest.MonkeyPatch, modules: tuple[Any, ...] = (whatsapp, browsing)) -> None:
        super().__init__(edge, site, base, monkeypatch, modules, ADDRESS)
        self._site = site
        self.scene()

    def scene(self, **scene: Any) -> None:
        """A fresh page, with nothing kept from the one before."""
        name = uuid.uuid4().hex
        begins = f"if (localStorage.test !== '{name}') {{ localStorage.clear(); localStorage.test = '{name}'; localStorage.scene = {json.dumps(json.dumps(scene))}; }}"
        whole = (PAGES / "whatsapp.html").read_text(encoding="utf-8").replace("<script>", f"<script>{begins}</script>\n<script>", 1)
        for path in ("/", "/send"):
            self._site.put(path, whole)

    @property
    def sent(self) -> list[dict[str, Any]]:
        """What has gone out."""
        return json.loads(self.page.run("localStorage.sent || '[]'"))

    @property
    def texts(self) -> list[tuple[str, str]]:
        return [(one["chat"], one.get("text", "")) for one in self.sent]
