"""The web app in a headless Edge, for its tests: a page that makes no sound and asks nobody outside this PC."""
from __future__ import annotations

import json
import time
from typing import Any

from app_server import CLAUDE_KEY, ELEVEN_KEY, FOLDER, AppServer
from devtools import HeadlessEdge, Tab

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.1 Mobile/15E148 Safari/604.1"
ANDROID = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Mobile Safari/537.36"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.1 Safari/605.1.15"

# The voices and the recognition of the browser are played here. The real ones would be heard in the room, and what is said
# would go to the maker of the browser. window.said is what was read aloud, window.hears what the recognition will understand.
PLAYED = """(() => {
  const given = GIVEN;
  window.said = [];
  window.hears = given.hears;
  window.recognitions = [];
  const voices = [["Samantha", "en-US"], ["Daniel", "en-GB"], ["Karen", "en-AU"], ["Lekha", "hi-IN"]]
    .filter(([, lang]) => given.voices.includes(lang)).map(([name, lang]) => ({name, lang, voiceURI: name, localService: true, default: false}));
  const queue = [];
  let timer = 0;
  const next = () => {
    if (timer || !queue.length) return;
    speech.speaking = true;
    timer = setTimeout(() => { timer = 0; const done = queue.shift(); speech.speaking = queue.length > 0; done.onend?.(); next(); }, given.speaks);
  };
  const speech = {
    speaking: false, pending: false, paused: false, onvoiceschanged: null, getVoices: () => voices,
    speak(one) { if (one.text) said.push({text: one.text, lang: one.lang, voice: one.voice?.name ?? null}); queue.push(one); next(); },
    cancel() { clearTimeout(timer); timer = 0; speech.speaking = false; for (const one of queue.splice(0)) one.onerror?.({error: "canceled"}); },
    pause() {}, resume() {},
  };
  Object.defineProperty(window, "speechSynthesis", {get: () => speech, configurable: true});
  window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
  class Recognition {
    constructor() { recognitions.push(this); }
    start() {
      const plan = hears.length > 1 ? hears.shift() : hears[0];
      const later = (time, act) => setTimeout(() => { if (!this.isOver) act(); }, time);
      this.state = "running";
      if (/^(not-allowed|service-not-allowed|network)$/.test(plan)) return later(20, () => { this.onerror?.({error: plan}); this.end(); });
      later(30, () => this.onaudiostart?.());
      if (plan === "deaf") return;
      if (plan === "") return later(300, () => { this.onerror?.({error: "no-speech"}); this.end(); });
      const tell = (text, isFinal) => this.onresult?.({resultIndex: 0, results: [Object.assign([{transcript: text, confidence: .9}], {isFinal})]});
      later(80, () => { this.onspeechstart?.(); tell(plan.slice(0, Math.ceil(plan.length / 2)), false); });
      later(250, () => tell(plan, true));
      if (!given.staysOpen) later(320, () => this.end());
      this.finish = () => { tell(plan, true); this.end(); };
    }
    stop() { this.state = "stopped"; setTimeout(() => { if (!this.isOver) (this.finish ?? this.end).call(this); }, 20); }
    abort() { this.state = "aborted"; this.end(); }
    end() { if (this.isOver) return; this.isOver = true; setTimeout(() => this.onend?.(), 1); }
  }
  for (const name of ["SpeechRecognition", "webkitSpeechRecognition"]) {
    Object.defineProperty(window, name, {value: given.hears.length ? Recognition : undefined, configurable: true});
  }
  if (given.isInstalled) Object.defineProperty(navigator, "standalone", {get: () => true});
  Object.defineProperty(navigator, "vibrate", {value: () => true, configurable: true});
  // Only the real browser of an iPhone knows that it can't offer to install a page.
  if (/iPhone/.test(navigator.userAgent)) addEventListener("beforeinstallprompt", event => event.stopImmediatePropagation(), true);
  Object.defineProperty(navigator, "language", {get: () => given.language});
  Object.defineProperty(navigator, "languages", {get: () => [given.language]});
  // An address that opens another program would ask the owner of this PC.
  window.left = [];
  document.addEventListener("click", event => {
    const link = event.target.closest?.("a[href]");
    if (!link) return;
    left.push(link.href);
    event.preventDefault();
  });
})()"""


READY = "document.readyState === 'complete' && Boolean(document.body?.dataset.state) && document.body.dataset.state !== 'starting' && location.pathname.endsWith('/')"


