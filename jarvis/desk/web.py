"""Fetches the weather and the news. Of the owner nothing goes along but the place and the topic they have chosen."""

from __future__ import annotations

import gzip
import zlib
from collections.abc import Mapping
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SECONDS = 10
MOST_BYTES = 4_000_000


class WebProblem(Exception):
    """It couldn't be fetched. The message is one plain sentence."""


def fetch(address: str, query: Mapping[str, str | int | float]) -> bytes:
    request = Request(f"{address}?{urlencode(query)}", headers={"Accept-Encoding": "gzip"})
    try:
        with urlopen(request, timeout=SECONDS) as answer:
            data = answer.read(MOST_BYTES)
            return gzip.decompress(data) if answer.headers.get("Content-Encoding") == "gzip" else data
    except (OSError, HTTPException, EOFError, zlib.error) as failed:
        # Trouble with the network is an OSError, also a refusal by the site. The others: an answer that broke off.
        code = getattr(failed, "code", None)
        raise WebProblem(f"The site answered with error {code}." if code else "There is no connection.") from failed
