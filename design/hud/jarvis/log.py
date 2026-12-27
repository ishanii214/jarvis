"""The log file: one line per event, and never anything private."""

from __future__ import annotations

import json
import logging
import re
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from jarvis.paths import Paths

MAX_BYTES = 1_000_000
OLD_FILES = 5
ERROR_TEXT = 200

# The texts that are never written, and what stands in their place.
_hidden: dict[str, str] = {}

_logger = logging.getLogger("jarvis")
_logger.addHandler(logging.NullHandler())
_logger.propagate = False


def log_file(paths: Paths) -> Path:
    return paths.logs / "jarvis.log"


def console_file(paths: Paths) -> Path:
    return paths.logs / "console.log"


def start_logging(paths: Paths, to_console: bool) -> None:
    handlers: list[logging.Handler] = [
        RotatingFileHandler(log_file(paths), maxBytes=MAX_BYTES, backupCount=OLD_FILES, encoding="utf-8")
    ]
    if to_console:
        handlers.append(logging.StreamHandler(sys.stderr))
    for handler in handlers:
        handler.setFormatter(_Line())
    _logger.setLevel(logging.INFO)
    _logger.handlers = handlers
    # Libraries write here too, from WARNING up. Below that, the network library logs addresses.
    root = logging.getLogger()
    root.setLevel(logging.WARNING)
    root.handlers = handlers


def stop_logging() -> None:
    """Writes out what is left. Nothing is logged after this."""
    logging.shutdown()


def event(name: str, **facts: str | int | float | bool | None) -> None:
    """Writes one line: time, name, key=value."""
    _logger.info(_join(name, facts))


def error(where: str) -> None:
    """Writes the exception that is being handled, with its trace."""
    kind, problem, trace = sys.exc_info()
    if kind is None:
        return
    _logger.error(_join("error", {"where": where} | _facts_of(problem, trace)))


def hide(secret: str) -> None:
    """From now on redact() replaces this text wherever it turns up."""
    if secret:
        beginning = re.match(r"(sk-ant-|sk_)?", secret)[0]
        _hidden[secret] = f"{beginning}[removed]"


def redact(text: str) -> str:
    """Replaces what is hidden, and anything that looks like a key."""
    for secret, instead in tuple(_hidden.items()):
        text = text.replace(secret, instead)
    text = re.sub(r"sk-ant-[\w-]+", "sk-ant-[removed]", text)
    return re.sub(r"\bsk_[A-Za-z0-9]{20,}", "sk_[removed]", text)


class _Line(logging.Formatter):
    """Makes one redacted line of any record, also of those that come from a library."""

    def format(self, record: logging.LogRecord) -> str:
        if record.name == _logger.name:
            text = record.getMessage()
        else:
            facts: dict[str, object] = {"where": record.name, "level": record.levelname.lower()}
            if record.exc_info and record.exc_info[1]:
                facts |= _facts_of(record.exc_info[1], record.exc_info[2])
            else:
                facts["text"] = redact(record.getMessage())[:ERROR_TEXT]
            text = _join("error", facts)
        return redact(f"{self.formatTime(record)} {text}")


def _facts_of(problem: BaseException | None, trace: object) -> dict[str, object]:
    frames = traceback.extract_tb(trace)
    steps = " > ".join(f"{Path(frame.filename).name}:{frame.lineno} {frame.name}" for frame in frames)
    # Half a key wouldn't be recognised any more, so the keys go before the text is cut.
    return {"kind": type(problem).__name__, "text": redact(str(problem))[:ERROR_TEXT], "trace": steps}


def _join(name: str, facts: dict[str, object]) -> str:
    return " ".join([name, *(f"{key}={_value(value)}" for key, value in facts.items())])


def _value(value: object) -> str:
    if isinstance(value, float):
        return f"{value:.2f}"
    if value is None or isinstance(value, bool):
        return json.dumps(value)
    text = str(value)
    return text if re.fullmatch(r"[^\s\"=]+", text) else json.dumps(text, ensure_ascii=False)
