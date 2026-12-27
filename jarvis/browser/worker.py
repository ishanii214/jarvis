"""Claude at work in Jarvis's own browser: the loop of the hands, with the browser's own prompt, tools and window."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from jarvis.browser.hand import PageHand
from jarvis.browser.prompts import WEB_PROMPT
from jarvis.browser.steps import WebSteps
from jarvis.browser.window import NoWindow
from jarvis.errors import ToolFailed
from jarvis.hands.worker import Worker

if TYPE_CHECKING:
    from jarvis.browser.browser import Browser
    from jarvis.browser.steps import Agreed
    from jarvis.hands.link import Hand
    from jarvis.hands.steps import Steps
    from jarvis.tools.registry import Services


class WebWorker(Worker):
    prompt = WEB_PROMPT
    name = "use_browser"

    def __init__(self, browser: Browser, **others: Any) -> None:
        super().__init__(start_hand=_no_other_hand, **others)
        self.browser = browser
        # Of the work that is going on. There is one at a time.
        self._agreed: Agreed | None = None

    def browse(
        self, address: str, task: str, services: Services, is_shown: bool = True, agreed: Agreed | None = None
    ) -> str:
        """Works on the task, beginning at this address or on the page that is open. Returns what came of it.

        agreed: a message that may go out without another question.
        """
        try:
            with self.browser.work(services.token):
                self._agreed = agreed
                if is_shown:
                    self.browser.window.show()
                return self.do(address, task, services)
        except NoWindow as problem:
            raise ToolFailed(str(problem)) from problem

    def _hand(self, services: Services) -> Hand:
        return PageHand(self.browser, services.token)

    def _steps(self, hand: Hand, services: Services, app: str, task: str) -> Steps:
        return WebSteps(hand, services, app, task, self._agreed)


def _no_other_hand() -> Hand:
    raise NotImplementedError
