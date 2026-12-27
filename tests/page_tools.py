"""The page of the window in a headless Edge: with a stand-in for pywebview that only takes notes, or joined to a running App."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any

from devtools import HeadlessEdge, Page

METHODS = ("ready", "send_text", "stop", "stop_power", "answer_card", "set_mic", "set_voice", "new_conversation", "open_link", "open_key_page", "save_key",
           "open_voice_panel", "close_voice_panel", "use_built_in_voice", "open_voice_page", "save_voice_key", "choose_voice", "hear_voice")
# The three of F1, and what is left on this PC, whose screen is too low for the usual window.
SIZES = {"normal": (1106, 700), "small": (766, 520), "large": (1700, 950), "here": (1106, 608)}
STATES = {  # word, signal colour, speed, level ring (8.4)
    "starting": ("STARTING", "#4FD8FF", 1, "dark"), "no_key": ("NO KEY", "#FFB547", 0, "dark"), "idle": ("STANDING BY", "#4FD8FF", 1, "dark"),
    "listening": ("LISTENING", "#4FD8FF", 2, "level"), "thinking": ("THINKING", "#4FD8FF", 8, "chase"), "speaking": ("SPEAKING", "#4FD8FF", 2, "level"),
    "approval": ("NEEDS YOUR OK", "#FFB547", 0, "full"), "error": ("PROBLEM", "#FF8078", 0, "dark")}
QUIET = {"#4FD8FF": "#25607A", "#FFB547": "#7A5A26", "#FF8078": "#7D3F3C"}
HINTS = {"starting": "Getting ready. You can type already.", "no_key": "Jarvis needs your Claude key first.", "idle": 'Say "Hey Jarvis", or type below.',
         "listening": "Anything else? No need to say my name.", "thinking": "Working on it.",
         "speaking": 'Say "Hey Jarvis" or press Stop to interrupt.', "approval": "Say yes or no, or choose on the card.",
         "error": "See the message in the conversation."}
BRIDGE = """
(() => {
  window.taken = [];
  const api = {};
  for (const name of %s) {
    api[name] = (...given) => {
      window.taken.push({name, given: JSON.parse(JSON.stringify(given)), at: performance.now()});
      if (window.toPython) window.toPython(JSON.stringify([name, given]));
      return Promise.resolve(null);
    };
  }
  window.pywebview = {token: "test", platform: "edgechromium", api};
  window.dispatchEvent(new CustomEvent("pywebviewready"));
})()""" % json.dumps(METHODS)


def show(page: Page, folder: Path) -> None:
    """Loads the page as the window does. The bridge comes after it, as in pywebview."""
    from jarvis.ui.bridge import build_page
    file = folder / "page.html"
    file.write_text(build_page(), encoding="utf-8")
    seen = len(page.events)
    page.call("Page.navigate", url=file.as_uri())
    page.wait_event("Page.loadEventFired", after=seen)
    page.run(BRIDGE)
    page.wait('document.body.dataset.ready === "1"')


def send(page: Page, *events: dict[str, Any]) -> None:
    page.run(f"jarvis.receive({json.dumps(events)})")
    if [e["state"] for e in events if e["type"] == "state"][-1:] == ["idle"]:
        page.wait('document.body.dataset.state === "idle"', seconds=3)          # shown only when it lasts (8.4)
    page.run("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(1))))")


def state(name: str, hint: str | None = None) -> dict[str, Any]:
    return {"type": "state", "state": name, "word": STATES[name][0], "hint": HINTS[name] if hint is None else hint}


def taken(page: Page, name: str) -> list[list[Any]]:
    """What the page asked Python for."""
    return [t["given"] for t in page.run("window.taken") if t["name"] == name]


def card(number: str = "c1", *, click_only: bool = True, title: str = "Run this PowerShell script?", rows: list[list[str]] | None = None,
         blocks: list[dict[str, str]] | None = None, yes: str = "Yes, run it", remember: str = "", seconds: int = 120) -> dict[str, Any]:
    return {"type": "card", "id": number, "title": title, "click_only": click_only,
            "rows": [["Purpose", "Lists the biggest files."]] if rows is None else rows,
            "blocks": [{"label": "Script", "kind": "code", "text": "Get-Date"}] if blocks is None else blocks, "yes": yes, "remember_label": remember,
            "seconds": seconds}


def conversation() -> list[dict[str, Any]]:
    """A window in the middle of its work: something in every part of it, and words that are too long for a line."""
    from fake_claude import MARKDOWN
    path = "C:\\Users\\Ann\\Documents\\" + "a-very-long-folder-name-without-any-space" * 3 + "\\holiday.jpg"
    return [
        {"type": "mic", "state": "on"}, {"type": "voice", "on": True}, {"type": "can_stop", "on": True},
        {"type": "status", "time": "14:32", "battery": "82%, charging", "cpu": "12%", "memory": "6.1 of 7.7 GB", "cost": "under $0.01"},
        {"type": "notice", "id": "no_mic", "text": "Jarvis can't hear you, because Windows doesn't let apps use the microphone. Open Settings, Privacy and "
                                                   "security, Microphone, and switch on access for desktop apps.", "action": "mic", "action_label": "Try again",
         "link": ""},
        {"type": "reminder", "id": "r1", "text": "Call the dentist about the appointment on Thursday."},
        {"type": "user", "text": "How much battery do I have, and what is using the memory?", "spoken": True, "time": "14:31"},
        {"type": "reply_open", "time": "14:31"}, {"type": "reply_note", "text": "I'll check the battery first."},
        {"type": "reply_text", "text": MARKDOWN}, {"type": "reply_break"}, {"type": "reply_text", "text": f"It is in {path}."},
        {"type": "sources", "items": [{"title": "Train times", "url": "https://trains.example/leeds", "host": "trains.example"},
                                      {"title": "A title that goes on for a very long time, because some pages have titles like that",
                                       "url": "https://www.station.example/map", "host": "www.station.example"}]},
        {"type": "reply_close", "note": ""},
        {"type": "user", "text": path, "spoken": False, "time": "14:32"}, {"type": "reply_open", "time": "14:32"},
        {"type": "reply_text", "text": "Working on it."}, {"type": "reply_close", "note": "Stopped"},
        {"type": "problem", "text": "Your Anthropic account has no credit for Jarvis. Add some on the billing page, then ask again. If you pay for Claude Max, Ultra or "
                                    "Team, you can claim monthly API credit on claude.ai, in the settings under Billing.", "link_label": "Open the billing page",
         "link": "https://platform.claude.com/settings/billing"},
        *[{"type": "step", "id": f"s{n}", "label": label, "detail": detail, "status": status, "seconds": 1.2} for n, (label, detail, status) in enumerate([
            ("Checking the PC", "", "done"), ("Finding files", "*.jpg in Pictures", "failed"), ("Reading the clipboard", "", "declined"),
            ("Building a skill", "rename holiday photos by the date on which they were taken", "stopped"), ("Moving files", path, "not_run"),
            ("Searching the web", "trains to Leeds", "running"), ("Looking at the screen", "", "waiting")])],
        {"type": "agents", "skill": "rename holiday photos", "round": 2, "agents": [
            {"name": "Architect", "state": "done", "note": "Plan ready"}, {"name": "Coder", "state": "working", "note": "Writing the code"},
            {"name": "Tester", "state": "failed", "note": "Tests failed"}, {"name": "Executor", "state": "idle", "note": ""}]},
        {"type": "countdown", "text": "Shutting down", "seconds": 30, "at": ""},
        {"type": "next", "text": f"And then tell me which of these files is the biggest one:\n{path}"},
        {"type": "hint", "text": "Answer the card first: type yes or no, or press Esc for no."},
    ]


SCENES = [*STATES, "empty", "countdown", "planned", "scrolled up", "building", "card", "short card", "key panel"]


def scene(name: str) -> list[dict[str, Any]]:
    """What stands in the window for one picture. A build and a countdown have pictures of their own, because they don't go on at the same time."""
    if name == "empty":
        return []
    left_out = {"agents", "countdown"} - {{"building": "agents", "planned": "countdown"}.get(name, name)}
    events = [e for e in conversation() if e["type"] not in left_out]
    if name == "planned":
        events = [e | {"text": "Going to sleep", "at": "21:10"} if e["type"] == "countdown" else e for e in events]
        events.append({"type": "reminder", "id": "r2", "text": "Water the plants."})
    return [*events, state(name if name in STATES else {"building": "thinking", "key panel": "no_key", "card": "approval", "short card": "approval"}.get(name, "idle"))]


