"""Asks ElevenLabs for sound and words, and asks again where that can help."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

from jarvis.cancel import Cancelled
from jarvis.language import language_to_say
from jarvis.tongues import ALL_VOICES_MODEL, FAST_VOICE
from jarvis.voice.elevenlabs import ServiceProblem, hearing_limit, speaking_limit

if TYPE_CHECKING:
    import numpy as np

    from jarvis.cancel import CancelToken
    from jarvis.voice.elevenlabs import ElevenLabs, Recording, Transcript

PAUSE_BEFORE_REPEAT = 0.3
# These may be over in a moment. After the others, only another request can help.
MAY_BE_OVER = {"offline", "busy", "server"}


@dataclass(frozen=True)
class _Way:
    """How to ask. It gets simpler when ElevenLabs turns a request down or sends something that is no use."""

    speaking: Literal["full", "modest", "text"] = "full"
    speaks_whole: bool = False
    hears_modest: bool = False


class Asker:
    """Remembers which way of asking has worked, so that only one sentence has to find out."""

    def __init__(self, link: ElevenLabs, model: str, on_lost_model: Callable[[str], None]) -> None:
        self.link = link
        self._model = model
        self._on_lost_model = on_lost_model
        self._way = _Way()
        # For the languages that the model above doesn't speak, there is a model with ways of its own.
        self._other_way = _Way()

    def say(self, voice_id: str, text: str, previous: str, token: CancelToken, now: str = "") -> Iterator[np.ndarray]:
        """Passes on the sound of a text as it arrives. previous: the sentence before it. now: the language of the talk."""
        language = language_to_say(text, now) or "en"
        is_other = language not in FAST_VOICE and self._model != ALL_VOICES_MODEL
        model = ALL_VOICES_MODEL if is_other else self._model
        # The first request may have to load a library. That isn't part of the time a sentence has.
        self.link.prepare()
        tries = _Tries(token)
        way = first = self._other_way if is_other else self._way
        while True:
            is_heard = False
            left = tries.time_left(speaking_limit(way.speaks_whole, model))
            try:
                body = _body(way, model, language, text, previous)
                for sound in self.link.speak(voice_id, body, way.speaks_whole, token, left):
                    is_heard = True
                    yield sound
                break
            except ServiceProblem as problem:
                if is_heard:
                    raise
                way = tries.next_way(problem, _simpler_speaking(way, problem))
        if way != first:
            changed = {"speaking": way.speaking, "speaks_whole": way.speaks_whole}
            if is_other:
                self._other_way = replace(self._other_way, **changed)
            else:
                self._way = replace(self._way, **changed)
            if way.speaking == "text" and first.speaking != "text":
                self._on_lost_model(model)

    def record(self, token: CancelToken, languages: dict[str, str] | None = None) -> Recording | None:
        """For a recording that is still being made. None: the form that works now needs all of it first."""
        return None if self._way.hears_modest else self.link.record(token, languages)

    def understand(
        self,
        samples: np.ndarray,
        token: CancelToken,
        ahead: Recording | None = None,
        languages: dict[str, str] | None = None,
    ) -> Transcript:
        """ahead: what record() has got of the same recording. Its answer comes sooner, and counts as the first try."""
        self.link.prepare()
        tries = _Tries(token)
        way = self._way
        while True:
            left = tries.time_left(hearing_limit(samples))
            try:
                if ahead:
                    recording, ahead = ahead, None
                    transcript = recording.transcript(left)
                else:
                    transcript = self.link.hear(samples, way.hears_modest, token, left, languages)
                break
            except ServiceProblem as problem:
                way = tries.next_way(problem, _simpler_hearing(way, problem))
        if way.hears_modest:
            self._way = replace(self._way, hears_modest=True)
        return transcript

    def listen_modestly(self) -> bool:
        """Leaves everything out of the form that could be wrong. False: that has been done already."""
        was_modest = self._way.hears_modest
        self._way = replace(self._way, hears_modest=True)
        return not was_modest

    def may_hear(self, silence: np.ndarray, token: CancelToken) -> None:
        """Raises the problem if ElevenLabs doesn't want to listen. What it makes of silence doesn't matter."""
        self.link.hear(silence, self._way.hears_modest, token)


def _body(way: _Way, model: str, language: str, text: str, previous: str) -> dict[str, str]:
    body = {"text": text}
    if way.speaking != "text":
        body["model_id"] = model
    if way.speaking == "full":
        # Without it, prices and dates are said to come out wrong.
        body["apply_text_normalization"] = "on"
        if language != "en":
            body["language_code"] = language
        # The model for all languages turns a request with it down.
        if previous and model != ALL_VOICES_MODEL:
            body["previous_text"] = previous
    return body


class _Tries:
    """The requests for one sentence or one recording. Together they have no more time than one."""

    def __init__(self, token: CancelToken) -> None:
        self._token = token
        self._started = time.monotonic()
        self._seen: set[str] = set()
        self._last: ServiceProblem | None = None

    def time_left(self, limit: float) -> float:
        left = self._started + limit - time.monotonic()
        if left <= 0 and self._last:
            raise self._out_of_time(ServiceProblem("timeout", use=self._last.use))
        return left

    def next_way(self, problem: ServiceProblem, simpler: _Way | None) -> _Way:
        """Comes back when it is time for another request, and raises the problem if there shouldn't be one."""
        if problem.reason == "timeout" and self._last:
            raise self._out_of_time(problem)
        if simpler is None or problem.reason in self._seen:
            raise problem
        self._seen.add(problem.reason)
        self._last = problem
        if problem.reason in MAY_BE_OVER and self._token.wait(PAUSE_BEFORE_REPEAT):
            raise Cancelled
        return simpler

    def _out_of_time(self, timeout: ServiceProblem) -> ServiceProblem:
        """What was wrong before counts. But as long as the simpler request has no answer, nothing has been refused."""
        return timeout if self._last.reason in ("refused", "no_model") else self._last


def _simpler_speaking(way: _Way, problem: ServiceProblem) -> _Way | None:
    """How to ask after this problem, or None if no other request can help."""
    if problem.reason in MAY_BE_OVER:
        return way
    if problem.reason == "refused" and way.speaking == "full":
        return replace(way, speaking="modest")
    if problem.reason == "no_model" and way.speaking != "text":
        return replace(way, speaking="text")
    if problem.reason == "bad_answer" and not way.speaks_whole:
        return replace(way, speaks_whole=True)
    return None


def _simpler_hearing(way: _Way, problem: ServiceProblem) -> _Way | None:
    if problem.reason in MAY_BE_OVER:
        return way
    if problem.reason in ("bad_answer", "refused", "no_model") and not way.hears_modest:
        return replace(way, hears_modest=True)
    return None
