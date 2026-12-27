"""Fetches public files for a site: pictures, fonts and pages. Of the owner nothing goes along, not even a name. What
stands on a page can't lead it to this PC or to other devices at the owner's."""

from __future__ import annotations

import ipaddress
import json
import socket
from functools import cache
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

    from httpx2 import Request

    from jarvis.cancel import CancelToken

AGENT = "SiteBuilder/1.0"
SECONDS = 20.0
MOST_BYTES = 12_000_000
LONGEST_WAIT = 12.0


class WebProblem(Exception):
    """It couldn't be fetched. The message is one plain sentence."""


class Web:
    """Keeps its connections, so that many small files come quickly. Several threads may use it at once. is_open: False
    in a trial run, where nothing is fetched."""

    def __init__(self, token: CancelToken, is_open: bool = True) -> None:
        import httpx2

        self._token = token
        self._is_open = is_open
        self._client = httpx2.Client(
            headers={"User-Agent": AGENT},
            timeout=SECONDS,
            follow_redirects=True,
            limits=httpx2.Limits(max_connections=8, max_keepalive_connections=8),
            event_hooks={"request": [_must_be_public]},
        )

    def get(self, address: str, query: Mapping[str, Any] | None = None, most: int = MOST_BYTES) -> bytes:
        """The content of an address. When the other side asks to wait a moment, it waits once."""
        import httpx2

        if not self._is_open:
            raise WebProblem("This is a trial run without the internet.")
        for is_last in (False, True):
            self._token.check()
            try:
                with self._client.stream("GET", address, params=query) as answer:
                    wait = _seconds(answer.headers.get("Retry-After", "")) if answer.status_code in (429, 503) else 0
                    if wait and not is_last:
                        self._token.wait(min(wait, LONGEST_WAIT))
                        continue
                    if answer.status_code != 200:
                        raise WebProblem(f"The site answered with {answer.status_code}.")
                    data = bytearray()
                    for piece in answer.iter_bytes():
                        self._token.check()
                        data += piece
                        if len(data) > most:
                            raise WebProblem("That is too large.")
                    return bytes(data)
            except httpx2.HTTPError as failed:
                raise WebProblem("There is no connection.") from failed
        raise WebProblem("The site is too busy.")

    def json(self, address: str, query: Mapping[str, Any]) -> dict[str, Any]:
        try:
            value = json.loads(self.get(address, query))
        except ValueError as failed:
            raise WebProblem("The site sent something unreadable.") from failed
        return value if isinstance(value, dict) else {}

    def close(self) -> None:
        self._client.close()


def _must_be_public(request: Request) -> None:
    """Runs before every request, also before one to which another site has pointed."""
    if request.url.scheme not in ("http", "https") or not is_public(request.url.host):
        raise WebProblem("That isn't a public address.")


@cache
def is_public(host: str) -> bool:
    try:
        found = {str(answer[4][0]) for answer in socket.getaddrinfo(host, None)}
    except OSError:
        # The request itself will say that there is no connection.
        return True
    return all(ipaddress.ip_address(one.partition("%")[0]).is_global for one in found)


def _seconds(text: str) -> float:
    return float(text) if text.strip().isdigit() else 3.0
