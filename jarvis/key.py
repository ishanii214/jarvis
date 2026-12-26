"""The owner's keys: finding them, checking their shape and keeping them in the file .env."""

from __future__ import annotations

import io
import re
from typing import TYPE_CHECKING

from dotenv import dotenv_values

from jarvis import log
from jarvis.store import SaveError, plain_reason, read_bytes, write_bytes

if TYPE_CHECKING:
    from jarvis.paths import Paths

NAME = "ANTHROPIC_API_KEY"
ELEVENLABS = "ELEVENLABS_API_KEY"


class KeyProblem(Exception):
    """What was pasted isn't a key. The message is ready for the owner."""


def find_key(paths: Paths, env_key: str | None, name: str = NAME) -> str | None:
    try:
        lines = io.StringIO(read_bytes(paths.env_file).decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError):
        lines = io.StringIO()
    key = (dotenv_values(stream=lines, interpolate=False).get(name) or "").strip() or env_key
    log.hide(key or "")
    return key


def clean_key(text: str) -> str:
    key = _bare(text, NAME)
    if not re.fullmatch(r"sk-ant-[A-Za-z0-9_-]{20,}", key):
        raise KeyProblem(
            "That isn't a whole Claude key. It starts with sk-ant- and is about 100 characters long. The key page shows "
            "a key only once, so if you can't see yours any more, create a new one there and paste it here."
        )
    return key


def clean_voice_key(text: str) -> str:
    key = _bare(text, ELEVENLABS)
    if key.startswith("sk-ant-"):
        raise KeyProblem(
            "That's a Claude key. ElevenLabs has a key of its own. Copy it on the ElevenLabs key page and paste it "
            "here."
        )
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,200}", key):
        raise KeyProblem(
            "That doesn't look like an ElevenLabs key. The key page shows a key only once, so if you can't see yours any "
            "more, create a new one there and paste it here."
        )
    return key


def save_key(paths: Paths, key: str, name: str = NAME) -> None:
    """Replaces the line with this key, or adds it. All other lines stay as they are."""
    log.hide(key)
    lines = (read_env(paths) or b"").splitlines(keepends=True)
    line = f"{name}={key}\n".encode()
    is_key = re.compile(rb"(\xef\xbb\xbf)?\s*(export\s+)?" + name.encode() + rb"\s*(=|$)")
    places = [index for index, old in enumerate(lines) if is_key.match(old)]
    if places:
        lines = [line if index == places[0] else old for index, old in enumerate(lines) if index not in places[1:]]
    else:
        if lines and not lines[-1].endswith((b"\n", b"\r")):
            lines[-1] += b"\n"
        lines.append(line)
    write_bytes(paths.env_file, b"".join(lines))


def read_env(paths: Paths) -> bytes | None:
    """The whole file, for putting it back later. None means that there is none."""
    try:
        return read_bytes(paths.env_file)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise SaveError.about("The key", error) from error


def restore_env(paths: Paths, before: bytes | None) -> None:
    """Puts the file back as it was."""
    if before is not None:
        write_bytes(paths.env_file, before)
        return
    try:
        paths.env_file.unlink(missing_ok=True)
    except OSError as error:
        raise SaveError(f"The key couldn't be removed: {plain_reason(error)}.") from error


def _bare(text: str, name: str) -> str:
    """Removes what gets copied along with a key."""
    return re.sub(r"[\s\"'“”‘’]", "", text).removeprefix(f"{name}=")
