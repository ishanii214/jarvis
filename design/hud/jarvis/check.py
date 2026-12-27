"""python -m jarvis --check: tries everything Jarvis needs, one after the other, and prints a line about each.

It changes nothing, and never records or plays sound.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import numpy as np

from jarvis import log
from jarvis.brain.mind import CallFailed, connect
from jarvis.brain.problems import problem_from
from jarvis.cancel import CancelToken
from jarvis.hands.link import Helper
from jarvis.key import ELEVENLABS, find_key
from jarvis.pc.child import child_environment
from jarvis.pc.dry_run import DryRunPc
from jarvis.pc.windows import WindowsPc
from jarvis.settings import Settings, check_values
from jarvis.store import plain_reason
from jarvis.ui.window import webview2_version
from jarvis.voice.devices import FRAME, FRAME_SECONDS, HEARD_RATE, default_device
from jarvis.voice.elevenlabs import ElevenLabs, ServiceProblem
from jarvis.voice.models import Models
from jarvis.voice.problems import advice_for

if TYPE_CHECKING:
    from jarvis.paths import Environment

OK, PROBLEM, NOT_CHECKED = "OK", "PROBLEM", "NOT CHECKED"
STATUS_WIDTH, NAME_WIDTH = 13, 20

USES_FILE = "Using a file instead."
FILES_MISSING = (
    "Files in {folder} are missing or damaged. Run the Jarvis setup again, or copy the whole Jarvis folder again."
)


class _Problem(Exception):
    """Something Jarvis needs isn't right. The message says what."""


class _NotChecked(Exception):
    """There is nothing to check. The message says why."""


def run_check(env: Environment) -> int:
    """Returns the exit code: 0 when no line says PROBLEM."""
    return _Check(env).run()


