"""The helper: a process of its own that reads and operates the windows of other programs. link.py starts it.

It gets one line of JSON for each request, and answers with lines of the form [kind, value]. "doing" comes any number of
times while a step takes long. The last line is "answer", "failed", "problem", or "error" for a fault in this code.
"""

from __future__ import annotations

import json
import sys
import traceback
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from jarvis.hands.doing import Hands


def main(jarvis: str, folder: str, *options: str) -> None:
    """jarvis: its process id. folder: for what comtypes generates."""
    sys.path.insert(0, str(Path(__file__).parents[2]))
    from jarvis.hands.doing import Hands

    # Only this module may write there.
    out, sys.stdout = sys.stdout, sys.stderr

    def tell(kind: str, value: object) -> None:
        out.write(json.dumps([kind, value]) + "\n")
        out.flush()

    hands = Hands(int(jarvis), Path(folder), is_test="test" in options)
    hands.on_doing = lambda doing: tell("doing", doing)
    for line in sys.stdin:
        tell(*_answer(hands, json.loads(line)))


def _answer(hands: Hands, request: dict[str, Any]) -> tuple[str, object]:
    from jarvis.hands.link import AppWindow, HandProblem, StepFailed, View, view_as_json

    do = getattr(hands, request.pop("do"))
    # JSON knows neither numbers as keys nor tuples.
    if "expected" in request:
        request["expected"] = {int(number): tuple(state) for number, state in request["expected"].items()}
    if "window" in request:
        request["window"] = AppWindow(**request["window"])
    try:
        result = do(**request)
    except StepFailed as failed:
        return "failed", vars(failed)
    except HandProblem as problem:
        return "problem", problem.kind
    except Exception as error:
        return "error", {"kind": type(error).__name__, "trace": _trace_of(error)}
    if isinstance(result, list):
        return "answer", [asdict(window) for window in result]
    if isinstance(result, View):
        return "answer", view_as_json(result)
    return "answer", asdict(result) if result else None


def _trace_of(error: Exception) -> str:
    """Without its text, which can hold names out of a window, and this goes into the log."""
    frames = traceback.extract_tb(error.__traceback__)
    return " > ".join(f"{Path(frame.filename).name}:{frame.lineno} {frame.name}" for frame in frames)


if __name__ == "__main__":
    main(*sys.argv[1:])
