"""FEATURE-1 4: a noise in a window that opens by itself is nothing that ElevenLabs has missed."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from helpers import wait_until
from jarvis.voice.elevenlabs import Transcript
from jarvis.voice.engine import Voice
from jarvis.voice.service import VoiceService
from test_engine import HEY, Bench, Ear, Mouth, Parts, quiet, talk


class WithService(Bench):
    """The real engine and the real service. What ElevenLabs answers stands in `answers`, one for each request; after them, it hears no words."""

    def __init__(self, language: Any = None) -> None:
        self.ear, self.mouth = Ear(), Mouth()
        self.parts = Parts(self.ear)
        self.sent, self.answers, self.events, self.states, self.holds = [], [], [], [], []
        self.stops, self.busy, self.counting, self.requests = 0, False, False, 0
        self.hears: list[str] = []
        self.service = VoiceService(SimpleNamespace(voice_url="http://127.0.0.1:1"),
                                    SimpleNamespace(language="both", voice_model="m", voice_service="auto", voice_id="v", voice_name="n"),
                                    save=lambda values: None, emit=self.events.append, on_change=lambda: None)
        self.service._asker = SimpleNamespace(understand=self._understand, record=lambda *what: None, listen_modestly=lambda: False)
        options = {} if language is None else {"language": language}
        self.voice = Voice(microphone=self.ear, models=self.parts, speaker=self.mouth, wake_threshold=0.3,
                           send_text=lambda text, **facts: self.sent.append(text), answer_card=lambda number, choice: self.answers.append((number, choice)),
                           stop_everything=self._stop, busy=lambda: self.busy, emit=self.events.append,
                           on_state=lambda part, value: self.states.append((part, value)), service=self.service, **options)
        self.voice.start()
        self.voice.set_mic(True)
        wait_until(lambda: self.ear.waiting, 5, "the first read")

    def _understand(self, samples: Any, token: Any, *more: Any) -> Transcript:
        self.requests += 1
        text = self.hears.pop(0) if self.hears else ""
        return Transcript(text=text, mean=-0.1 if text else None, lowest=-0.1 if text else None, language="en")


def test_a_noise_after_an_answer_is_no_mistake_of_elevenlabs() -> None:
    """Somebody laughs, or a television murmurs. Whisper writes "Thank you." for that, ElevenLabs rightly nothing."""
    b = WithService()
    try:
        b.hears = ["Hey Jarvis, open the door."]
        b.hear(quiet(14), HEY, talk("open the door", 6), quiet(11))
        wait_until(lambda: b.sent == ["open the door."], 5, "the request")
        for n in range(1, 4):
            b.voice.request_finished(True)
            b.let_time_pass(lambda: b.listening == "follow_up")
            b.hear(quiet(4), talk("thank you", 6, logprob=-0.6), quiet(11))
            wait_until(lambda: b.requests == 1 + n and b.listening == "", 5, "the end of the window")
        assert b.service.can_hear, f"ElevenLabs isn't asked any more until the next start: {[e['text'] for e in b.events if e.get('type') == 'notice']}"
        assert b.sent == ["open the door."], "nobody has said that"
    finally:
        b.parts.gate.set()
        b.voice.stop()


def test_whoever_has_called_jarvis_did_say_something() -> None:
    """So there Whisper's words still count, and three misses in a row end the listening of ElevenLabs."""
    b = WithService()
    try:
        for n in range(1, 4):
            b.hear(quiet(14), HEY, talk("open the door", 6), quiet(11))
            wait_until(lambda: b.sent == ["open the door"] * n, 5, "Whisper's words")
        assert not b.service.can_hear
    finally:
        b.parts.gate.set()
        b.voice.stop()
