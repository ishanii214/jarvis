"""Which programs are running, how much of the PC they use, and which of them can be asked to close."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from jarvis import status

if TYPE_CHECKING:
    from jarvis.pc.base import Pc

LOOK_SECONDS = 1.0
MOST_BY_MEMORY = 9
MOST_BY_PROCESSOR = 4
MEGABYTE = 1024**2
CLOSING_SECONDS = 4.0
LOOK_AGAIN = 0.3

# What nobody would know by the name of its file
KNOWN_AS = {
    "svchost.exe": "Windows services",
    "msmpeng.exe": "Windows Defender",
    "explorer.exe": "File Explorer",
    "dwm.exe": "Windows desktop",
    "searchhost.exe": "Windows search",
    "msedgewebview2.exe": "WebView2, for Jarvis and others",
    "msedge.exe": "Microsoft Edge",
    "wmiprvse.exe": "Windows management",
    "runtimebroker.exe": "Windows app permissions",
    "pmropn.exe": "PremierOpinion",
    "pythonw.exe": "Python, for Jarvis",
    "python.exe": "Python",
}


def programs(pc: Pc) -> list[dict[str, Any]]:
    """The biggest and the busiest ones, the biggest first. Takes a second, because the processor is measured."""
    _, shares = status.processor_use(LOOK_SECONDS)
    sizes = status.memory_by_program()
    names = _names(pc)
    listed = {name for name, _ in sizes.most_common(MOST_BY_MEMORY)}
    listed |= {name for name, share in shares.most_common(MOST_BY_PROCESSOR) if share >= 1}
    return [
        {
            "program": name,
            "name": _name(name, names),
            "cpu": round(shares[name]),
            "memory": round(sizes[name] / MEGABYTE),
            "can_close": name.lower() in names,
        }
        for name in sorted(listed, key=lambda name: sizes[name], reverse=True)
    ]


def _names(pc: Pc) -> dict[str, str]:
    """What the programs with a window call themselves."""
    return {window.program.lower(): window.description for window in pc.windows()}


def _name(program: str, names: dict[str, str]) -> str:
    return KNOWN_AS.get(program.lower()) or names.get(program.lower()) or re.sub("(?i)[.]exe$", "", program)


def close(program: str, pc: Pc, is_over: Callable[[float], bool]) -> str:
    """Clicks the X on all windows of a program, and says what came of it."""

    def left() -> list[Any]:
        return [window for window in pc.windows() if window.program.lower() == program.lower()]

    found = left()
    if not found:
        return "It has no open window any more."
    for window in found:
        pc.close_window(window.handle)
    until = time.monotonic() + CLOSING_SECONDS
    while left():
        if time.monotonic() >= until or is_over(LOOK_AGAIN):
            return f"{found[0].description} is still open. It may be asking you to save something."
    return f"{found[0].description} is closed."
