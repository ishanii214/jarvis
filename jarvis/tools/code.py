"""Running scripts. The owner sees the exact text and is asked every time, unless the script only calculates."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from jarvis.brain.tool import tool
from jarvis.errors import PARTLY_DONE, ToolFailed
from jarvis.lines import RUN_SCRIPT
from jarvis.safety.approvals import Block, make_card
from jarvis.safety.calculations import only_calculates
from jarvis.safety.levels import ALLOWED, Level, Ruling
from jarvis.safety.untrusted import untrusted

if TYPE_CHECKING:
    from jarvis.cancel import CancelToken
    from jarvis.pc.base import ChildResult
    from jarvis.tools.registry import Services

LONGEST_SECONDS = 600

RUNS_CODE = Ruling(Level.ASK, "It can do anything you can do on this PC.")


def tools(s: Services) -> list[Any]:
    @tool
    def run_powershell(script: str, purpose: str, timeout_seconds: int = 60) -> str:
        """Run a Windows PowerShell 5.1 script on the PC and get its output. The owner sees the exact script and is asked every time, so use it only when no other tool does the job.

        Each run starts fresh and remembers nothing from the last one. Nobody can answer a question while it runs.

        Args:
            script: The complete script.
            purpose: One plain sentence that tells the owner what this does and why.
            timeout_seconds: 1 to 600. The script is stopped after this long.
        """
        return _run(s, "run_powershell", "PowerShell", s.pc.powershell, script, purpose, timeout_seconds, RUNS_CODE)

    @tool
    def run_python(code: str, purpose: str, timeout_seconds: int = 60) -> str:
        """Run a Python 3.13 script on the PC and get what it prints. Good for calculations and for a quick look at data. A script that only calculates runs at once: one that imports nothing but math, statistics, decimal, fractions, datetime, calendar, random, re, json, string, itertools, functools or collections, and touches no file, no network and no names with two underscores. For any other the owner sees the exact code and is asked every time.

        Each run starts fresh and remembers nothing from the last one. Besides the standard library it can use requests, bs4, openpyxl, pypdf, docx, PIL, psutil and numpy.

        Args:
            code: The complete script. Print whatever you need to see.
            purpose: One plain sentence that tells the owner what this does and why.
            timeout_seconds: 1 to 600. The script is stopped after this long.
        """
        ruling = ALLOWED if only_calculates(code) else RUNS_CODE
        return _run(s, "run_python", "Python", s.pc.python, code, purpose, timeout_seconds, ruling)

    return [run_powershell, run_python]


def _run(
    s: Services,
    tool: str,
    language: str,
    start: Callable[[str, int, CancelToken], ChildResult],
    script: str,
    purpose: str,
    seconds: int,
    ruling: Ruling,
) -> str:
    if not 1 <= seconds <= LONGEST_SECONDS:
        raise ToolFailed(f"timeout_seconds must be from 1 to {LONGEST_SECONDS}.")
    if not script.strip():
        raise ToolFailed("The script is empty, so there is nothing to run.")
    s.require(
        ruling,
        lambda level: make_card(
            tool=tool,
            level=level,
            title=f"Run this {language} script?",
            rows=[
                ("Jarvis says", purpose),
                ("Warning", RUNS_CODE.reason),
                ("Time limit", f"{seconds} second{'' if seconds == 1 else 's'}"),
            ],
            blocks=[Block("Script", "code", script)],
            yes="Yes, run it",
            spoken=RUN_SCRIPT.en,
            spoken_hindi=RUN_SCRIPT.hi,
        ),
    )
    s.has_acted.set()
    ended = start(script, seconds, s.token)
    parts = [ended.out.rstrip(), f"[errors]\n{ended.err}".rstrip() if ended.err else ""]
    written = "\n".join(part for part in parts if part)
    output = untrusted(f"output of the {language} script", written) if written else "(no output)"
    if ended.timed_out:
        raise ToolFailed(f"Stopped after {seconds} seconds, because it was still running. {PARTLY_DONE}\n{output}")
    text = f"Exit code: {ended.code}\nTook: {ended.seconds:.1f} s\n{output}"
    if ended.code != 0:
        raise ToolFailed(text)
    return text
