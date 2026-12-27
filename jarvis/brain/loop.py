"""The conversation loop. It takes the owner's requests one by one, and calls Claude for each until it is answered.

Whatever happens, a request ends with a message of Jarvis's as the last one in the history. Claude joins neighbouring
messages of the same role, so the owner's next words would otherwise become part of a tool result.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from jarvis import log
from jarvis.brain.client import BlockEnd, BlockStart, CallFailed, TextDelta
from jarvis.brain.history import Action, Conversation, replayable, tool_calls, visible_text
from jarvis.brain.problems import problem, problem_from
from jarvis.brain.sources import collect_sources
from jarvis.brain.turn import Steps, Turn
from jarvis.cancel import Cancelled, CancelToken
from jarvis.language import language_now
from jarvis.lines import DONE, STEP_LIMIT, Line
from jarvis.safety.urls import host_of

if TYPE_CHECKING:
    from datetime import datetime

    from jarvis.brain.client import ClaudeClient, Item, Reply
    from jarvis.brain.cost import Meter
    from jarvis.brain.problems import Problem
    from jarvis.events import Event
    from jarvis.language import LastLanguage
    from jarvis.settings import Settings
    from jarvis.tools.registry import Outcome, ToolBox
    from jarvis.voice.text import SpeechFeed

Ended = Literal["normal", "step_limit", "stopped", "problem"]

MOST_CALLS = 40
MOST_PAUSES = 5
MOST_REFUSALS = 3
# Without the extras Claude doesn't shorten a long conversation by itself.
LONGEST_PLAIN = 150_000

# How a request that didn't end by itself is closed in the history: after a part of a reply, and without one.
STOPPED = ("(The owner stopped me here.)", "The owner stopped me before I went any further.")
FAILED = ("(A technical problem cut this reply off.)", "A technical problem stopped me before I could answer.")
CUT_OFF = ("(This reply was cut off before the end.)", "My reply was cut off before I could say anything.")
TOO_MANY_PAUSES = (
    "(The web search went on too long, so I stopped it here.)",
    "The web search went on too long, so I stopped it.",
)

# Why a tool call wasn't run.
OWNER_DECLINED = (
    "Not run, because the owner turned down an earlier step in the same reply. Call it again only if it still makes "
    "sense without that step."
)
OWNER_STOPPED = "Not run: the owner pressed stop first."
LIMIT_REACHED = "Not run: this request reached its limit of {most} steps."
FAULT = "Not run, because of a fault in Jarvis."

INTERRUPTED_NOTE = "This part of the response was interrupted before it finished."
SEARCH_TOOLS = ("web_search", "web_fetch")
STEP_STATUS = {"timeout": "declined", "blocked": "failed"}

STOPPED_HINT = "Stopped."
NEW_CONVERSATION_HINT = "New conversation. I still remember what you asked me to remember."
VERY_LONG_HINT = "That conversation had become very long, so I've started a new one."
WITHOUT_EXTRAS: dict[str, Any] = {
    "type": "notice",
    "id": "extras",
    "text": (
        "Claude turned down one of the extras Jarvis uses, so it works without web search and without a backup model "
        "until the next start. Check on the Capabilities page of the Anthropic Console that web search and web fetch are "
        "switched on, then start Jarvis again."
    ),
    "action": "link",
    "action_label": "Open that page",
    "link": "https://platform.claude.com/settings/capabilities",
}


@dataclass
class _Talk:
    """The running conversation, and what the loop has to know about it."""

    history: Conversation
    had_reply: bool = False
    refusals: int = 0
    size: int = 0


@dataclass(eq=False)
class _Request:
    """One request of the owner, from submit() to its end."""

    text: str
    spoken: bool
    english_only: bool
    token: CancelToken = field(default_factory=CancelToken)
    calls: int = 0
    pauses: int = 0
    replies: list[Reply] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)
    # The part of a reply that has arrived so far, as blocks.
    received: list[dict[str, Any]] = field(default_factory=list)


class Brain:
    """Owns the conversation. Its thread `brain` answers one request at a time; the others wait in a queue."""

    def __init__(
        self,
        *,
        settings: Settings,
        make_system: Callable[[], str],
        meter: Meter,
        speech: SpeechFeed,
        emit: Callable[[Event], None],
        now: Callable[[], datetime],
        on_finished: Callable[[bool, str], None],
        max_calls: int = MOST_CALLS,
        on_problem: Callable[[Problem], None] = lambda found: None,
        on_stopped: Callable[[], None] = lambda: None,
        language: LastLanguage | None = None,
    ) -> None:
        """language: None if the owner has chosen English for good."""
        self.plain = False
        self._settings = settings
        self._make_system = make_system
        self._meter = meter
        self._speech = speech
        self._emit = emit
        self._now = now
        self._on_finished = on_finished
        self._on_problem = on_problem
        self._on_stopped = on_stopped
        self._language = language
        self._max_calls = max_calls
        self._changed = threading.Condition()
        self._toolbox: ToolBox | None = None
        self._client: ClaudeClient | None = None
        self._unfinished: list[_Request] = []
        # None stands for a new conversation.
        self._tasks: deque[_Request | None] = deque()
        self._quitting = False
        self._talk: _Talk | None = None
        self._turn = Turn(emit, speech, now)
        self._steps = Steps(emit, speech)
        self.threads = (threading.Thread(target=self._run, name="brain", daemon=True),)

    @property
    def busy(self) -> bool:
        return bool(self._unfinished)

    def start(self) -> None:
        self.threads[0].start()

    def set_tools(self, toolbox: ToolBox) -> None:
        with self._changed:
            self._toolbox = toolbox
            self._changed.notify_all()

    def set_client(self, client: ClaudeClient | None) -> None:
        with self._changed:
            self._client = client
            self._changed.notify_all()

    def submit(self, text: str, spoken: bool, english_only: bool = False) -> None:
        """english_only: the words come from a recogniser that knows no other language."""
        request = _Request(text, spoken, english_only)
        with self._changed:
            self._unfinished.append(request)
            self._tasks.append(request)
            self._changed.notify_all()

    def cancel(self) -> None:
        """Stops the running request and those that wait."""
        for request in list(self._unfinished):
            request.token.cancel()
        with self._changed:
            self._changed.notify_all()

    def new_conversation(self) -> None:
        with self._changed:
            self._tasks.append(None)
        self.cancel()

    def stop(self) -> None:
        with self._changed:
            self._quitting = True
        self.cancel()

    def show_waiting(self, waits: bool) -> None:
        """A card has opened or closed for the tool that is running."""
        self._steps.show_waiting(waits)

    # Everything below runs on the thread `brain`.

    def _run(self) -> None:
        while self._wait_for_task():
            task = self._tasks.popleft()
            try:
                if task is None:
                    self._start_over()
                else:
                    self._handle(task)
            except Exception:
                log.error("brain")

    def _wait_for_task(self) -> bool:
        """Returns once the first task can be done, or False when Jarvis closes."""
        with self._changed:
            while not self._quitting:
                if self._tasks:
                    first = self._tasks[0]
                    if first is None or first.token.is_set or (self._toolbox and self._client):
                        return True
                self._changed.wait()
        return False

    def _start_over(self) -> None:
        self._talk = None
        self._emit({"type": "cleared"})
        self._emit({"type": "hint", "text": NEW_CONVERSATION_HINT})

    def _handle(self, request: _Request) -> None:
        started = time.monotonic()
        ended: Ended = "problem"
        try:
            self._turn.start_request()
            ended = self._answer(request)
        finally:
            while self._tasks and self._tasks[0] is None:
                # Whatever is asked from now on already belongs to the new conversation.
                self._tasks.popleft()
                self._start_over()
            self._unfinished.remove(request)
            seconds = time.monotonic() - started
            log.event("request", spoken=request.spoken, ended=ended, calls=request.calls, seconds=seconds)
            self._on_finished(request.spoken, ended)

    def _answer(self, request: _Request) -> Ended:
        if request.token.is_set:
            # It was still waiting, so the history knows nothing of it.
            self._emit({"type": "hint", "text": STOPPED_HINT})
            return "stopped"
        try:
            talk = self._prepare_talk()
            talk.history.start_request(request.text, request.spoken, self._now(), request.english_only)
            while True:
                reply = self._call(talk, request)
                ended = self._handle_reply(talk, request, reply)
                if ended:
                    return ended
        except Cancelled:
            return self._close_stopped(talk, request)
        except CallFailed as failed:
            return self._close(request, FAILED, self._problem_from(talk, failed), failed.error)
        except Exception:
            log.error("brain")
            return self._close(request, FAILED, problem("internal"))

    def _problem_from(self, talk: _Talk, failed: CallFailed) -> Problem:
        return problem_from(failed, first_call=not talk.had_reply, model=self._settings.model)

    def _prepare_talk(self) -> _Talk:
        """The running conversation, or a new one. System prompt, tools, model and effort stay as they are then."""
        if self._talk and self.plain and self._talk.size > LONGEST_PLAIN:
            self._talk = None
            self._emit({"type": "hint", "text": VERY_LONG_HINT})
        if not self._talk:
            history = Conversation(
                model=self._settings.model,
                effort=self._settings.effort,
                system=self._make_system(),
                tools=self._toolbox.schemas(web=not self.plain),
                plain=self.plain,
            )
            self._talk = _Talk(history)
        return self._talk

    def _call(self, talk: _Talk, request: _Request) -> Reply:
        try:
            reply = self._send(talk, request)
        except CallFailed as failed:
            if self.plain or self._problem_from(talk, failed).code != "first_bad_request":
                raise
            reply = self._send_without_extras(talk, request)
        self._meter.add(reply)
        request.replies.append(reply)
        talk.had_reply = True
        names = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        talk.size = sum(reply.usage.get(name) or 0 for name in names)
        return reply

    def _send(self, talk: _Talk, request: _Request) -> Reply:
        request.token.check()
        request.calls += 1
        request.received = []
        self._turn.start_stretch()
        return self._client.call(talk.history.to_request(), request.token, lambda item: self._take(request, item))

    def _send_without_extras(self, talk: _Talk, request: _Request) -> Reply:
        """An account can lack one of the extras Jarvis asks for, and Claude then turns down every request."""
        with_extras = talk.history
        talk.history = with_extras.without_extras(self._toolbox.schemas(web=False))
        try:
            reply = self._send(talk, request)
        except BaseException:
            talk.history = with_extras
            raise
        self.plain = True
        self._emit(WITHOUT_EXTRAS)
        return reply

    def _take(self, request: _Request, item: Item) -> None:
        """Shows a part of a reply that has just come in."""
        if isinstance(item, TextDelta):
            if request.received[-1:] and request.received[-1]["type"] == "text":
                request.received[-1]["text"] += item.text
            else:
                request.received.append({"type": "text", "text": item.text})
            self._turn.add(item.text)
            return
        kind = item.block["type"]
        if isinstance(item, BlockStart) and kind != "text":
            request.received.append({"type": kind})
            self._turn.start_stretch()
            if kind == "fallback":
                # Another model carries on, and what the first one had begun is lost.
                self._steps.end_all("stopped")
        elif isinstance(item, BlockEnd):
            if kind == "thinking":
                note = (item.block.get("thinking") or "").strip()
                if note and note != INTERRUPTED_NOTE:
                    self._turn.add_note(note)
            elif kind == "server_tool_use":
                self._steps.start(item.block["id"], *self._label_server_tool(item.block))
            elif kind.endswith("_tool_result"):
                self._steps.end(item.block["tool_use_id"], "failed" if _holds_error(item.block) else "done")

    def _label_server_tool(self, block: dict[str, Any]) -> tuple[str, str]:
        if block["name"] in SEARCH_TOOLS:
            return self._toolbox.label(block["name"], block["input"])
        return "Working with the results", ""

    def _handle_reply(self, talk: _Talk, request: _Request, reply: Reply) -> Ended | None:
        """Does what the end of a reply asks for. Returns None when Claude has to be called again."""
        reason = reply.stop_reason
        calls = tool_calls(replayable(reply.content))
        at_limit = request.calls >= self._max_calls
        if reason == "refusal":
            return self._close_refused(talk, request)
        if reason in ("end_turn", "stop_sequence") and not calls:
            return self._finish(talk, request, reply)
        if reason == "tool_use" and calls:
            talk.history.add_reply(reply)
            request.received = []
            self._run_tools(talk, request, calls, LIMIT_REACHED.format(most=self._max_calls) if at_limit else "")
            return self._close_at_limit(talk, request) if at_limit else None
        if reason in ("pause_turn", "compaction") and not calls:
            request.pauses += 1
            if request.pauses > MOST_PAUSES:
                return self._close(request, TOO_MANY_PAUSES, problem("pause_limit"))
            talk.history.add_reply(reply)
            request.received = []
            return self._close_at_limit(talk, request) if at_limit else None
        code = {
            "max_tokens": "too_long",
            "server_timeout": "timeout",
            "model_context_window_exceeded": "context_full",
        }.get(reason or "", "ended_early")
        return self._close(request, CUT_OFF, problem(code))

    def _finish(self, talk: _Talk, request: _Request, reply: Reply) -> Ended:
        """The normal end, unless the reply is empty."""
        if visible_text(reply.content):
            talk.history.add_reply(reply)
            self._turn.start_stretch()
        elif any(action.outcome == "done" for action in request.actions):
            self._add_own(talk, request, DONE)
        else:
            return self._close(request, CUT_OFF, problem("ended_early"))
        talk.refusals = 0
        self._steps.end_all("stopped")
        self._turn.close()
        sources = [
            {"title": source.title, "url": source.url, "host": host_of(source.url)}
            for source in collect_sources(request.replies)
        ]
        if sources:
            self._emit({"type": "sources", "items": sources})
        return "normal"

    def _run_tools(self, talk: _Talk, request: _Request, calls: list[dict[str, Any]], why_not: str) -> None:
        """Runs the calls of a reply one after the other. why_not: why none of them may run, or ""."""
        results = {call["id"]: _result(call, _not_run(FAULT)) for call in calls}
        try:
            for call in calls:
                if request.token.is_set:
                    why_not = why_not or OWNER_STOPPED
                label, detail = self._toolbox.label(call["name"], call["input"])
                if why_not:
                    self._steps.skip(call["id"], label, detail)
                    results[call["id"]] = _result(call, _not_run(why_not))
                    continue
                self._steps.start(call["id"], label, detail)
                outcome = self._toolbox.run(call, request.token)
                self._steps.end(call["id"], STEP_STATUS.get(outcome.status, outcome.status))
                results[call["id"]] = _result(call, _content_of(outcome))
                if outcome.status == "done":
                    request.actions.append(Action(call["id"], outcome.summary, "done"))
                elif outcome.has_acted or (outcome.status == "stopped" and not outcome.nothing_done):
                    request.actions.append(Action(call["id"], outcome.summary, "stopped, may not have finished"))
                if outcome.status in ("declined", "timeout"):
                    why_not = OWNER_DECLINED
        finally:
            # Claude refuses a history in which a call has no result.
            talk.history.add_results(list(results.values()))

    def _close_at_limit(self, talk: _Talk, request: _Request) -> Ended:
        self._steps.end_all("stopped")
        self._add_own(talk, request, STEP_LIMIT.filled(n=self._max_calls))
        self._turn.close()
        return "step_limit"

    def _add_own(self, talk: _Talk, request: _Request, line: Line) -> None:
        """A reply that comes from Jarvis itself. Claude sees it as its own, so it has to be in the same language."""
        language = language_now(self._language)
        talk.history.close_request(line.said_in(language), request.actions)
        self._turn.add_own(line, language)

    def _close_stopped(self, talk: _Talk, request: _Request) -> Ended:
        talk.history.close_request(_closing_text(STOPPED, request), request.actions)
        self._steps.end_all("stopped")
        if self._turn.is_open:
            self._turn.close("Stopped")
        else:
            self._turn.close()
            self._emit({"type": "hint", "text": STOPPED_HINT})
        # One more sentence may have slipped in since the stop. Once the request no longer counts as unfinished, it
        # could be a reminder that is being said.
        self._on_stopped()
        return "stopped"

    def _close_refused(self, talk: _Talk, request: _Request) -> Ended:
        """A safety check stopped the reply. Nothing of it may stay, neither on screen nor in the history."""
        talk.refusals += 1
        self._turn.take_back()
        self._steps.end_all("stopped")
        talk.history.remove_request(request.actions)
        return self._report(problem("refused_again" if talk.refusals >= MOST_REFUSALS else "refused"))

    def _close(
        self, request: _Request, texts: tuple[str, str], found: Problem, error: BaseException | None = None
    ) -> Ended:
        """Ends a request with a problem. What was shown of the reply stays."""
        if self._talk:
            self._talk.history.close_request(_closing_text(texts, request), request.actions)
        self._steps.end_all("failed")
        self._turn.close()
        return self._report(found, error)

    def _report(self, found: Problem, error: BaseException | None = None) -> Ended:
        log.event(
            "problem",
            code=found.code,
            status=getattr(error, "status_code", None),
            request_id=getattr(error, "request_id", None),
        )
        if found.new_conversation:
            self._talk = None
        self._emit({"type": "problem", "text": found.text, "link_label": found.link_label, "link": found.link})
        self._speech.say_line(found.spoken)
        self._on_problem(found)
        return "problem"


def _closing_text(texts: tuple[str, str], request: _Request) -> str:
    after_a_part, without = texts
    part = visible_text(request.received)
    return f"{part}\n\n{after_a_part}" if part else without


def _content_of(outcome: Outcome) -> dict[str, Any]:
    return {"content": outcome.content} | ({} if outcome.status == "done" else {"is_error": True})


def _not_run(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "is_error": True}


def _result(call: dict[str, Any], content: dict[str, Any]) -> dict[str, Any]:
    return {"type": "tool_result", "tool_use_id": call["id"], **content}


def _holds_error(block: dict[str, Any]) -> bool:
    content = block.get("content")
    return isinstance(content, dict) and str(content.get("type", "")).endswith("_error")