# The voice panel, with the longest names and texts that can come (H21 of docs/FEATURE-1-ELEVENLABS.md).
SCRIPT = "<img src=x onerror=alert(1)>"
VOICE_NAMES = ["W" * 40, SCRIPT, "Alexander the Great of the Western Isles", "Donau-Dampfschifffahrts-Gesellschaftsrat", "i" * 40, "Dr. Ada M. W. Q. Lovelace-Montgomery III",
               "\u0906\u0930\u094d\u0925\u0930 " * 6 + "\u0905\u092c\u0915\u0921", "\u202eretne sdrawkcab si eman siht fo flah en"]
ABOUT = "male, south african, a deep and calm voice for long stories, may stop on 31 December"
A_VOICE = {"type": "voice_panel", "open": True, "has_key": True, "message": "", "kind": "info", "voices": [], "chosen": ""}
VOICE_SCENES: dict[str, dict[str, Any] | None] = {
    "status line": None,
    "voice key": A_VOICE | {"has_key": False},
    "voice key refused": A_VOICE | {"has_key": False, "kind": "error", "message": "That key isn't allowed to read your voices. On the key page, allow text to speech, speech to text and "
                                                                                  "reading voices, then paste the key here again."},
    "eight voices": A_VOICE | {"voices": [{"id": f"v{n}", "name": name, "about": ABOUT} for n, name in enumerate(VOICE_NAMES)], "chosen": "v1", "kind": "error",
                               "message": "ElevenLabs doesn't let Jarvis use this voice. Choose another one. ElevenLabs says: " + "W" * 200},
    "no voices": A_VOICE | {"kind": "busy", "message": "Getting your voices..."},
}


