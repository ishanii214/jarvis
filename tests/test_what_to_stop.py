"""FEATURE-2: in Hindi the verb comes last, so "gaana band karo" said while Jarvis speaks is a request and no stop. During a countdown it stays a stop."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from jarvis.voice.engine import Voice

REQUESTS = ["Chrome band karo", "gaana band karo", "गाना बंद करो", "reminder cancel karo", "alarm cancel kar do", "timer stop karo",
            "bolna band karo", "bas gaana band karo", "reminder rehne do"]
STOPS = ["HRS stop", "Jarvis ruko", "Jardis band karo", "जार्विस बंद करो", "band karo", "ruko", "music stop",
         # Nothing can be named in front of these, so it is the misheard name, or a word like "arre"
         "arre ruko", "ab bas karo", "yaar bas", "सर्विस, रुको।", "एचआरएस रुक जाओ", "सर्विस चुप रहो", "yaar chup ho jao"]


def means_stop(words: str, counts_down: bool = False, has_work: bool = True) -> bool:
    engine = SimpleNamespace(_now="en", counts_down=lambda: counts_down, _has_work=lambda window: has_work)
    return Voice._means_stop(engine, SimpleNamespace(kind="wake"), SimpleNamespace(words=words))


@pytest.mark.parametrize("words", REQUESTS)
def test_what_is_named_isnt_jarvis(words: str) -> None:
    assert not means_stop(words)
    assert means_stop(words, counts_down=True), "a shutdown has to end with it"


@pytest.mark.parametrize("words", STOPS)
def test_a_stop_stays_a_stop(words: str) -> None:
    assert means_stop(words) and means_stop(words, counts_down=True)
