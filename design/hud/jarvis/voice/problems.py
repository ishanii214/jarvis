"""What the owner reads when ElevenLabs doesn't do what Jarvis needs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from jarvis.voice.elevenlabs import ServiceProblem

OPEN_PANEL = "voice_panel"
ACCOUNT_PAGE = "https://elevenlabs.io/app"
PAGES = {
    "key": "https://elevenlabs.io/app/developers/api-keys",
    "library": "https://elevenlabs.io/app/voice-library",
}

# With one of these, ElevenLabs can neither speak nor listen.
CONCERNS_BOTH = {"offline", "bad_key", "no_credit"}
# These go away by themselves.
PASSING = {
    "offline": "can't be reached",
    "timeout": "is answering too slowly",
    "busy": "is getting too many requests from your account",
    "server": "has a problem on its side",
}
PASSING_TEXT = "ElevenLabs {trouble}, so Jarvis {instead} for now. It tries again by itself."
TEXTS = {
    "bad_key": (
        "ElevenLabs no longer accepts your key, so Jarvis {instead}. Create a new key and paste it in the voice panel."
    ),
    "no_permission": (
        "Your ElevenLabs key isn't allowed to {what}, so Jarvis {instead}. Allow it on the ElevenLabs key page and "
        "start Jarvis again, or paste another key in the voice panel."
    ),
    "no_credit": (
        "Your ElevenLabs account has no credit left, or its plan doesn't include this, so Jarvis {instead}. Check your "
        "plan on the ElevenLabs site. Jarvis tries again every hour."
    ),
    "bad_answer": "Jarvis can't use what ElevenLabs sends back, so it {instead} until the next start.",
    "no_voice": (
        "Your ElevenLabs account has no voice that Jarvis can use, so Jarvis {instead}. Add one from the voice "
        "library, then open the voice panel."
    ),
}
REFUSED = "ElevenLabs turned Jarvis's request down, so Jarvis {instead} until the next start."
VOICE_REFUSED = "ElevenLabs doesn't let Jarvis use this voice. Choose another one."
ELEVENLABS_SAYS = " ElevenLabs says: {words}"

NO_MODEL = (
    "ElevenLabs doesn't offer your account the model {model}, so it uses its standard one. "
    r"You can change voice_model in data\settings.json."
)
NEW_VOICE = "ElevenLabs no longer lets Jarvis use the voice {old}, so Jarvis has picked {new}."

WHAT = {"speak": "turn text into speech", "hear": "turn speech into text", "voices": "read your voices"}
BUILT_IN_VOICE = "speaks with its built-in voice"
INSTEAD = {"speak": BUILT_IN_VOICE, "hear": "listens on this PC", "voices": BUILT_IN_VOICE}
INSTEAD_OF_BOTH = "speaks and listens without it"
# What is built in knows no Hindi.
ENGLISH_ONLY = " and in English only"

BUTTONS = {
    "bad_key": ("Open the voice panel", OPEN_PANEL, ""),
    "no_permission": ("Open the voice panel", OPEN_PANEL, ""),
    "no_credit": ("Open ElevenLabs", "", ACCOUNT_PAGE),
    "no_voice": ("Open the voice library", "", PAGES["library"]),
}


@dataclass(frozen=True)
class Advice:
    """A text for the owner, and the button below it, which makes Jarvis do something or opens a link."""

    text: str
    label: str = ""
    action: str = ""
    link: str = ""


def advice_for(problem: ServiceProblem, loses_hindi: bool = False) -> Advice:
    """Says what is wrong, and what Jarvis does instead. loses_hindi: with ElevenLabs the owner can talk in Hindi too."""
    instead = INSTEAD_OF_BOTH if problem.reason in CONCERNS_BOTH else INSTEAD[problem.use]
    if loses_hindi:
        instead += ENGLISH_ONLY
    if problem.reason in PASSING:
        return Advice(PASSING_TEXT.format(trouble=PASSING[problem.reason], instead=instead))
    if problem.reason in TEXTS:
        text = TEXTS[problem.reason].format(what=WHAT[problem.use], instead=instead)
        return Advice(text, *BUTTONS.get(problem.reason, ()))
    return Advice(REFUSED.format(instead=instead) + _says(problem))


def about_sample(problem: ServiceProblem, loses_hindi: bool = False) -> str:
    """What the panel says about a voice that couldn't be heard."""
    if problem.reason in ("voice_gone", "refused"):
        return VOICE_REFUSED + _says(problem)
    return advice_for(problem, loses_hindi).text


def about_model(model: str) -> Advice:
    return Advice(NO_MODEL.format(model=model))


def about_new_voice(old: str, new: str) -> Advice:
    return Advice(NEW_VOICE.format(old=old, new=new), "Choose a voice", OPEN_PANEL)


def _says(problem: ServiceProblem) -> str:
    return ELEVENLABS_SAYS.format(words=problem.words) if problem.words else ""
