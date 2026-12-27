"""Speaking: one thread gets the sound of the sentences, another one plays it.

The sound comes from ElevenLabs as long as that works, and otherwise from Piper, the built-in voice.
"""

from __future__ import annotations

import contextlib
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import islice
from typing import TYPE_CHECKING

import numpy as np

from jarvis import log
from jarvis.cancel import Cancelled, CancelToken
from jarvis.events import Changes
from jarvis.voice.devices import SPOKEN_RATE, DeviceProblem
from jarvis.voice.elevenlabs import ServiceProblem
from jarvis.voice.level import SILENCE, LevelMeter, Sound, Tones
from jarvis.voice.text import in_english, pieces

if TYPE_CHECKING:
    from jarvis.voice.devices import Loudspeaker
    from jarvis.voice.models import Models
    from jarvis.voice.service import VoiceService

MOST_AHEAD = 2
# pieces() can only estimate how many sounds a text has. The memory depends on the real number.
FAR_TOO_MANY_SOUNDS = 400
PAUSE_SECONDS = 0.15
# One level is worked out for each block, and hush() can come in between two.
BLOCK = SPOKEN_RATE * 80 // 1000
# How often to look whether the voice has been loaded.
LOOK_AGAIN_SECONDS = 0.2
# If a sentence stops for longer than this in all, ElevenLabs is too slow to speak.
MOST_WAITING = 1.0

CHIME_TONES = (660, 990)
CHIME_SECONDS = 0.07
FADE_SECONDS = 0.012
CHIME_LOUDNESS = 0.2


@dataclass(eq=False)
class _Sentence:
    """Its sound may still be arriving while the beginning is being played.

    english: what the built-in voice says of it. It speaks no other language, so that can be nothing.
    sound: what hasn't been played yet.
    is_begun: somebody is getting its sound, or has got it.
    is_broken: the rest won't come, and the built-in voice says all of it once more.
    patience: how many seconds the player still waits for more sound. None: as long as it takes.
    """

    text: str
    english: str = ""
    sound: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int16))
    is_begun: bool = False
    is_complete: bool = False
    is_broken: bool = False
    patience: float | None = field(default_factory=lambda: MOST_WAITING)


