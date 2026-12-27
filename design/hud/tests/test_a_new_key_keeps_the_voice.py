"""FEATURE-1 5: a new ElevenLabs key doesn't change Jarvis's voice, as long as the account has it."""
from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from jarvis.cancel import CancelToken
from jarvis.voice.elevenlabs import ServiceProblem
from jarvis.voice.service import VoiceService

IN_THE_ACCOUNT = [
    {"voice_id": "grace", "name": "Grace", "labels": {"gender": "female", "accent": "british"}},
    {"voice_id": "arthur", "name": "Arthur", "labels": {"gender": "male", "accent": "british", "description": "calm"}},
    {"voice_id": "frank", "name": "Frank", "labels": {"gender": "male", "accent": "american"}},
]


@pytest.mark.parametrize("before, gone, expected", [
    ("grace", (), "grace"),              # The owner's choice, though another one would suit Jarvis better
    ("grace", ("grace",), "arthur"),     # It is in the list, but doesn't speak any more
    ("of-the-old-account", (), "arthur"),
    ("", (), "arthur"),                  # Nothing was chosen
])
def test_a_new_key_keeps_the_voice(before: str, gone: tuple[str, ...], expected: str) -> None:
    saved: dict[str, Any] = {}

    def say(voice_id: str, *rest: Any) -> Iterator[np.ndarray]:
        if voice_id in gone:
            raise ServiceProblem("voice_gone", use="speak")
        yield np.zeros(8, np.int16)

    settings = SimpleNamespace(languages="both", voice_model="m", voice_service="auto", voice_id=before, voice_name="Before")
    service = VoiceService(SimpleNamespace(voice_url="http://127.0.0.1:1"), settings, save=saved.update, emit=lambda event: None, on_change=lambda: None)
    service._asker = SimpleNamespace(link=SimpleNamespace(voices=lambda token: IN_THE_ACCOUNT), say=say)
    voice, sound = service.pick(CancelToken())
    assert voice.id == expected and sound.size == 8
    assert saved == {"voice_id": expected, "voice_name": expected.capitalize()} and service.voice == voice