class _Check:
    """Each method below run() is one line. It returns what it found, or raises one of the two above."""

    def __init__(self, env: Environment) -> None:
        self._env = env
        self._settings = Settings()
        self._models = Models(env.paths.models)

    def run(self) -> int:
        lines = {
            "Folder": self._folder,
            "Settings": self._settings_file,
            "Key": self._key,
            "ElevenLabs": self._elevenlabs,
            "Voice": self._voice,
            "Speech recognition": self._speech_recognition,
            "Wake word": self._wake_word,
            "Microphone": self._microphone,
            "Loudspeaker": self._loudspeaker,
            "Window": self._window,
            "Apps": self._apps,
            "Other apps": self._other_apps,
        }
        statuses = set()
        for name, look in lines.items():
            try:
                status, found = OK, look()
            except _Problem as problem:
                status, found = PROBLEM, str(problem)
            except _NotChecked as reason:
                status, found = NOT_CHECKED, str(reason)
            except Exception:
                log.error("check")
                status, found = PROBLEM, f"This couldn't be tried. The details are in {log.log_file(self._env.paths)}."
            statuses.add(status)
            print(f"{status:<{STATUS_WIDTH}}{name:<{NAME_WIDTH}}{found}", flush=True)
        return 1 if PROBLEM in statuses else 0

    def _folder(self) -> str:
        data = self._env.paths.data
        test_file = data / "check.tmp"
        try:
            test_file.write_bytes(b"Jarvis can write here.")
            test_file.unlink()
        except OSError as error:
            raise _Problem(f"Jarvis can't write to {data}: {plain_reason(error)}.") from error
        return f"Jarvis can write to {data}"

    def _settings_file(self) -> str:
        path = self._env.paths.settings_file
        try:
            values = json.loads(path.read_bytes().decode("utf-8-sig"))
            self._settings, notices = check_values(values)
        except FileNotFoundError:
            return "There is no file yet. Jarvis makes one when it starts."
        except OSError as error:
            raise _Problem(f"{path} can't be read: {plain_reason(error)}.") from error
        except (ValueError, AttributeError, RecursionError) as error:
            raise _Problem(f"{path} is damaged. At its next start, Jarvis sets it aside and makes a new one.") from error
        if notices:
            raise _Problem(" ".join(text for _, text in notices))
        return "All values can be used."

    def _key(self) -> str:
        key = find_key(self._env.paths, self._env.env_key)
        if not key:
            raise _Problem("No key yet. Start Jarvis and paste it into the window.")
        model = self._settings.model
        client = connect(key, self._env.base_url)
        try:
            client.check_model(model, CancelToken())
        except CallFailed as failed:
            raise _Problem(problem_from(failed, True, model).text) from failed
        finally:
            client.close()
        return f"Claude accepts it, and {model} can be used."

    def _elevenlabs(self) -> str:
        if not self._env.voice_url:
            raise _NotChecked("Switched off for this test run.")
        key = find_key(self._env.paths, None, ELEVENLABS)
        if not key:
            raise _NotChecked("No key, so Jarvis speaks and listens without it.")
        if self._settings.voice_service == "built-in":
            raise _NotChecked("The built-in voice is chosen.")
        link = ElevenLabs(key, self._env.voice_url)
        try:
            count = len(link.voices(CancelToken()))
        except ServiceProblem as problem:
            raise _Problem(advice_for(problem).text) from problem
        finally:
            link.close()
        return f"It accepts the key and offers {count} voices."

    def _voice(self) -> str:
        self._models.load(lambda: None)
        if not self._models.voice:
            raise self._files_missing()
        if not any(chunk.audio_int16_bytes for chunk in self._models.voice.synthesize("Hello.")):
            raise _Problem("It makes no sound.")
        return "It has made a sentence, without playing it."

    def _speech_recognition(self) -> str:
        if not self._models.whisper:
            raise self._files_missing()
        silence = np.zeros(HEARD_RATE, np.float32)
        # As in the engine: with other temperatures than 0, Whisper guesses at random until it has made words of nothing.
        found, _ = self._models.whisper.transcribe(
            silence,
            language="en",
            beam_size=1,
            temperature=0.0,
            without_timestamps=True,
            condition_on_previous_text=False,
        )
        if any(segment.text.strip() for segment in found):
            raise _Problem("It finds words in silence.")
        return "It has found no words in a second of silence."

    def _wake_word(self) -> str:
        if not self._models.wake or not self._models.vad:
            raise self._files_missing()
        silence = np.zeros(FRAME, np.int16)
        for _ in range(round(1 / FRAME_SECONDS)):
            self._models.wake.predict(silence)
            self._models.vad.predict(silence)
        return 'Jarvis can listen for "Hey Jarvis".'

    def _microphone(self) -> str:
        if self._env.audio_in:
            raise _NotChecked(USES_FILE)
        name = default_device("input")
        if not name:
            raise _Problem("Windows has none. Plug one in, or type to Jarvis.")
        return name

    def _loudspeaker(self) -> str:
        if self._env.audio_out:
            raise _NotChecked(USES_FILE)
        name = default_device("output")
        if not name:
            raise _Problem("Windows has none. Answers appear on screen only.")
        return name

    def _window(self) -> str:
        version = webview2_version()
        if not version:
            raise _Problem('Install "Microsoft Edge WebView2 Runtime" from Microsoft\'s website.')
        return f"WebView2 {version}"

    def _apps(self) -> str:
        pc = DryRunPc(self._env.paths) if self._env.dry_run else WindowsPc(self._env.paths)
        count = len(pc.installed_apps())
        if not count:
            raise _Problem("Windows lists none, so Jarvis can't open any.")
        return f"Windows lists {count}."

    def _other_apps(self) -> str:
        env = self._env
        hand = Helper(env.paths, child_environment(env.paths, env.dry_run), env.is_trial, lambda: False)
        try:
            count = len(hand.windows())
        finally:
            hand.end()
        return f"Jarvis can work in them. Windows open now: {count}."

    def _files_missing(self) -> _Problem:
        return _Problem(FILES_MISSING.format(folder=self._env.paths.models))