class Speaker:
    """Reads sentences aloud in the order in which they come. Owns the threads `synth` and `player`.

    A sentence that hush() has taken away is in none of the places below any more, so nobody plays it.
    """

    def __init__(
        self,
        loudspeaker: Loudspeaker,
        models: Models,
        voice_speaker: int,
        on_change: Callable[[bool], None],
        on_level: Callable[[Sound], None],
        service: VoiceService | None = None,
    ) -> None:
        self.on = True
        self.current = ""
        self.on_trouble: Callable[[str], None] = lambda text: None
        self.on_left_out: Callable[[], None] = lambda: None
        self._loudspeaker = loudspeaker
        self._models = models
        self._voice_speaker = voice_speaker
        self._service = service
        self._meter = LevelMeter(on_level)
        self._tones = Tones(SPOKEN_RATE, has_noise=False)
        # What has been written, with the time at which it is heard
        self._sounds: deque[tuple[float, Sound]] = deque()
        self._speaking: Changes[bool] = Changes(on_change, known=False)
        self._changed = threading.Condition()
        self._waiting: deque[_Sentence] = deque()
        self._playing: _Sentence | None = None
        # Of the reply that is being said: what ElevenLabs has got last, and whether the built-in voice has taken over.
        self._previous = ""
        self._stays_built_in = False
        self._request: CancelToken | None = None
        self._wants_chime = False
        self._will_speak_soon = False
        self._is_paused = False
        self._is_stopping = False
        self._had_trouble = False
        self.threads = tuple(
            threading.Thread(target=work, name=name, daemon=True)
            for name, work in (("synth", self._get_sounds), ("player", self._play_all))
        )

    @property
    def speaking(self) -> bool:
        return bool(self._waiting) or self._playing is not None

    @property
    def can_be_heard(self) -> bool:
        """A voice is ready, so that a sentence needn't wait until one has been loaded."""
        return self._models.voice is not None or self._service_can_speak()

    @property
    def will_be_heard(self) -> bool:
        """What is said now reaches the owner, as far as anybody knows."""
        return self.on and not self._has_no_voice() and not self._had_trouble

    def start(self) -> None:
        for thread in self.threads:
            thread.start()

    def say(self, text: str, english: str | None = None) -> None:
        """english is what the built-in voice says instead, because it speaks no other language. "" means nothing."""
        if not self.on or self._has_no_voice():
            return
        with self._changed:
            if not self.on:
                return
            if not self.speaking:
                self._end_reply()
            if self._speaks_with_service():
                sentences = _for_service(text, english)
            else:
                sentences = _for_built_in(text if english is None else english)
            self._waiting.extend(sentences)
            self._changed.notify_all()
        if sentences:
            self._tell()
        else:
            self.on_left_out()

    def play(self, text: str, sound: np.ndarray) -> None:
        """Says something whose sound is there already, instead of what is being said now."""
        self.hush()
        with self._changed:
            if not self.on:
                return
            self.current = text
            self._waiting.append(_Sentence(text, sound=sound, is_begun=True, is_complete=True))
            self._changed.notify_all()
        self._tell()

    def pause(self, on: bool) -> None:
        with self._changed:
            self._is_paused = on
            self._changed.notify_all()

    def set_on(self, on: bool) -> None:
        self.on = on
        if not on:
            self.hush()

    def hush(self) -> None:
        with self._changed:
            self._waiting.clear()
            self._playing = None
            self._wants_chime = False
            self.current = ""
            self._end_reply()
            request, self._request = self._request, None
            self._changed.notify_all()
        if request:
            request.cancel()
        self._loudspeaker.abort()
        self._tell()

    def chime(self) -> None:
        with self._changed:
            self._wants_chime = self.on
            self._changed.notify_all()

    def get_ready(self) -> None:
        """There will soon be something to say, and then the loudspeaker is open already."""
        with self._changed:
            self._will_speak_soon = self.on
            self._changed.notify_all()

    def stop(self) -> None:
        with self._changed:
            self._is_stopping = True
            self._changed.notify_all()
        self.hush()

    def _end_reply(self) -> None:
        self._previous, self._stays_built_in = "", False

    def _tell(self) -> None:
        self._speaking.update(lambda: self.speaking)

    def _service_can_speak(self) -> bool:
        return self._service is not None and self._service.can_speak

    def _has_no_built_in(self) -> bool:
        """It couldn't be loaded, so there is no use in waiting for it."""
        return self._models.voice is None and ("voice" in self._models.failed or not self._models.loading)

    def _has_no_voice(self) -> bool:
        return self._has_no_built_in() and not self._service_can_speak()

    # The thread `synth`

    def _get_sounds(self) -> None:
        while not self._is_stopping:
            sentence = self._next_without_sound()
            if sentence is None:
                continue
            if self._speaks_with_service():
                self._ask_service(sentence)
            elif self._models.voice:
                self._use_built_in(sentence)
            elif self._has_no_built_in():
                self._drop_what_has_no_sound()
            else:
                time.sleep(LOOK_AGAIN_SECONDS)

    def _next_without_sound(self) -> _Sentence | None:
        """Waits for a moment if there is none."""
        with self._changed:
            ahead = islice(self._waiting, MOST_AHEAD)
            found = next((sentence for sentence in ahead if not sentence.is_begun), None)
            if not found and not self._is_stopping:
                self._changed.wait(LOOK_AGAIN_SECONDS)
            return found

    def _speaks_with_service(self) -> bool:
        """The voice changes only once in a reply, unless there is no other one to go on with."""
        return (not self._stays_built_in or self._has_no_built_in()) and self._service_can_speak()

    def _begin(self, sentence: _Sentence) -> bool:
        """Before the sound of a sentence is made. False: it has been taken away meanwhile."""
        sentence.is_begun = sentence in self._waiting
        return sentence.is_begun

    def _ask_service(self, sentence: _Sentence) -> None:
        with self._changed:
            if not self._begin(sentence):
                return
            previous, self._previous = self._previous, sentence.text
            token = self._request = CancelToken()
        try:
            for sound in self._service.speak(sentence.text, previous, token):
                self._add(sentence, sound)
        except Cancelled:
            pass
        except ServiceProblem:
            self._fall_back(sentence)
        except Exception:
            log.error("synth")
            self._fall_back(sentence)
        else:
            self._add(sentence, is_all=True)

    def _add(self, sentence: _Sentence, sound: np.ndarray | None = None, is_all: bool = False) -> None:
        with self._changed:
            if sound is not None:
                sentence.sound = np.concatenate([sentence.sound, sound])
            sentence.is_complete = is_all
            self._changed.notify_all()

    def _fall_back(self, sentence: _Sentence) -> None:
        """The rest of its sound won't come. The built-in voice says all of it, and what follows in this reply."""
        with self._changed:
            is_playing = self._playing is sentence
            if self._has_no_built_in():
                # Half a sentence is better than none.
                sentence.is_complete = True
            elif is_playing:
                sentence.is_broken = True
                self._waiting.appendleft(_Sentence(sentence.text, sentence.english))
            else:
                sentence.sound = sentence.sound[:0]
                sentence.is_begun = False
            if is_playing or sentence in self._waiting:
                self._stays_built_in = True
            self._changed.notify_all()

    def _use_built_in(self, sentence: _Sentence) -> None:
        if sentence.text != sentence.english:
            self._put_into_english(sentence)
            return
        with self._changed:
            if not self._begin(sentence):
                return
            self._stays_built_in = True
        self._add(sentence, self._synthesize(sentence.text), is_all=True)

    def _put_into_english(self, sentence: _Sentence) -> None:
        """It was meant for ElevenLabs. What the built-in voice says takes its place, or nothing does."""
        english = _for_built_in(sentence.english)
        with self._changed:
            if sentence not in self._waiting:
                return
            waiting = list(self._waiting)
            at = waiting.index(sentence)
            waiting[at : at + 1] = english
            self._waiting = deque(waiting)
            self._stays_built_in = True
            self._changed.notify_all()
        if not english:
            self._tell()
            self.on_left_out()

    def _drop_what_has_no_sound(self) -> None:
        """Nobody can say it. What has its sound already is still played."""
        with self._changed:
            self._waiting = deque(sentence for sentence in self._waiting if sentence.is_begun)
        self._tell()

    def _synthesize(self, text: str) -> np.ndarray:
        from piper_tts import SynthesisConfig

        voice = self._models.voice
        try:
            if all(len(sounds) <= FAR_TOO_MANY_SOUNDS for sounds in voice.phonemize(text)):
                chunks = voice.synthesize(text, syn_config=SynthesisConfig(speaker_id=self._voice_speaker))
                return np.frombuffer(b"".join(chunk.audio_int16_bytes for chunk in chunks), np.int16)
            log.event("problem", where="long-sentence")
        except Exception:
            log.error("synth")
        return np.zeros(0, np.int16)

    # The thread `player`

    def _play_all(self) -> None:
        while not self._is_stopping:
            try:
                self._play_next()
            except DeviceProblem as problem:
                self._end_sentence()
                if not self._had_trouble:
                    self.on_trouble(str(problem))
                self._had_trouble = True
            except Exception:
                log.error("player")
                self._end_sentence()
        self._loudspeaker.close()

    def _play_next(self) -> None:
        with self._changed:
            self._changed.wait_for(self._has_something_to_do, 1.0)
            if self._is_stopping:
                return
            soon, self._will_speak_soon = self._will_speak_soon, False
            chime, self._wants_chime = self._wants_chime, False
            sentence = None if chime else self._take_next()
        if chime:
            self._loudspeaker.write(CHIME)
            self._loudspeaker.finish()
        elif sentence:
            self._play(sentence)
        elif soon:
            # If it can't be opened, the first sentence will find that out and say so.
            with contextlib.suppress(DeviceProblem):
                self._loudspeaker.prepare()

    def _has_something_to_do(self) -> bool:
        return self._is_stopping or self._wants_chime or self._will_speak_soon or self._can_play_next()

    def _take_next(self) -> _Sentence | None:
        if not self._can_play_next():
            return None
        self._playing = self._waiting.popleft()
        self.current = self._playing.text
        self._changed.notify_all()
        return self._playing

    def _can_play_next(self) -> bool:
        if self._is_paused or not self._waiting:
            return False
        return self._waiting[0].is_complete or len(self._waiting[0].sound) > 0

    def _play(self, sentence: _Sentence) -> None:
        while (block := self._next_block(sentence)) is not None:
            self._write(block, self._tones.hear(block), sentence)
        if self._playing is sentence:
            if self._waiting:
                self._write(PAUSE, SILENCE, sentence)
            else:
                self._show_the_rest(sentence)
                self._loudspeaker.finish()
        if self._playing is sentence:
            if self._had_trouble:
                self._had_trouble = False
                self.on_trouble("")
            self._end_sentence()
        else:
            self._sounds.clear()
            self._meter.rest()

    def _write(self, block: np.ndarray, sound: Sound, sentence: _Sentence) -> None:
        self._sounds.append((time.monotonic() + self._loudspeaker.delay, sound))
        self._loudspeaker.write(block)
        while self._sounds and self._sounds[0][0] <= time.monotonic() and self._playing is sentence:
            self._meter.show(self._sounds.popleft()[1])

    def _show_the_rest(self, sentence: _Sentence) -> None:
        """The last words are still to be heard when all of them have been written."""
        while self._sounds:
            when, sound = self._sounds.popleft()
            with self._changed:
                self._changed.wait_for(lambda: self._playing is not sentence, max(0.0, when - time.monotonic()))
            if self._playing is not sentence:
                return
            self._meter.show(sound)

    def _next_block(self, sentence: _Sentence) -> np.ndarray | None:
        """The next piece of its sound, as soon as it has arrived. None: there is nothing more to play of it."""
        with self._changed:
            began = time.monotonic()
            is_there = self._changed.wait_for(lambda: self._needs_no_waiting(sentence), sentence.patience)
            if is_there:
                if self._playing is not sentence or sentence.is_broken:
                    return None
                if sentence.patience is not None:
                    sentence.patience -= time.monotonic() - began
                block, sentence.sound = sentence.sound[:BLOCK], sentence.sound[BLOCK:]
                return block if len(block) else None
            sentence.patience = None
            self._stays_built_in = True
        self._meter.rest()
        self._service.too_slow()
        return self._next_block(sentence)

    def _needs_no_waiting(self, sentence: _Sentence) -> bool:
        is_over = self._playing is not sentence or sentence.is_broken or sentence.is_complete
        return is_over or len(sentence.sound) >= BLOCK

    def _end_sentence(self) -> None:
        """This sentence is over, whether it has been heard or not."""
        with self._changed:
            self._playing = None
            self.current = ""
        self._tell()
        if not self.speaking:
            self._sounds.clear()
            self._meter.rest()


def _for_service(text: str, english: str | None) -> list[_Sentence]:
    """english: as in Speaker.say(). The first piece brings all of it along."""
    if english is None:
        return [_Sentence(piece, in_english(piece)) for piece in pieces(text)]
    sentences = [_Sentence(piece) for piece in pieces(text)]
    for sentence in sentences[:1]:
        sentence.english = in_english(english)
    return sentences


def _for_built_in(text: str) -> list[_Sentence]:
    return [_Sentence(piece, piece) for piece in pieces(in_english(text))]


def _tone(hertz: int) -> np.ndarray:
    count = round(CHIME_SECONDS * SPOKEN_RATE)
    fade = np.linspace(0, 1, round(FADE_SECONDS * SPOKEN_RATE))
    shape = np.ones(count)
    shape[: len(fade)], shape[-len(fade) :] = fade, fade[::-1]
    wave = np.sin(2 * np.pi * hertz * np.arange(count) / SPOKEN_RATE)
    return (wave * shape * CHIME_LOUDNESS * 32767).astype(np.int16)


CHIME = np.concatenate([_tone(hertz) for hertz in CHIME_TONES])
PAUSE = np.zeros(round(PAUSE_SECONDS * SPOKEN_RATE), np.int16)
