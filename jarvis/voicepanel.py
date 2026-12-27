"""The panel on which the owner gives Jarvis an ElevenLabs key and chooses the voice."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from jarvis.brain.problems import TEXTS
from jarvis.cancel import Cancelled, CancelToken
from jarvis.jobs import Job
from jarvis.key import ELEVENLABS, KeyProblem, clean_voice_key, read_env, restore_env, save_key
from jarvis.store import SaveError
from jarvis.tongues import TONGUES
from jarvis.voice.elevenlabs import ElevenLabs, ServiceProblem
from jarvis.voice.problems import about_sample

if TYPE_CHECKING:
    import numpy as np

    from jarvis.events import Event
    from jarvis.language import LastLanguage
    from jarvis.paths import Environment
    from jarvis.voice.choice import Candidate
    from jarvis.voice.service import VoiceService
    from jarvis.voice.speech import Speaker

MOST_ROWS = 8

LISTENS_FOR = {
    "auto": "Talk in any language. Jarvis answers in the one you use.",
    "both": "Jarvis now listens for Hindi and English.",
    "en": "Jarvis now listens for English only.",
}
LISTENS_FOR_ONE = "Jarvis now listens for {name}, and for English."
NEXT_TO = " ElevenLabs has no voice for {name} itself, so it uses the one for {base}."

GETTING_VOICES = "Getting your voices..."
ONE_MOMENT = "One moment..."
CHECKING = "Checking the key..."
WORKS = "The key works. Jarvis now speaks as {name}."
LISTENS_HERE = " Listening stays on this PC, because ElevenLabs doesn't allow it with this key."
SPEAKS_AS = "Jarvis now speaks as {name}."
BUILT_IN = (
    "Jarvis now speaks with its built-in voice and listens on this PC. Nothing goes to ElevenLabs."
)
BOTH_IN_ENGLISH = " Both work in English only."
VOICE_IS_OFF = "The voice is switched off. Close this panel and press the Voice button first."
NOT_CHECKED = "The key is saved, but Jarvis couldn't check it. {problem}"
NO_VOICE = (
    "The key works, but your account has no voice that Jarvis can use. Add one from the voice library, then open this "
    "panel again."
)
CANT_SPEAK = "The key works, but Jarvis can't speak with it. {problem}"
# With these the new key is no use, and the one before stays.
KEY_REFUSED = {
    "bad_key": (
        "ElevenLabs didn't accept that key. Copy the whole key and try again, or create a new one."
    ),
    "no_permission": (
        "That key isn't allowed to read your voices. On the key page, allow text to speech, speech to text and "
        "reading voices, then paste the key here again."
    ),
}


class VoicePanel:
    """The page shows what the last event says, and gives the owner's clicks to the methods below."""

    def __init__(
        self,
        env: Environment,
        service: VoiceService,
        speaker: Speaker,
        emit: Callable[[Event], None],
        language: LastLanguage,
        save_values: Callable[[dict[str, Any]], None],
    ) -> None:
        self._language = language
        self._save_values = save_values
        self._url = env.voice_url
        self._paths = env.paths
        self._service = service
        self._speaker = speaker
        self._emit = emit
        self._lock = threading.Lock()
        self._job: Job | None = None
        self._is_open = False
        self._is_saving = False
        self._message, self._kind = "", "info"
        self._rows: list[Candidate] = []
        # Hearing a voice a second time costs nothing.
        self._samples: dict[str, np.ndarray] = {}

    def open(self) -> None:
        if not self._url:
            return
        was_open, self._is_open = self._is_open, True
        if was_open or not (self._service.has_key or self._is_saving):
            self._show(self._message, self._kind)
            return
        # A key that is still being saved from before is in use by the time this job begins.
        self._show(GETTING_VOICES, "busy")
        self._start(self._get_voices)

    def close(self) -> None:
        if not self._is_open:
            return
        if self._job:
            self._job.token.cancel()
        with self._lock:
            # Something else that is being said isn't the panel's to end.
            if self._speaker.current == self._service.sample_text:
                self._speaker.hush()
            self._is_open = False
            self._message, self._kind = "", "info"
            self._rows, self._samples = [], {}
            self._emit(self._event())

    def stop(self) -> None:
        if self._job:
            self._job.token.cancel()

    def save(self, text: str) -> None:
        with self._lock:
            if self._is_saving:
                return
            self._is_saving = True
        try:
            key = clean_voice_key(text)
        except KeyProblem as problem:
            self._is_saving = False
            self._show(str(problem), "error")
            return
        self._show(CHECKING, "busy")
        self._start(lambda token: self._save(key, token))

    def choose(self, voice_id: str) -> None:
        voice = self._find(voice_id)
        if voice:
            self._start(lambda token: self._use(voice, SPEAKS_AS.format(name=voice.name), "ok", token))

    def choose_language(self, choice: str) -> None:
        """Counts at once, also for what is being said at this moment."""
        self._language.choose(choice)
        self._save_values({"language": choice})
        self._samples = {}
        self._show(_about_language(choice), "ok")

    def use_built_in(self) -> None:
        message = BUILT_IN + (BOTH_IN_ENGLISH if self._service.knows_hindi else "")
        self._start(lambda token: self._use(None, message, "info", token))

    def listen(self, voice_id: str) -> None:
        if self._is_saving or not self._find(voice_id):
            return
        if not self._speaker.on:
            self._show(VOICE_IS_OFF, "info")
            return
        self._show(ONE_MOMENT, "busy")
        self._start(lambda token: self._let_hear(voice_id, token))

    def _find(self, voice_id: str) -> Candidate | None:
        """Only what the owner sees can be chosen."""
        return next((voice for voice in self._rows if voice.id == voice_id), None)

    def _start(self, work: Callable[[CancelToken], None]) -> None:
        with self._lock:
            self._job = Job(
                "voice-panel", work, self._job, lambda token: self._show(TEXTS["internal"], "error", token)
            )
            self._job.start()

    # The jobs

    def _get_voices(self, token: CancelToken) -> None:
        message, kind = "", "info"
        try:
            if self._service.has_key:
                self._rows = self._best(self._service.voices(token))
                if not self._rows:
                    raise ServiceProblem("no_voice", use="voices")
        except ServiceProblem as problem:
            message, kind = self._service.advice_for(problem).text, "error"
        self._show(message, kind, token)

    def _use(self, voice: Candidate | None, message: str, kind: str, token: CancelToken) -> None:
        self._service.use(voice)
        self._show(message, kind, token)

    def _let_hear(self, voice_id: str, token: CancelToken) -> None:
        try:
            if voice_id not in self._samples:
                self._samples[voice_id] = self._service.sample(voice_id, token)
        except ServiceProblem as problem:
            self._show(about_sample(problem, self._service.knows_hindi), "error", token)
            return
        self._play(self._samples[voice_id], token)
        self._show("", "info", token)

    def _save(self, key: str, token: CancelToken) -> None:
        try:
            before = read_env(self._paths)
            save_key(self._paths, key, ELEVENLABS)
            self._show(*self._try(key, before, token), token)
        except SaveError as problem:
            self._show(str(problem), "error", token)
        finally:
            self._is_saving = False

    def _try(self, key: str, before: bytes | None, token: CancelToken) -> tuple[str, str]:
        """Returns what the panel says about the new key, which is already saved."""
        link = ElevenLabs(key, self._url)
        voices: list[Candidate] = []
        problem = None
        try:
            voices = self._service.best_of(link.voices(token))
        except ServiceProblem as found:
            if found.reason in KEY_REFUSED:
                restore_env(self._paths, before)
                return KEY_REFUSED[found.reason], "error"
            problem = found
        except Cancelled:
            # The panel has been closed. The next request will show what this key is worth.
            self._service.set_key(key)
            raise
        finally:
            link.close()
        self._service.set_key(key)
        self._samples = {}
        self._rows = self._best(voices)
        if problem:
            return NOT_CHECKED.format(problem=self._service.advice_for(problem).text), "error"
        if not voices:
            return NO_VOICE, "error"
        return self._pick(voices, token)

    def _pick(self, voices: list[Candidate], token: CancelToken) -> tuple[str, str]:
        try:
            voice, sound = self._service.pick(token)
        except ServiceProblem as problem:
            return CANT_SPEAK.format(problem=self._service.advice_for(problem).text), "error"
        self._samples[voice.id] = sound
        self._rows = self._best(voices)
        listens = self._service.may_hear(token)
        self._play(sound, token)
        return WORKS.format(name=voice.name) + ("" if listens else LISTENS_HERE), "ok"

    def _play(self, sound: np.ndarray, token: CancelToken) -> None:
        with self._lock:
            token.check()
            self._speaker.play(self._service.sample_text, sound)

    def _best(self, voices: list[Candidate]) -> list[Candidate]:
        """The rows of the panel. The voice in use is always among them."""
        in_use = self._service.voice
        rows = voices[:MOST_ROWS]
        if in_use and all(voice.id != in_use.id for voice in rows):
            known = next((voice for voice in voices if voice.id == in_use.id), in_use)
            rows = [*rows[: MOST_ROWS - 1], known]
        return rows

    # What the page shows

    def _show(self, message: str, kind: str, token: CancelToken | None = None) -> None:
        """token: of the job that wants to show this. After its end it has nothing to say any more."""
        with self._lock:
            if token and token.is_set or not self._is_open:
                return
            self._message, self._kind = message, kind
            self._emit(self._event())

    def _event(self) -> Event:
        in_use = self._service.voice
        return {
            "type": "voice_panel",
            "open": self._is_open,
            "has_key": self._service.has_key,
            "hindi": self._service.knows_hindi,
            "message": self._message,
            "kind": self._kind,
            "voices": [{"id": voice.id, "name": voice.name, "about": voice.about} for voice in self._rows],
            "chosen": in_use.id if in_use else "",
            "language": "both" if self._language.choice == "hi" else self._language.choice,  # that row stands for both
            "languages": LANGUAGE_ROWS,
        }


def _about_language(choice: str) -> str:
    if choice in LISTENS_FOR:
        return LISTENS_FOR[choice]
    tongue = TONGUES[choice]
    about = LISTENS_FOR_ONE.format(name=tongue.name)
    return about + NEXT_TO.format(name=tongue.name, base=TONGUES[tongue.base].name) if tongue.base else about


# What the page offers, below a heading for each group. "hi" alone would leave English out, so it isn't offered.
LANGUAGE_ROWS = [
    {"group": "", "id": "auto", "name": "Any language (Jarvis finds out)"},
    *(
        {"group": tongue.group, "id": "both", "name": "Hindi and English"}
        if code == "hi"
        else {"group": tongue.group, "id": code, "name": f"{tongue.name} – {tongue.own}" if code != "en" else "English only"}
        for code, tongue in sorted(TONGUES.items(), key=lambda entry: entry[1].group)
    ),
]
