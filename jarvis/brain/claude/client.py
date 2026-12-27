"""One call to Claude: sending it, reading the stream, and letting go of it the moment it is cancelled.

Reading from the network can't be interrupted on Windows. So a thread of its own does the reading and puts what it gets
on a queue; whoever waits for the call waits on that queue, and a cancelled call is simply left behind.
"""

from __future__ import annotations

import itertools
import queue
import threading
import time
from collections.abc import Callable, Collection
from typing import TYPE_CHECKING, Any

from jarvis import log
from jarvis.brain.claude.errors import code_of
from jarvis.brain.claude.prices import cost_of, models_of, standard_models
from jarvis.brain.claude.wire import to_wire, to_wire_ahead
from jarvis.brain.mind import BlockEnd, BlockStart, CallFailed, Item, Reply, TextDelta
from jarvis.cancel import CancelToken

if TYPE_CHECKING:
    import anthropic
    from anthropic.types.beta import BetaMessage

    from jarvis.brain.mind import Model, Request

CONNECT_SECONDS = 10.0
SILENCE_SECONDS = 120.0
WRITE_SECONDS = 30.0
LONGEST_CALL = 15 * 60.0
# Opening a new connection takes a third of a second, and often more.
KEPT_OPEN_SECONDS = 300.0


class ClaudeClient:
    """A mind of mind.py. CallFailed carries what the SDK raised, or one of two errors of Jarvis itself: TimeoutError for
    a call that took too long altogether, and EOFError for a stream that stopped without saying that it was finished.
    """

    def __init__(self, key: str, base_url: str) -> None:
        self._key = key
        self._base_url = base_url
        self._lock = threading.Lock()
        self._sdk: anthropic.Anthropic | None = None
        self._numbers = itertools.count(1)

    def call(self, request: Request, token: CancelToken, on_item: Callable[[Item], None] | None = None) -> Reply:
        wire = to_wire(request)
        text_was_passed_on = False

        def pass_on(item: Item) -> None:
            nonlocal text_was_passed_on
            if isinstance(item, TextDelta):
                text_was_passed_on = True
            if on_item:
                on_item(item)

        def read(sdk: anthropic.Anthropic, send: Callable[[Item | None], None]) -> Reply:
            return _read_stream(sdk, wire, token, send)

        started = time.monotonic()
        try:
            reply = self._run(read, token, pass_on)
        except CallFailed as failed:
            if not failed.opened or text_was_passed_on or _was_time_limit(failed.error):
                raise
            log.event("call", stop="repeated", kind=type(failed.error).__name__)
            reply = self._run(read, token, pass_on)
        log.event("call", stop=reply.stop_reason, seconds=time.monotonic() - started, **_token_counts(reply.usage))
        return reply

    def prepare(self, request: Request, token: CancelToken) -> Reply:
        wire = to_wire_ahead(request)
        reply = self._run(lambda sdk, send: _reply_of(sdk.beta.messages.create(**wire)), token, lambda item: None)
        log.event("call", stop="prepared", **_token_counts(reply.usage))
        return reply

    def check_model(self, model: str, token: CancelToken) -> None:
        self._run(lambda sdk, send: sdk.models.retrieve(model), token, lambda item: None)

    def models(self, token: CancelToken, always: Collection[str] = ()) -> list[Model]:
        # The list comes in pages, and going through it fetches them.
        return self._run(lambda sdk, send: models_of(sdk.models.list(), always), token, lambda item: None)

    def known_models(self) -> list[Model]:
        return standard_models()

    def close(self) -> None:
        with self._lock:
            sdk, self._sdk = self._sdk, None
        if sdk:
            sdk.close()

    def _run(
        self,
        work: Callable[[anthropic.Anthropic, Callable[[Item | None], None]], Any],
        token: CancelToken,
        on_item: Callable[[Item], None],
    ) -> Any:
        """Does the work in a thread `claude-{n}` and returns its result.

        The work passes on items, and None once Claude has begun to answer.
        """
        token.check()
        messages: queue.SimpleQueue[tuple[str, Any]] = queue.SimpleQueue()
        sdk = self._current_sdk()

        def in_thread() -> None:
            try:
                messages.put(("result", work(sdk, lambda item: messages.put(("item", item)))))
            except BaseException as error:
                messages.put(("failed", error))

        def let_go() -> None:
            messages.put(("cancelled", None))
            self._drop(sdk)

        unregister = token.on_cancel(let_go)
        threading.Thread(target=in_thread, name=f"claude-{next(self._numbers)}", daemon=True).start()
        deadline = time.monotonic() + LONGEST_CALL
        opened = False
        try:
            while True:
                try:
                    kind, value = messages.get(timeout=max(0.0, deadline - time.monotonic()))
                except queue.Empty:
                    self._drop(sdk)
                    raise CallFailed(TimeoutError(), opened, "timeout") from None
                token.check()
                if kind == "result":
                    return value
                if kind == "failed":
                    raise CallFailed(value, opened, code_of(value, opened)) from value
                if value is None:
                    opened = True
                else:
                    on_item(value)
        finally:
            unregister()

    def _current_sdk(self) -> anthropic.Anthropic:
        import anthropic
        import httpx2

        with self._lock:
            if self._sdk is None:
                timeout = anthropic.Timeout(
                    connect=CONNECT_SECONDS, read=SILENCE_SECONDS, write=WRITE_SECONDS, pool=CONNECT_SECONDS
                )
                line = anthropic.DefaultHttpxClient(
                    timeout=timeout, limits=httpx2.Limits(keepalive_expiry=KEPT_OPEN_SECONDS)
                )
                self._sdk = anthropic.Anthropic(
                    api_key=self._key, base_url=self._base_url, timeout=timeout, http_client=line
                )
            return self._sdk

    def _drop(self, sdk: anthropic.Anthropic) -> None:
        """Closes a client that a thread may still be reading from. The next call makes a new one."""
        with self._lock:
            if self._sdk is sdk:
                self._sdk = None
        sdk.close()


def _read_stream(
    sdk: anthropic.Anthropic, wire: dict[str, Any], token: CancelToken, send: Callable[[Item | None], None]
) -> Reply:
    finished = False
    with sdk.beta.messages.stream(**wire) as stream:
        token.check()
        send(None)
        for event in stream:
            token.check()
            if event.type == "text":
                send(TextDelta(event.text))
            elif event.type == "content_block_start":
                send(BlockStart(event.content_block.to_dict()))
            elif event.type == "content_block_stop":
                send(BlockEnd(event.content_block.to_dict()))
            elif event.type == "message_stop":
                finished = True
        if not finished:
            # The SDK takes a stream that just stops for a whole message.
            raise EOFError
        message = stream.get_final_message()
    return _reply_of(message)


def _reply_of(message: BetaMessage) -> Reply:
    usage = message.usage.to_dict()
    return Reply(
        content=[block.to_dict() for block in message.content],
        stop_reason=message.stop_reason,
        model=message.model,
        usage=usage,
        container=message.container.id if message.container else None,
        dollars=cost_of(message.model, usage),
    )


def _was_time_limit(error: BaseException) -> bool:
    import anthropic

    return isinstance(error, (TimeoutError, anthropic.APITimeoutError))


def _token_counts(usage: dict[str, Any]) -> dict[str, int]:
    names = {
        "read": "input_tokens",
        "cached": "cache_read_input_tokens",
        "stored": "cache_creation_input_tokens",
        "written": "output_tokens",
    }
    return {short: usage.get(name) or 0 for short, name in names.items()}
