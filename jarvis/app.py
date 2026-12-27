"""Builds every part of Jarvis, connects them, and starts and stops them.

The window, the console and the voice engine give their commands here. What happens goes out on the bus.
"""

from __future__ import annotations

import contextlib
import functools
import shutil
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

from jarvis import __version__, log
from jarvis.brain.client import ClaudeClient
from jarvis.brain.cost import Meter
from jarvis.brain.loop import Brain
from jarvis.brain.problems import problem
from jarvis.brain.prompts import system_prompt
from jarvis.cancel import CancelToken, run_blocking
from jarvis.errands import Errands
from jarvis.events import Bus, Changes
from jarvis.key import ELEVENLABS, find_key
from jarvis.keypanel import KeyPanel
from jarvis.language import LastLanguage, language_now, language_of
from jarvis.lines import LOOK_AND_CLICK, Line, reminder_line, say_line, spoken_reminder, when_due
from jarvis.memory import Memory
from jarvis.packkeeper import PackKeeper
from jarvis.pc.base import PcProblem
from jarvis.pc.child import child_environment
from jarvis.pc.dry_run import DryRunPc
from jarvis.pc.windows import WindowsPc
from jarvis.power import PowerCountdown
from jarvis.presence import Presence
from jarvis.reminders import Reminders
from jarvis.safety.approvals import Approvals
from jarvis.safety.levels import Level
from jarvis.safety.urls import judge_url
from jarvis.settings import damaged_notice, load_settings, locked_notice, save_switch, save_values
from jarvis.skills.agents import Agents
from jarvis.skills.builder import Builder
from jarvis.skills.library import Library
from jarvis.skills.runner import Runner
from jarvis.status import StatusLine
from jarvis.store import SaveError
from jarvis.tools.apps import AppList
from jarvis.tools.registry import Services, ToolBox
from jarvis.tools.writing import OwnFiles
from jarvis.voice.devices import make_loudspeaker, make_microphone
from jarvis.voice.echo import OwnVoice
from jarvis.voice.engine import Voice
from jarvis.voice.models import Models
from jarvis.voice.problems import OPEN_PANEL
from jarvis.voice.problems import PAGES as VOICE_PAGES
from jarvis.voice.service import VoiceService
from jarvis.voice.silent import Silent
from jarvis.voice.speech import Speaker
from jarvis.voice.text import SpeechFeed, is_stop, yes_or_no
from jarvis.voicepanel import VoicePanel

if TYPE_CHECKING:
    from jarvis.brain.problems import Problem
    from jarvis.events import Event
    from jarvis.packed import Pack
    from jarvis.paths import Environment
    from jarvis.reminders import Reminder
    from jarvis.safety.approvals import Answer, By, Card
    from jarvis.store import Loaded

LONGEST_TEXT = 20_000
CLOSING_SECONDS = 3.0
# A click that says "I have finished" often comes a little late.
LATE_CLICK = 2.0
KEY_PAGE = "https://platform.claude.com/keys/api-keys"

TOO_LONG = "That's too long to send in one go. Save it as a file and ask me to read it."
ANSWER_FIRST = "Answer the card first: type yes or no, or press Esc for no."
NO_ANSWER = "No answer, so nothing was done."
ONLY_ENGLISH = (
    "Without ElevenLabs, Jarvis can only talk in English: it understands spoken English, and reads only English aloud. "
    "Typing in Hindi or Hinglish works, and the answer is on the screen. To talk in Hindi, set up ElevenLabs."
)
# Unless ElevenLabs can do it
CANT_SPEAK = (
    r"Jarvis can't speak, because a file in the folder models\piper is missing or damaged. Answers appear on screen. "
    "Put the file back and start Jarvis again."
)
CANT_LISTEN = (
    "Jarvis can't listen, because a file in the folder models is missing or damaged. Typing works. Put the file back "
    "and start Jarvis again."
)


def _command(do: Callable[..., Any]) -> Callable[..., Any]:
    """A command never raises. Who gives it could do nothing about it."""

    @functools.wraps(do)
    def guarded(*args: Any, **named: Any) -> Any:
        try:
            return do(*args, **named)
        except Exception:
            log.error(do.__name__)
            return False

    return guarded