def prepare_voice(page: Page, name: str) -> None:
    """One of the scenes above, over a conversation and a status line that is as full as it can be."""
    send(page, *[e for e in conversation() if e["type"] not in ("agents", "countdown")], state("idle"),
         {"type": "status", "time": "14:32", "battery": "82%, charging", "cpu": "100%", "memory": "6.1 of 7.7 GB", "cost": "under $0.01"},
         {"type": "voice_used", "text": f"Voice: {VOICE_NAMES[0]}", "can_open": True})
    if event := VOICE_SCENES[name]:
        send(page, event)
    settle(page, 0.4)


KEY_PANEL = {"type": "key_panel", "open": True, "kind": "error",
             "message": "That isn't a whole Claude key. It starts with sk-ant- and is about 100 characters long. The key page shows a key only once, so if you can't "
                        "see yours any more, create a new one there and paste it here."}


def prepare(page: Page, name: str) -> None:
    """Brings the window into one of the scenes."""
    send(page, *scene(name))
    if name in ("listening", "speaking"):
        send(page, {"type": "level", "value": 20 if name == "listening" else 7})
    if name == "scrolled up":
        page.run('document.getElementById("log").scrollTop = 40')
        settle(page)
        send(page, {"type": "reply_open", "time": "14:33"}, {"type": "reply_text", "text": "New words at the end."}, {"type": "reply_close", "note": ""})
    if name == "card":
        send(page, long_card())
    if name == "short card":
        send(page, card(title="Read what you last copied?", click_only=False, rows=[["What happens", "The copied text is sent to Anthropic."]], blocks=[],
                        yes="Yes, read it", remember="Yes, until Jarvis closes"))
    if name == "key panel":
        send(page, KEY_PANEL)
    settle(page, 0.4)


def long_card() -> dict[str, Any]:
    """The card of the workshop, with everything a card can hold."""
    code = "\n".join(["import shutil", "", "def run(folder: str) -> str:", "    # " + "a long line that has to wrap " * 12]
                     + [f"    step_{n} = folder + '{n}'" for n in range(60)] + ["    return 'done'"])
    return card(title="The skill has changed. Run the new version?", rows=[
        ["Skill", "rename holiday photos: Renames the photos in a folder by the date on which they were taken."],
        ["Planned files", "Renames the .jpg files in C:\\Users\\Ann\\Pictures\\" + "Holiday" * 12], ["Planned network use", "None"], ["Planned apps", "None"],
        ["What happens", "If you say yes, Jarvis runs the tests. If they pass, it runs the skill once with the inputs below and saves it."],
        ["Warning", "This is new code. It can do anything you can do on this PC."], ["Round", "2 of 4"]],
        blocks=[{"label": "What changed", "kind": "diff", "text": "skill.py\n import shutil\n-old = 1\n+new = 2\n…\n     return 'done'\n+\n+# the end"},
                {"label": "Plan", "kind": "text", "text": "Read the date from each photo and rename the file."},
                {"label": "Inputs for this run", "kind": "text", "text": "folder = C:\\Users\\Ann\\Pictures\\Holiday"},
                {"label": "Code (skill.py)", "kind": "code", "text": code}, {"label": "Tests (test_skill.py)", "kind": "code", "text": code}],
        yes="Yes, test and run it", seconds=600)


class LivePage:
    """The page and an App, joined by the real PageSender and PageApi before the app starts (2.5). Only pywebview itself is missing."""

    def __init__(self, page: Page, jarvis: Any, folder: Path) -> None:
        from jarvis.ui.bridge import PageApi, PageSender, make_post
        self.page, self.jarvis = page, jarvis
        self.sender = PageSender(self._run_js)
        self.api = PageApi(make_post(jarvis.app, self.sender))
        self.scripts: list[str] = []
        self._using, self._closed = threading.Lock(), False
        page.call("Runtime.addBinding", name="toPython")
        page.on_binding = self._from_page
        jarvis.app.bus.subscribe(self.sender.push)
        jarvis.app.start()
        show(page, folder)

    def _run_js(self, script: str) -> Any:
        with self._using:
            if self._closed:
                return None
            self.scripts.append(script)
            return self.page.run(script)

    def _from_page(self, payload: str) -> None:
        name, given = json.loads(payload)
        threading.Thread(target=getattr(self.api, name), args=given, daemon=True).start()

    def close(self) -> None:
        """Afterwards nobody uses the page any more, so it can go. The app may still be in the middle of something."""
        self.sender.stop()
        with self._using:
            self._closed = True


def settle(page: Page, seconds: float = 0.12) -> None:
    """For things the page draws a moment later, such as a stretch that is drawn at most ten times a second."""
    time.sleep(seconds)
    page.run("new Promise(done => requestAnimationFrame(() => done(1)))")


def new_page(edge: HeadlessEdge, size: str = "normal") -> Page:
    return edge.open(*SIZES[size])
