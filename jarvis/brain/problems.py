"""What the owner reads when a call to Claude goes wrong."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from jarvis.lines import PROBLEMS, TROUBLE, Line
from jarvis.settings import Settings, model_name

if TYPE_CHECKING:
    from jarvis.brain.mind import CallFailed

CONSOLE = ("Open the Console", "https://platform.claude.com/")
BILLING = ("Open the billing page", "https://platform.claude.com/spending/billing")
STANDARD_MODEL = Settings().model

TEXTS = {
    "spend_limit": (
        "Your Anthropic account has reached its spending limit. Raise the limit on the billing page, or wait until it "
        "starts afresh."
    ),
    "on_hold": "Anthropic has put your account on hold. The Anthropic Console says what you can do.",
    "offline": "I can't reach Claude. Check the internet connection, then ask again.",
    "timeout": "Claude took too long to answer. Ask again, or ask for something smaller.",
    "bad_key": "Claude no longer accepts your key. Create a new one and paste it into the panel.",
    "no_credit": (
        "Your Anthropic account has no credit for Jarvis. Add some on the billing page, then ask again. If you pay for "
        "Claude Max, Ultra or Team, you can claim monthly API credit on claude.ai, in the settings under Billing."
    ),
    "forbidden": (
        "Your Anthropic account isn't allowed to use this model. Check in the Anthropic Console which workspace the key "
        "belongs to."
    ),
    "no_model": "Claude no longer offers {model}. Choose another model.",
    "too_big": (
        "That was too much for Claude to take in at once, so I've started a new conversation. Ask again with less in "
        "one go."
    ),
    "first_bad_request": (
        "Claude turned that request down, most likely because your Anthropic account has no credit yet. Add some on the "
        "billing page, then ask again. If it has credit, check two more things: the account has to let Anthropic keep "
        rf"requests for 30 days, and the model in data\settings.json has to be {STANDARD_MODEL}."
    ),
    "bad_request": (
        "Claude couldn't carry on with this conversation, so I've started a new one. Please ask again."
    ),
    "rate_limit": "Claude is getting too many requests from your account. Wait a minute, then ask again.",
    "overloaded": "Claude is very busy right now. Wait a minute, then ask again.",
    "server": "Claude had a problem on its side. Ask again in a moment.",
    "cut_off": "The connection to Claude broke off in the middle of the reply. Ask again.",
    "bad_reply": "Claude sent something Jarvis couldn't read. Ask again.",
    "refused": (
        "Claude's safety check stopped that reply, so I've left it out. Nothing is broken. Try asking in another way, "
        "or ask for something else."
    ),
    "refused_again": (
        "Claude's safety check keeps stopping this conversation, so I've started a new one. Please ask again."
    ),
    "too_long": (
        "That reply reached the length limit and was cut off. Ask me to carry on, or to keep it shorter."
    ),
    "context_full": "This conversation has become too long, so I've started a new one. Please ask again.",
    "pause_limit": "The web search went on too long, so I stopped it. Ask again with a narrower question.",
    "ended_early": "The reply ended before it was finished. Ask again.",
    "internal": (
        "Something went wrong inside Jarvis. Ask again. If it keeps happening, the details are in the folder "
        r"data\logs."
    ),
}
BUTTONS = {
    "spend_limit": BILLING,
    "on_hold": CONSOLE,
    "no_credit": BILLING,
    "forbidden": CONSOLE,
    "first_bad_request": BILLING,
}
# Buttons that open something in Jarvis's own window.
ACTIONS = {"no_model": ("Choose a model", "model_panel")}
# The same history would be turned down again.
ENDS_CONVERSATION = {"first_bad_request", "bad_request", "too_big", "refused_again", "context_full"}


@dataclass(frozen=True)
class Problem:
    code: str
    text: str
    link: str = ""
    link_label: str = ""
    new_conversation: bool = False
    action: str = ""

    @property
    def spoken(self) -> Line:
        """The first sentence. What follows is advice, which is better read."""
        first = self.text.partition(". ")[0].removesuffix(".")
        return Line(f"{first}.", PROBLEMS[self.code], TROUBLE)


def problem(code: str, model: str = "") -> Problem:
    label, link = BUTTONS.get(code, ("", ""))
    label, action = ACTIONS.get(code, (label, ""))
    text = TEXTS[code].replace("{model}", model_name(model))
    return Problem(code, text, link, label, code in ENDS_CONVERSATION, action)


def problem_from(failed: CallFailed, first_call: bool, model: str) -> Problem:
    """Finds the problem behind a failed call. first_call: this conversation has no reply yet."""
    code = "first_bad_request" if first_call and failed.code == "bad_request" else failed.code
    return problem(code, model)