class App:
    def __init__(self, env: Environment, *, window: bool, pack: Pack | None = None) -> None:
        self.bus = Bus()
        self.on_loaded: Callable[[], None] = lambda: None
        self._env = env
        self._is_packed = pack is not None
        self._pack_keeper = PackKeeper(env, pack, window)
        self._paths = paths = env.paths
        self._window = window
        self._settings, self._setting_notices = load_settings(paths.settings_file)
        self._pc = DryRunPc(paths) if env.dry_run else WindowsPc(paths)
        self._memory = Memory(paths.memory_file)
        self._reminders = Reminders(paths.reminders_file, self._reminder_is_due, datetime.now)
        self._reminders.on_save_error = self._saving_failed
        self._power = PowerCountdown(self._pc, self.bus.emit)
        self._power.on_last_seconds = self._last_seconds_begin
        # What has been said about it
        self._power_line = ""
        self._approvals = Approvals(self.bus.emit, self._card_opened, self._card_closed)
        self._library = Library(paths.skills)
        self._meter = Meter()
        self._status = StatusLine(self.bus.emit, lambda: self._meter.total)
        self._errands = Errands()
        self._apps = AppList()

        self._presence = Presence(self.bus.emit)
        self._working: Changes[bool] = Changes(lambda now: self._presence.set(busy=now), known=False)
        self._can_stop: Changes[bool] = Changes(lambda now: self.bus.emit({"type": "can_stop", "on": now}), known=False)
        self._listening = ""
        self._heard_at = float("-inf")
        self._mic_on = self._settings.mic_on
        languages = self._settings.languages
        self._language = None if languages == "en" else LastLanguage(languages)
        self._has_met_hindi = False
        self._hindi_notice: Changes[str] = Changes(self._show_hindi_notice, known="")
        self._cant_speak: Changes[bool] = Changes(lambda now: self._show_lack("voice", CANT_SPEAK, now), known=False)
        self._cant_listen: Changes[bool] = Changes(lambda now: self._show_lack("listen", CANT_LISTEN, now), known=False)

        self._key: str | None = None
        self._key_panel = KeyPanel(env, self._settings.model, self.bus.emit, self._use_key, self._offer_voice)
        self._client: ClaudeClient | None = None
        self._connecting = threading.Lock()
        self._is_loaded = False
        # Between looking whether Jarvis is free and handing over a request, no other text may come in.
        self._deciding = threading.Lock()
        # What the owner has typed while a request is running. It becomes the next one.
        self._next = ""

        self._speaker: Speaker | Silent
        self._voice: Voice | Silent
        self._speech: SpeechFeed | Silent
        self._service: VoiceService | Silent
        self._voice_panel: VoicePanel | Silent
        self._knows_voice_key = threading.Event()
        self._make_voice()
        self._brain = Brain(
            settings=self._settings,
            make_system=lambda: system_prompt(paths, self._memory.facts(), self._library.all()),
            meter=self._meter,
            speech=self._speech,
            emit=self.bus.emit,
            now=lambda: datetime.now().astimezone(),
            on_finished=self._request_finished,
            on_problem=self._claude_failed,
            on_stopped=self._speaker.hush,
            language=self._language,
        )
        self.bus.subscribe(self._watch)

    def _make_voice(self) -> None:
        if not self._window:
            self._speaker = self._voice = self._speech = self._service = self._voice_panel = Silent()
            return
        self._models = Models(self._paths.models)
        own_voice = OwnVoice()
        self._service = VoiceService(
            self._env,
            self._settings,
            save=lambda values: self._save(lambda: save_values(self._paths.settings_file, values)),
            emit=self.bus.emit,
            on_change=self._voices_changed,
        )
        self._speaker = Speaker(
            make_loudspeaker(self._env, own_voice),
            self._models,
            self._settings.voice_speaker,
            on_change=lambda speaking: self._show_speaking(),
            on_level=lambda level: self.bus.emit({"type": "level", "value": level}),
            service=self._service,
        )
        self._speaker.on_trouble = self._show_trouble
        self._speaker.on_left_out = self._meets_hindi
        self._speech = SpeechFeed(self._speaker.say, self._language)
        self._voice = Voice(
            microphone=make_microphone(self._env, own_voice),
            models=self._models,
            speaker=self._speaker,
            wake_threshold=self._settings.wake_threshold,
            send_text=lambda text, english_only=False: self.send_text(text, True, english_only),
            answer_card=lambda card_id, choice: self.answer_card(card_id, choice, "voice"),
            stop_everything=self.stop_everything,
            busy=lambda: self.busy,
            emit=self.bus.emit,
            on_state=self._voice_changed,
            service=self._service,
            language=self._language,
        )
        self._voice_panel = VoicePanel(self._env, self._service, self._speaker, self.bus.emit)
        if not (self._env.audio_in or self._env.audio_out):
            self._voice.own_voice = own_voice
        if self._language:
            self._voice.on_only_english = self._meets_hindi
        self._voice.may_announce = lambda: not (self._brain.busy or self._key_panel.is_open)
        self._voice.still_holds = lambda text: text != self._power_line or self._power.running
        self._voice.counts_down = lambda: self._power.running
        self._voice.on_owner_speaks = self._power.owner_speaks
        self._power.was_called = lambda: self._voice.was_called

    # Starting and stopping

    def start(self, load: bool = True) -> None:
        log.event(
            "start",
            version=__version__,
            window=self._window,
            dry_run=self._env.dry_run,
            packed=self._is_packed,
        )
        self._empty_work_folder()
        self._key = find_key(self._paths, self._env.env_key)
        self._presence.set(has_key=bool(self._key), mic="loading" if self._window else "off")
        self._tell_about_files()
        self.bus.emit({"type": "voice", "on": self._settings.voice_on})
        self._speaker.set_on(self._settings.voice_on)
        self._listen_if_wanted()
        # Before the reminders start: while it is open, none of them is spoken.
        if not self._key:
            self._key_panel.open()
        for part in (self._errands, self._brain, self._reminders, self._status, self._speaker, self._voice):
            part.start()
        if load:
            self.load()

    def load(self) -> None:
        """Loads the brain and the voice, and then the list of apps. That takes seconds and keeps the whole PC busy."""
        threading.Thread(target=self._load, name="load", daemon=True).start()

    def begin_stop(self) -> None:
        self._pack_keeper.stop()
        self._key_panel.stop()
        self._voice_panel.stop()
        self._knows_voice_key.set()
        self._brain.stop()
        self._power.cancel()
        self._speaker.hush()
        for part in (self._voice, self._speaker, self._service, self._reminders, self._status, self._errands):
            part.stop()

    def finish_stop(self) -> None:
        """The threads close the microphone and the loudspeaker themselves, because they may be using them just now."""
        deadline = time.monotonic() + CLOSING_SECONDS
        for part in (self._brain, self._voice, self._speaker, self._reminders, self._status, self._errands):
            for thread in getattr(part, "threads", ()):
                if thread.is_alive():
                    thread.join(max(0.0, deadline - time.monotonic()))
        log.event("stop")

    def _empty_work_folder(self) -> None:
        for left in self._paths.work.iterdir():
            if left.is_dir() and not left.is_junction():
                shutil.rmtree(left, ignore_errors=True)
            else:
                with contextlib.suppress(OSError):
                    left.unlink()

    def _tell_about_files(self) -> None:
        for notice_id, text in self._setting_notices:
            self._notice(notice_id, text)
        files: tuple[tuple[str, str, Loaded[Any]], ...] = (
            ("file-memory", "remembered facts", self._memory.trouble),
            ("file-reminders", "reminders", self._reminders.trouble),
        )
        for notice_id, what, loaded in files:
            if loaded.trouble == "damaged":
                self._notice(notice_id, damaged_notice(what, loaded.set_aside, "none"))
            elif loaded.trouble == "locked":
                self._notice(notice_id, locked_notice(what))

    def _load(self) -> None:
        """Imports all large libraries on this one thread, because two that do so at once can break or block each other.

        Those of the voice come first. They are the smaller part, and then its models load beside the brain.
        """
        voice = threading.Thread(target=self._load_voice, name="load-voice", daemon=True)
        if self._window:
            self._models.import_libraries()
            voice.start()
        self._load_brain()
        if self._window:
            # The brain has brought in the library that this needs, too.
            self._service.start(find_key(self._paths, None, ELEVENLABS))
            self._knows_voice_key.set()
            self._voices_changed()
            voice.join()
        self._load_apps()
        self.on_loaded()

    def _load_brain(self) -> None:
        try:
            self._brain.set_tools(ToolBox(self._make_services()))
            self._is_loaded = True
            self._connect()
            self._presence.set(loaded=True)
        except Exception:
            log.error("load-brain")
            self.bus.emit({"type": "problem", "text": problem("internal").text, "link_label": "", "link": ""})
            self._presence.problem()

    def _make_services(self) -> Services:
        runner = Runner(self._paths, child_environment(self._paths, self._env.dry_run))
        agents = Agents(
            lambda: self._client, lambda: self._brain.plain, self._settings, self._meter, self._paths
        )
        builder = Builder(
            agents=agents, library=self._library, runner=runner, approvals=self._approvals, emit=self.bus.emit
        )
        return Services(
            paths=self._paths,
            pc=self._pc,
            approvals=self._approvals,
            memory=self._memory,
            reminders=self._reminders,
            power=self._power,
            library=self._library,
            runner=runner,
            builder=builder,
            emit=self.bus.emit,
            token=CancelToken(),
            apps=self._apps,
            own_files=OwnFiles(self._paths.data / "pages.json"),
        )

    def _load_voice(self) -> None:
        self._models.load(self._voices_changed)
        self._pack_keeper.note("voice loaded")

    def _load_apps(self) -> None:
        """Windows takes seconds for the list, which the first "open Spotify" then doesn't have to wait for."""
        try:
            self._apps.prepare(self._pc)
        except Exception:
            log.error("apps")

    def _voices_changed(self) -> None:
        """A model has been loaded or has failed, or what ElevenLabs can do is something else now."""
        if self._knows_voice_key.is_set():
            self._cant_speak.update(self._find_cant_speak)
            self._cant_listen.update(self._find_cant_listen)
            self._hindi_notice.update(self._find_hindi_notice)
        self._show_speaking()

    def _find_cant_speak(self) -> bool:
        has_no_voice = "voice" in self._models.failed and not self._speaker.can_be_heard
        return has_no_voice and not self._service.is_searching

    def _find_cant_listen(self) -> bool:
        failed = self._models.failed
        return "vad" in failed or "wake" in failed or ("whisper" in failed and not self._service.can_hear)

    def _show_lack(self, notice_id: str, text: str, is_there: bool) -> None:
        if is_there:
            self._notice(notice_id, text)
        else:
            self.bus.emit({"type": "notice_clear", "id": notice_id})

    # Commands. They come from any thread, and return at once.

    @property
    def ready(self) -> bool:
        """The brain is loaded, and no request is running or waiting."""
        return self._is_loaded and not self._brain.busy and not self._next

    @property
    def busy(self) -> bool:
        """A request or a power countdown is running."""
        return self._brain.busy or self._power.running

    @property
    def will_be_heard(self) -> bool:
        """What Jarvis says now reaches the owner's ears: the voice is on, and there is a loudspeaker."""
        return self._speaker.will_be_heard

    @_command
    def send_text(self, text: str, spoken: bool, english_only: bool = False) -> None:
        """english_only: the words come from a recogniser that knows no other language."""
        # Half a surrogate pair, which copied text may hold, can't be sent, and the conversation would be stuck with it.
        text = text.encode("utf-8", "replace").decode()
        if not text.strip():
            return
        if self._language and not spoken:
            self._language.follow(text)
        if len(text) > LONGEST_TEXT:
            self._hint(TOO_LONG)
        elif not self._key:
            self._key_panel.open()
        elif is_stop(text):
            # In this order, because what was waiting comes back into the box that is emptied here.
            self._accept(spoken)
            self.stop_everything()
        else:
            with self._deciding:
                self._use_text(text, spoken, english_only)

    def _use_text(self, text: str, spoken: bool, english_only: bool) -> None:
        card = self._approvals.open_card
        if card and not spoken:
            choice = yes_or_no(text)
            if choice != "unclear" and self._approvals.answer(card.id, choice, "typed"):
                self._accept(spoken)
            else:
                self._hint(ANSWER_FIRST)
            return
        if not spoken and (self._brain.busy or self._next):
            self._show_next(f"{self._next}\n{text}" if self._next else text)
            self._accept(spoken)
            return
        self._brain.cancel()
        self._speaker.hush()
        self._accept(spoken)
        self._ask(text, spoken, english_only)
        self._work_changed()

    def _ask(self, text: str, spoken: bool, english_only: bool) -> None:
        self.bus.emit({"type": "user", "text": text, "spoken": spoken, "time": f"{datetime.now():%H:%M}"})
        self._brain.submit(text, spoken, english_only)

    def _show_next(self, text: str) -> None:
        self._next = text
        self.bus.emit({"type": "next", "text": text})

    def _give_back(self) -> None:
        """What was waiting won't become a request, so the owner gets it back into the box."""
        with self._deciding:
            text = self._next
            if text:
                self._show_next("")
                self.bus.emit({"type": "give_back", "text": text})

    def _accept(self, spoken: bool) -> None:
        """The page empties its box only now, so that no text is lost that Jarvis didn't take."""
        if not spoken:
            self.bus.emit({"type": "accepted"})

    @_command
    def stop_everything(self) -> None:
        """What is only planned isn't going on yet, so it stays."""
        self._give_back()
        self._brain.cancel()
        self._speaker.hush()
        if self._power.running:
            self._power.cancel()
        self._voice.stop_listening()

    @_command
    def talk(self) -> None:
        """The owner wants to say something now. Whatever Jarvis is saying or doing is over then, so that they can
        correct it at any time. A card that needs a click can't be answered by voice."""
        card = self._approvals.open_card
        if card and card.level == Level.ASK_CLICK:
            return
        if not self._key:
            self._key_panel.open()
            return
        if self._has_just_heard():
            return
        # While the owner is speaking, the engine takes it as the end of that.
        if not card and self._listening in ("", "hearing"):
            self.stop_everything()
        self._voice.talk()

    def _has_just_heard(self) -> bool:
        """The owner has finished speaking a moment ago. Jarvis has noticed the pause itself and is at work on it, so a
        click that was meant to say so mustn't throw their words away."""
        is_at_it = self._listening == "hearing" or (self._brain.busy and not self._speaker.speaking)
        return is_at_it and not self._power.running and time.monotonic() - self._heard_at < LATE_CLICK

    @_command
    def stop_power(self) -> None:
        self._power.cancel()

    @_command
    def answer_card(self, card_id: str, choice: str, by: By) -> bool:
        return self._approvals.answer(card_id, choice, by)

    @_command
    def set_mic(self, on: bool) -> None:
        self._mic_on = on
        self._listen_if_wanted()
        self._save(lambda: save_switch(self._paths.settings_file, "mic_on", on))

    @_command
    def set_voice(self, on: bool) -> None:
        self._speaker.set_on(on)
        self.bus.emit({"type": "voice", "on": on})
        self._save(lambda: save_switch(self._paths.settings_file, "voice_on", on))

    @_command
    def new_conversation(self) -> None:
        self._give_back()
        self._brain.new_conversation()
        self._speaker.hush()

    @_command
    def open_link(self, url: str) -> None:
        ruling, address = judge_url(url)
        if ruling.level != Level.BLOCK:
            self._errands.do(lambda: self._open(address))

    @_command
    def open_key_page(self) -> None:
        self._errands.do(lambda: self._open(KEY_PAGE))

    @_command
    def save_key(self, key: str) -> None:
        self._key_panel.save(key)

    @_command
    def open_voice_panel(self) -> None:
        if self._would_be_covered():
            return
        self._voice_panel.open()
        # It may have come up just now, when there was no panel yet that had to give way.
        if self._would_be_covered():
            self._voice_panel.close()

    @_command
    def close_voice_panel(self) -> None:
        self._voice_panel.close()

    @_command
    def open_voice_page(self, which: str) -> None:
        self._errands.do(lambda: self._open(VOICE_PAGES[which]))

    @_command
    def save_voice_key(self, key: str) -> None:
        self._voice_panel.save(key)

    @_command
    def choose_voice(self, voice_id: str) -> None:
        self._voice_panel.choose(voice_id)

    @_command
    def hear_voice(self, voice_id: str) -> None:
        self._voice_panel.listen(voice_id)

    @_command
    def use_built_in_voice(self) -> None:
        self._voice_panel.use_built_in()

    # What the commands need

    def _open(self, address: str) -> None:
        try:
            run_blocking(lambda: self._pc.open_url(address), CancelToken(), "open-link")
        except PcProblem as failed:
            self._hint(str(failed))

    def _save(self, save: Callable[[], None]) -> None:
        """Saves a choice of the owner, which counts already."""

        def save_or_tell() -> None:
            try:
                save()
            except SaveError as failed:
                self._saving_failed(str(failed))

        self._errands.do(save_or_tell)

    def _would_be_covered(self) -> bool:
        """There is something to answer or to stop, which the voice panel would hide."""
        return bool(self._approvals.open_card) or self._power.running or self._key_panel.is_open

    def _offer_voice(self) -> None:
        """Claude's key is there. Now the owner can decide about ElevenLabs, unless they have done so already."""
        self._knows_voice_key.wait()
        if self._service.is_wanted and not self._service.has_key:
            self.open_voice_panel()

    def _use_key(self, key: str) -> None:
        self._key = key
        self._connect()
        self._presence.set(has_key=True)
        self._listen_if_wanted()

    def _connect(self) -> None:
        """Gives the brain a client with the present key, as soon as there are both a key and tools."""
        with self._connecting:
            if self._is_loaded:
                self._client = ClaudeClient(self._key, self._env.base_url) if self._key else None
                self._brain.set_client(self._client)

    def _listen_if_wanted(self) -> None:
        """Without a key nothing that is said could be answered, so the microphone stays closed."""
        self._voice.set_mic(self._mic_on and bool(self._key))

    # What the parts report

    def _request_finished(self, spoken: bool, ended: str) -> None:
        if ended == "normal":
            self._pack_keeper.note("answered")
        if ended == "problem":
            self._give_back()
        goes_on = self._ask_next()
        self._work_changed()
        self._voice.request_finished(spoken and ended in ("normal", "step_limit") and not goes_on)

    def _ask_next(self) -> bool:
        """Turns what was waiting into a request, unless spoken words have gone first. After a stop it was typed since then."""
        with self._deciding:
            text = self._next
            if not text or self._brain.busy:
                return False
            self._show_next("")
            self._ask(text, spoken=False, english_only=False)
        return True

    def _claude_failed(self, found: Problem) -> None:
        if found.code != "bad_key":
            self._presence.problem()
            return
        self._key = None
        self._connect()
        self._presence.set(has_key=False)
        self._listen_if_wanted()
        self._key_panel.refuse()

    def _card_opened(self, card: Card) -> None:
        needs_click = card.level == Level.ASK_CLICK
        self._voice_panel.close()
        self._presence.set(card="click" if needs_click else "ask")
        self._brain.show_waiting(True)
        question = Line(card.spoken, card.spoken_hindi or card.spoken)
        # The engine listens for the answer once this has been heard, so it has to be on its way by then.
        self._speech.say_line(LOOK_AND_CLICK if needs_click else question)
        self._voice.card_opened(card)
        self._stop_changed()

    def _card_closed(self, card: Card, answer: Answer) -> None:
        self._presence.set(card="")
        self._brain.show_waiting(False)
        self._voice.card_closed()
        # What is left of the question needn't be heard any more.
        self._speaker.hush()
        if answer == "timeout":
            self._hint(NO_ANSWER)
        self._stop_changed()

    def _reminder_is_due(self, reminder: Reminder, late: bool) -> None:
        when = when_due(reminder.due, self._reminders.now()) if late else None
        self.bus.emit({"type": "reminder", "id": reminder.id, "text": reminder_line(reminder.text, when).en})
        own = language_of(reminder.text) if self._language else None
        say_line(spoken_reminder(reminder.text, when), own or language_now(self._language), self._voice.announce)

    def _last_seconds_begin(self, line: Line) -> None:
        """Of something that was planned. The reply that said so was long ago."""

        def announce(text: str, *english: str) -> None:
            self._power_line = text
            self._voice.announce(text, *english)

        say_line(line, language_now(self._language), announce)

    def _show_speaking(self) -> None:
        """While the voice is loading, sentences wait for it, but nothing can be heard yet."""
        self._presence.set(speaking=self._speaker.speaking and self._speaker.can_be_heard)
        self._stop_changed()

    def _voice_changed(self, what: str, value: str) -> None:
        """The engine is listening for something else, or the state of the microphone is a new one."""
        if what == "mic":
            self.bus.emit({"type": "mic", "state": value})
        else:
            self._listening = value
            if value == "hearing":
                self._heard_at = time.monotonic()
        self._presence.set(**{what: value})
        self._stop_changed()

    def _work_changed(self) -> None:
        self._working.update(lambda: self._brain.busy)
        self._stop_changed()

    def _stop_changed(self) -> None:
        self._can_stop.update(self._has_something_to_stop)

    def _has_something_to_stop(self) -> bool:
        return self.busy or self._speaker.speaking or bool(self._listening)

    def _watch(self, event: Event) -> None:
        kind = event["type"]
        if kind == "reply_drop":
            # A safety check has taken back a reply, so what wasn't said of it yet mustn't be heard.
            self._speaker.hush()
        elif kind in ("countdown", "countdown_close"):
            self._presence.set(counting=self._power.running)
            self._stop_changed()
            if self._power.running:
                self._voice_panel.close()
        elif kind == "key_panel" and event["open"]:
            self._voice_panel.close()
        elif kind == "state":
            log.event("state", state=event["state"])

    def _meets_hindi(self) -> None:
        """Somebody has typed or spoken Hindi, and the parts that are built in can't say or understand it."""
        self._has_met_hindi = True
        if self._knows_voice_key.is_set():
            self._hindi_notice.update(self._find_hindi_notice)

    def _find_hindi_notice(self) -> str:
        """"" until it is needed, then "there", and "over" for good as soon as ElevenLabs can speak."""
        now = self._hindi_notice.last
        if now == "there" and self._service.can_speak:
            return "over"
        if not now and self._has_met_hindi and not (self._service.has_key and self._service.is_wanted):
            return "there"
        return now

    def _show_hindi_notice(self, now: str) -> None:
        if now == "there":
            self._notice("hindi", ONLY_ENGLISH, *((OPEN_PANEL, "Open the voice panel") if self._env.voice_url else ()))
        else:
            self.bus.emit({"type": "notice_clear", "id": "hindi"})

    def _saving_failed(self, text: str) -> None:
        self._notice("save", text)

    def _show_trouble(self, text: str) -> None:
        """text says what is wrong with the loudspeaker. It is empty when a sentence has been heard again."""
        if text:
            self._notice("speaker", text)
        else:
            self.bus.emit({"type": "notice_clear", "id": "speaker"})

    def _notice(self, notice_id: str, text: str, action: str = "", label: str = "") -> None:
        self.bus.emit(
            {"type": "notice", "id": notice_id, "text": text, "action": action, "action_label": label, "link": ""}
        )

    def _hint(self, text: str) -> None:
        self.bus.emit({"type": "hint", "text": text})
