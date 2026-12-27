"""Printing a page of Jarvis's own into a PDF, with the Edge that every Windows 11 has. No window opens."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

from jarvis.errors import ToolFailed
from jarvis.pc.child import child_environment, run_child, work_folder

if TYPE_CHECKING:
    from jarvis.cancel import CancelToken
    from jarvis.paths import Paths

SECONDS = 60
IN_PROGRAMS = Path("Microsoft", "Edge", "Application", "msedge.exe")
OPTIONS = (
    "--headless",
    "--disable-gpu",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-sync",
    "--no-first-run",
    "--no-default-browser-check",
    "--no-pdf-header-footer",
)
FAILED = "The PDF couldn't be made. A Word file with the same text would work."


def print_page(page: str, paths: Paths, token: CancelToken) -> bytes:
    """page: a whole web page that needs nothing from elsewhere. Edge gets a profile of its own, not the owner's."""
    edge = _edge()
    with work_folder(paths) as folder:
        source, target = folder / "page.html", folder / "page.pdf"
        source.write_text(page, encoding="utf-8")
        args = [str(edge), *OPTIONS, f"--user-data-dir={folder / 'edge'}", f"--print-to-pdf={target}", source.as_uri()]
        run_child(args, folder, child_environment(paths, dry_run=False), SECONDS, token, leaves_nothing=True)
        try:
            data = target.read_bytes()
        except OSError as error:
            raise ToolFailed(FAILED) from error
    if not data.startswith(b"%PDF"):
        raise ToolFailed(FAILED)
    return data


def _edge() -> Path:
    for variable in ("ProgramFiles(x86)", "ProgramFiles"):
        edge = Path(os.environ.get(variable, ""), IN_PROGRAMS)
        if edge.is_absolute() and edge.exists():
            return edge
    raise ToolFailed(f"{FAILED} Microsoft Edge isn't on this PC, and Jarvis prints with it.")
