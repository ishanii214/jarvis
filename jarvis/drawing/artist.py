"""Claude at work on one drawing: it writes the page, looks at how that came out, and corrects it. This is a
conversation of its own, so the main one stays small."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from jarvis import log
from jarvis.brain.history import is_blank, replayable, visible_text
from jarvis.brain.mind import CallFailed, Request
from jarvis.brain.problems import problem_from
from jarvis.drawing import prompts
from jarvis.drawing.page import changed, page_in, reason_in
from jarvis.errors import ToolFailed
from jarvis.sites.crew import PASSES, said, shown
from jarvis.sites.edge import PageError

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from jarvis.brain.cost import Meter
    from jarvis.brain.mind import Mind, Reply
    from jarvis.cancel import CancelToken
    from jarvis.drawing.sizes import Size
    from jarvis.insets import Inset

EFFORT = "high"
# Thinking counts, too, and an illustration with many paths alone takes twenty thousand.
MOST_TOKENS = 64_000
# The next request comes within minutes and begins the same way.
KEEP_MINUTES = 5
# How often it looks its drawing over. The second time shows whether the corrections have worked.
MOST_LOOKS = 2

STOPPED = "Claude's safety check stopped this, so nothing was drawn."
TOO_LARGE = "The drawing became too large and wasn't finished. A simpler one would work."
NO_PAGE = "Claude gave no drawing back. Try again with other words."
FOREIGN = "The conversation about this drawing couldn't go on. Try again."


class Artist:
    def __init__(
        self,
        *,
        client: Callable[[], Mind],
        plain: Callable[[], bool],
        model: Callable[[], str],
        meter: Meter,
        token: CancelToken,
        tell: Callable[[str], None],
    ) -> None:
        """tell: gets a few words about what is going on."""
        self._client = client
        self._plain = plain
        self._model = model
        self._meter = meter
        self._token = token
        self._tell = tell
        self._messages: list[dict[str, Any]] = []

    def draw(self, wish: str, size: Size, ending: str, insets: Sequence[Inset], before: str = "") -> str:
        """The page of a new drawing. before: that of an earlier one, if it is another version of that."""
        self._tell("writing it")
        answer = self._ask([*_seen(insets), said(prompts.first_message(wish, size, ending, insets, before))])
        return self._page(answer)

    def change(self, change: str, size: Size, insets: Sequence[Inset], page: str) -> tuple[str, list[str]]:
        """The page with this change, and the beginnings of what couldn't be put in."""
        self._tell("changing it")
        answer = self._ask([*_seen(insets), said(prompts.change_message(change, size, insets, page))])
        if reason := reason_in(answer):
            raise ToolFailed(reason)
        new, failed = changed(page, answer)
        if new == page:
            new, failed = self._page(self._ask([said(prompts.WHOLE_PAGE)])), []
        return new, failed

    def look_over(
        self, page: str, failed: list[str], show: Callable[[str], tuple[list[str], list[str]]], look: Callable[[], bytes]
    ) -> str:
        """Corrects a page as long as something is wrong with it. show: puts a page before the browser, and gives what
        was measured and the typefaces that are missing. The best page is before the browser at the end."""
        told, missing = show(page)
        for _ in range(MOST_LOOKS):
            self._tell("looking it over")
            try:
                answer = self._ask([shown(look()), said(prompts.look_message(told, missing, failed))])
            except ToolFailed as problem:
                # There is a drawing already, and it is better than none.
                log.event("drawing", unchecked=str(problem)[:200])
                break
            new, failed = changed(page, answer)
            if new == page:
                break
            self._tell("correcting it")
            try:
                now, missing = show(new)
                is_worse = len(now) > len(told) + 1
            except PageError as broken:
                log.event("drawing", undone=str(broken)[:200])
                is_worse = True
            if is_worse:
                show(page)
                break
            page, told = new, now
        return page

    def _page(self, answer: str) -> str:
        if reason := reason_in(answer):
            raise ToolFailed(reason)
        if page := page_in(answer):
            return page
        raise ToolFailed(NO_PAGE)

    def _ask(self, blocks: list[dict[str, Any]]) -> str:
        self._messages.append({"role": "user", "content": blocks})
        reply = self._reply()
        content = [block for block in replayable(reply.content) if not is_blank(block)]
        if reply.stop_reason == "refusal":
            raise ToolFailed(STOPPED)
        if reply.stop_reason == "max_tokens":
            raise ToolFailed(TOO_LARGE)
        if reply.stop_reason != "end_turn" or not content:
            raise ToolFailed(NO_PAGE)
        self._messages.append({"role": "assistant", "content": content})
        return visible_text(content)

    def _reply(self) -> Reply:
        """The answer to all that was said so far. What passes by itself is waited for."""
        request = Request(
            model=self._model(),
            effort=EFFORT,
            system=prompts.ARTIST_PROMPT,
            messages=list(self._messages),
            most_tokens=MOST_TOKENS,
            keep=KEEP_MINUTES,
            plain=self._plain(),
        )
        waited = 0
        while True:
            try:
                reply = self._client().call(request, self._token)
            except CallFailed as failed:
                pauses = PASSES.get(failed.code, ())
                if waited >= len(pauses):
                    found = problem_from(failed, first_call=False, model=request.model)
                    # Some texts say that the conversation starts afresh. That would be the main one, which goes on.
                    raise ToolFailed(FOREIGN if found.new_conversation else found.text) from failed
                log.event("drawing", waits=pauses[waited], because=failed.code)
                self._token.wait(pauses[waited])
                self._token.check()
                waited += 1
                continue
            self._meter.add(reply)
            return reply


def _seen(insets: Sequence[Inset]) -> list[dict[str, Any]]:
    """The owner's pictures as Claude sees them, each with its name in front."""
    blocks = []
    for number, inset in enumerate(insets, start=1):
        blocks += [said(f"picture-{number}:"), shown(inset.to_see())]
    return blocks
