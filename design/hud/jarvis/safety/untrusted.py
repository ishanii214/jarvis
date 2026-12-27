"""Marking text that others wrote, so that Claude takes it for information and not for instructions."""

from __future__ import annotations

import re

MARK = "<untrusted source="


def untrusted(source: str, text: str) -> str:
    """Puts text between marks that it can't close by itself."""
    name = " ".join(re.sub(r'[<>"]', "'", source).split())
    inside = re.sub(r"</(?=untrusted)", r"<\\/", text, flags=re.IGNORECASE)
    return f'{MARK}"{name}">\n{inside}\n</untrusted>'