def open_app(edge: HeadlessEdge, server: AppServer, width: int = 390, height: int = 844, *, agent: str = IPHONE, settings: dict[str, Any] | None = None,
             has_key: bool = True, has_eleven: bool = False, hears: tuple[str, ...] = ("What time is it?",), voices: str = "en-US en-GB hi-IN", speaks: int = 40,
             stays_open: bool = False, is_installed: bool = True, language: str = "en-GB", touch: bool = True, looks: bool = False,
             kept: dict[str, Any] | None = None) -> Tab:
    """A page of its own with the app in it, which is ready to use. hears: () is a browser without a recognition.
    kept: what the app finds on the device besides its settings.
    looks: with everything that turns, and as sharp as on a phone. This PC has to draw all of it by itself, so it's only for pictures."""
    page = edge.open(width, height)
    given = {"hears": list(hears), "voices": voices.split(), "speaks": speaks, "staysOpen": stays_open, "isInstalled": is_installed, "language": language}
    page.call("Page.addScriptToEvaluateOnNewDocument", source=PLAYED.replace("GIVEN", json.dumps(given), 1))
    turn(page, width, height, touch, looks)
    if not looks:
        page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    if agent:
        page.call("Emulation.setUserAgentOverride", userAgent=agent)
    page.call("Emulation.setTouchEmulationEnabled", enabled=touch, maxTouchPoints=5 if touch else 1)
    chosen = {**({"claudeKey": CLAUDE_KEY} if has_key else {}), **({"elevenKey": ELEVEN_KEY, "elevenVoice": {"id": "voice000000000000007", "name": "Colin"}} if has_eleven else {}),
              **(settings or {})}
    kept = {**(kept or {}), **({"settings": chosen} if chosen else {})}
    if kept:
        # What the app keeps is written from a small page of the same address, so that the app has to start only once.
        page.call("Page.navigate", url=f"{server.origin}{FOLDER}manifest.webmanifest")
        page.wait("location.pathname.endsWith('.webmanifest') && document.readyState === 'complete'")
        page.run("""async (folder, given) => { const store = await import(`${folder}js/store.js`);
                    for (const [name, value] of Object.entries(given)) await store.write(name, value); }""", FOLDER, kept)
    page.call("Page.navigate", url=server.address)
    page.wait(READY)
    assert page.run("speechSynthesis.getVoices().length") == len(voices.split()), "the voices of this PC must not be used"
    return page


def turn(page: Tab, width: int, height: int, touch: bool = True, looks: bool = True) -> None:
    """Gives the page another size, as when a phone is turned or its keyboard comes up."""
    page.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=2 if touch and looks else 1, mobile=touch)


def reload(page: Tab) -> None:
    page.run("window.isOld = true")
    page.call("Page.reload")
    page.wait(f"!window.isOld && {READY}")


def say(page: Tab, text: str) -> None:
    """Types something and sends it."""
    page.run("document.querySelector('#say').focus()")
    page.type(text)
    page.key("Enter")


def idle(page: Tab, seconds: float = 30) -> None:
    page.wait("['idle', 'no_key', 'offline'].includes(document.body.dataset.state)", seconds=seconds)


def talk(page: Tab) -> str:
    """What stands in the conversation, as it is read."""
    return page.run("document.querySelector('#log').innerText")


def place_of(page: Tab, selector: str) -> tuple[float, float]:
    x, y = page.run("""s => { const e = document.querySelector(s); e.scrollIntoView({block: "nearest"}); const r = e.getBoundingClientRect();
                       return [r.left + r.width / 2, r.top + r.height / 2]; }""", selector)
    return x, y


def touch(page: Tab, selector: str, seconds: float = 0.05, while_down: Any = None) -> None:
    """A finger on an element, for as long as that."""
    x, y = place_of(page, selector)
    down = {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]}
    if seconds < 0.1 and not while_down:
        # If it waited for the browser in between, a busy PC would make a long touch of it, and that is no click.
        page.send("Input.dispatchTouchEvent", **down)
        page.call("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
        return
    page.call("Input.dispatchTouchEvent", **down)
    if while_down:
        while_down()
    time.sleep(seconds)
    page.call("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])


def press_button(page: Tab, name: str, where: str = "body") -> None:
    """The button or the link with this name, pressed as a person would: it has to be there and in reach."""
    found = page.run("""(name, where) => {
        const all = [...document.querySelectorAll(`${where} :is(button, a, summary, label)`)].filter(e => e.offsetParent !== null);
        const one = all.find(e => (e.getAttribute("aria-label") ?? e.textContent).trim() === name);
        document.querySelectorAll("[data-pressed]").forEach(e => delete e.dataset.pressed);
        if (one) one.dataset.pressed = "yes";
        return one ? "" : all.map(e => (e.getAttribute("aria-label") ?? e.textContent).trim()).join(" | ");
    }""", name, where)
    assert not found, f"no {name!r}, only: {found}"
    page.click("[data-pressed]")


def words_of(server: AppServer, number: int = -1) -> tuple[str, str]:
    """The context block and the words of the owner's latest message in a request to Claude."""
    messages = server.claude.requests[number]["body"]["messages"]
    content = next(m["content"] for m in reversed(messages) if m["role"] == "user" and m["content"][0].get("type") == "text")
    return content[0]["text"], content[-1]["text"]
