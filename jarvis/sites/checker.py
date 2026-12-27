"""Goes through a finished site in the hidden browser like a visitor: the ways that the plan names, every button once,
and every page on a large screen and on a phone. What goes wrong is told by the part to which it belongs."""

from __future__ import annotations

import re
import shlex
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

from jarvis import log
from jarvis.sites import assemble, guard
from jarvis.sites.assemble import SHARED
from jarvis.sites.draft import DATA, SCRIPT, Draft
from jarvis.sites.edge import BrowserGone, PageError
from jarvis.sites.plan import EVERYWHERE, STEP
from jarvis.sites.ruler import measured

if TYPE_CHECKING:
    from jarvis.sites.edge import Browser

LARGE, PHONE = "large screen", "phone"
SIZES = {LARGE: (1280, 800), PHONE: (390, 844)}
SCALES = {LARGE: 0.5, PHONE: 0.75}
MOST_BUTTONS = 26
MOST_ERRORS = 12
WAYS, BUTTONS, LOOKS = "ways", "buttons", "looks"
EVERYTHING = (WAYS, BUTTONS, LOOKS)


@dataclass(frozen=True)
class Problem:
    """part: whose it is, or "" when nobody knows. page and size: where it was seen."""

    text: str
    part: str = ""
    page: str = ""
    size: str = ""

    def told(self) -> str:
        where = " on a ".join(place for place in (self.page and f"page {self.page}", self.size) if place)
        return f"{self.text}{f' ({where})' if where else ''}"


@dataclass(frozen=True)
class Shot:
    """page: whose reviewer should see it."""

    page: str
    size: str
    jpeg: bytes


@dataclass
class Report:
    """missing: the keys of pictures that the page asks for and that aren't there. measures: of each page on a large
    screen."""

    problems: list[Problem] = field(default_factory=list)
    missing: set[str] = field(default_factory=set)
    shots: list[Shot] = field(default_factory=list)
    ways: dict[str, bool] = field(default_factory=dict)
    measures: dict[str, str] = field(default_factory=dict)

    def of(self, parts: set[str]) -> list[Problem]:
        return [problem for problem in self.problems if problem.part in parts]


class Checker:
    """address: that of the site in the preview. on_page: runs when everything about a page is known."""

    def __init__(
        self, browser: Browser, address: str, draft: Draft, on_page: Callable[[str, Report], None] = lambda *_: None
    ) -> None:
        self._browser = browser
        self._address = f"{address}?plain"
        self._draft = draft
        self._on_page = on_page
        self._texts = {name: str(text) for name, text in draft.files().items() if name in (DATA, SCRIPT)}
        self._seen_events = 0
        self._page = self._size = ""
        self._pages: set[str] | None = None
        self._has_shots = True
        self._shown: set[tuple[str, str]] = set()
        # What the site keeps in the browser of somebody who has used it.
        self._kept = "[]"
        self._visited: set[str] = set()
        self.report = Report()

    def run(self, what: tuple[str, ...] = EVERYTHING, pages: set[str] | None = None, with_shots: bool = True) -> Report:
        """what: which rounds. pages: only look at these, or at all."""
        self._pages, self._has_shots = pages, with_shots
        steps = {WAYS: self._go_ways, BUTTONS: self._press, LOOKS: self._look}
        times = {}
        # What an earlier check with the same browser has seen is over.
        self._seen_events = len(self._browser.events)
        self.report.problems += loose_ends(self._draft)
        try:
            if not self._scripts_can_be_read():
                return self.report
            for name in what:
                began = time.monotonic()
                steps[name]()
                times[name] = round(time.monotonic() - began, 1)
        except (BrowserGone, PageError) as failed:
            log.event("site-check", failed=type(failed).__name__)
        log.event("site-check", problems=len(self.report.problems), shots=len(self.report.shots), **times)
        return self.report

    def _add(self, text: str, part: str = "") -> None:
        problem = Problem(" ".join(text.split())[:400], part, self._page, self._size)
        if all((other.text, other.part) != (problem.text, problem.part) for other in self.report.problems):
            self.report.problems.append(problem)

    # ---- errors in the scripts ----

    def _scripts_can_be_read(self) -> bool:
        """One mistake in the writing of a script would stop all the others in the same file."""
        jobs = {job.id for job in self._draft.plan.data_jobs}
        is_fine = True
        for id_, piece in self._draft.pieces.items():
            if not piece.js:
                continue
            block = assemble.data_block if id_ in jobs else assemble.script_block
            result = self._browser.call(
                "Runtime.compileScript", expression=block(id_, piece.js), sourceURL=f"{id_}.js", persistScript=False
            )
            if "exceptionDetails" in result:
                details = result["exceptionDetails"]
                about = details.get("exception", {}).get("description") or details.get("text", "")
                # The first two lines are those that Jarvis puts around it.
                line = max(details.get("lineNumber", 0) - 1, 1)
                self._add(f"The script can't be read: {about.splitlines()[0]} (line {line} of the script)", id_)
                is_fine = False
        return is_fine

    def _take_errors(self) -> None:
        """What the page has complained about since the last time."""
        events = self._browser.events[self._seen_events :]
        self._seen_events += len(events)
        for event in events:
            about = event.get("params", {})
            if event["method"] == "Runtime.exceptionThrown":
                self._add_exception(about["exceptionDetails"])
            elif event["method"] == "Runtime.consoleAPICalled" and about.get("type") in ("error", "assert"):
                told = " ".join(str(arg.get("description") or arg.get("value", "")) for arg in about.get("args", []))
                self._add_error(told, about.get("stackTrace", {}).get("callFrames", []))
            elif event["method"] == "Log.entryAdded" and about["entry"].get("level") == "error":
                entry = about["entry"]
                folder, _, file = entry.get("url", "").partition("?")[0].rpartition("/")
                if folder.endswith("/images") and file.endswith(".jpg"):
                    self.report.missing.add(unquote(file.removesuffix(".jpg")))
                elif file != "favicon.ico":
                    self._add(f"{entry.get('text', '')[:200]} ({file})")

    def _add_exception(self, details: dict[str, Any]) -> None:
        told = details.get("exception", {}).get("description") or details.get("text", "")
        frames = details.get("stackTrace", {}).get("callFrames", [])
        self._add_error(told, frames or [{"url": details.get("url", ""), "lineNumber": details.get("lineNumber", 0)}])

    def _add_error(self, told: str, frames: list[dict[str, Any]]) -> None:
        if len([problem for problem in self.report.problems if problem.text.startswith("Error")]) >= MOST_ERRORS:
            return
        first = told.splitlines()[0][:240] if told else "Something failed"
        for frame in frames:
            name = f"js/{frame.get('url', '').partition('?')[0].rpartition('/')[2]}"
            if name in self._texts:
                line = frame.get("lineNumber", 0) + 1
                code = self._texts[name].split("\n")[line - 1 : line]
                shown = code[0].strip()[:160] if code else ""
                part = assemble.part_at(self._texts[name], line)
                return self._add(f"Error in the script: {first}{f' at: {shown}' if shown else ''}", part)
        self._add(f"Error in the script: {first}", SHARED if SHARED in self._draft.pieces else "")

    # ---- loading it ----

    def _open(self, size: str, kept: str = "[]") -> None:
        """Loads the site in this size, as somebody in whose browser it has kept this."""
        self._size, self._page = size, ""
        browser = self._browser
        browser.resize(*SIZES[size], is_phone=size == PHONE)
        browser.call(
            "Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}]
        )
        origin = "/".join(self._address.split("/")[:3])
        browser.call("Storage.clearDataForOrigin", origin=origin, storageTypes="local_storage")
        browser.go("about:blank")
        browser.go(f"{self._address}#/")
        if kept != "[]":
            browser.run("kept => JSON.parse(kept).forEach((entry) => localStorage.setItem(...entry))", kept)
            browser.reload()
        browser.run((Path(__file__).parent / "check.js").read_text(encoding="utf-8"))
        browser.run("jarvisCheck.settle()")
        self._take_errors()

    def _show(self, address: str) -> None:
        self._browser.run("a => { if (location.hash !== a) location.hash = a; scrollTo(0, 0); }", address)
        self._browser.run("new Promise((done) => setTimeout(done, 60)).then(jarvisCheck.settle)")

    def _shoot(self, name: str, page: str, whole: bool = True) -> None:
        """One picture of each page and each dialog in each size, for the reviewer of this page."""
        wanted = self._pages is None or page in self._pages
        if self._has_shots and wanted and (name, self._size) not in self._shown:
            self._shown.add((name, self._size))
            picture = self._browser.picture(SCALES[self._size], whole=whole)
            self.report.shots.append(Shot(page, self._size, picture))

    # ---- the ways through it ----

    def _go_ways(self) -> None:
        """All of them on a large screen, and the first one on a phone too."""
        ways = [(LARGE, *way) for way in self._draft.plan.tries]
        for size, name, steps in [*ways, *((PHONE, *way[1:]) for way in ways[:1])]:
            self._open(size)
            failed = self._go(steps)
            self.report.ways[name] = self.report.ways.get(name, True) and not failed
            if failed:
                text, part = failed
                self._add(f'The way "{name}" ({steps}) doesn\'t work. {text}', part)
            self._take_errors()
            self._kept = max(self._kept, self._browser.run("JSON.stringify(Object.entries(localStorage))"), key=len)

    def _arrive(self) -> None:
        """Takes a picture when the way has come to a page or has opened a dialog, with what the visitor has done so
        far."""
        now = self._browser.run("jarvisCheck.now()")
        plan = self._draft.plan
        self._page = now["page"]
        self._visited.add(now["page"])
        if not self._has_shots:
            return
        dialog = next((part for part in plan.parts if now["dialog"] and now["dialog"] in (part.id, part.anchor)), None)
        if dialog:
            if (dialog.id, self._size) not in self._shown:
                self._browser.run("new Promise((done) => setTimeout(done, 350)).then(jarvisCheck.settle)")
            page = plan.pages[0].name if dialog.page == EVERYWHERE else dialog.page
            self._shoot(dialog.id, page, whole=False)
        elif not now["dialog"] and now["page"] and (now["page"], self._size) not in self._shown:
            self._browser.run("jarvisCheck.settle()")
            self._shoot(now["page"], now["page"])

    def _go(self, steps: str) -> tuple[str, str] | None:
        """Goes one way, and returns what stopped it and in which part."""
        browser = self._browser
        last = ""
        for step in steps.split(";"):
            found = STEP.match(step)
            if not found:
                continue
            verb, words = found[1].lower(), _words(found[2])
            if not words:
                continue
            if verb == "open":
                self._show(f"#{words[0].lstrip('#')}")
                self._arrive()
                continue
            if verb == "see":
                if not browser.until(f"jarvisCheck.sees({_js(words[0])})", 2.5):
                    return f'"{words[0]}" isn\'t to be seen after the step before.', last
                continue
            if verb == "choose":
                place = browser.run("(a, b) => jarvisCheck.choose(a, b)", words[0], words[-1])
            else:
                place = browser.run("(a, b) => jarvisCheck.find(a, b)", verb, words[0])
            if place.get("missing"):
                return f"{place['missing']}.", last or place.get("part", "")
            last = place["part"] or last
            if place.get("covered"):
                return f'"{words[0]}" is covered by {place["covered"]}, so nobody can click it.', last
            if verb == "type":
                browser.type(words[-1])
                if len(words) > 2 or "enter" in found[2].lower().split('"')[-1]:
                    browser.press("Enter")
            elif "x" in place:
                browser.click(place["x"], place["y"])
            browser.run("new Promise((done) => setTimeout(done, 150))")
            self._arrive()
        return None

    # ---- every button ----

    def _press(self) -> None:
        self._open(LARGE, self._kept)
        for name, address in self._addresses().items():
            if self._pages is None or name in self._pages:
                self._page = name
                self._show(address)
                for found in self._browser.run("n => jarvisCheck.press(n)", MOST_BUTTONS, seconds=40):
                    self._add(found["text"], found["part"])
                self._take_errors()

    # ---- every page ----

    def _addresses(self) -> dict[str, str]:
        """An address for each page. Those with a part that varies are found in the links of the other pages."""
        found: dict[str, str] = self._browser.run("jarvisCheck.addresses()")
        for page in self._draft.plan.pages:
            if len(found) >= len(self._draft.plan.pages):
                break
            if page.name in found:
                self._show(found[page.name])
                found = self._browser.run("jarvisCheck.addresses()") | found
        return {page.name: found[page.name] for page in self._draft.plan.pages if page.name in found}

    def _look(self) -> None:
        self._open(LARGE, self._kept)
        addresses = self._addresses()
        for page in self._draft.plan.pages:
            if page.name not in addresses and page.name not in self._visited:
                self._page = page.name
                self._add(f"No link leads to the page {page.name} ({page.path})")
        for name, address in addresses.items():
            if self._pages is not None and name not in self._pages:
                continue
            for size in SIZES:
                self._size, self._page = size, name
                self._browser.resize(*SIZES[size], is_phone=size == PHONE)
                self._show(address)
                for found in self._browser.run("p => jarvisCheck.inspect(p)", size == PHONE):
                    self._add(found["text"], found["part"])
                self._take_errors()
                self._shoot(name, name)
                if self._has_shots and size == LARGE:
                    self.report.measures[name] = measured(self._browser)
            self._on_page(name, self.report)


def loose_ends(draft: Draft) -> list[Problem]:
    """What can be seen in the code alone."""
    base = str(draft.files()["css/base.css"])
    return [Problem(text, part) for part, text in guard.loose_ends(draft.look, base, draft.pieces)]


def _words(text: str) -> list[str]:
    """The quoted words of a step."""
    quoted = re.findall(r'"([^"]*)"|“([^”]*)”', text)
    if quoted:
        return [one or other for one, other in quoted]
    try:
        return shlex.split(text)[:2]
    except ValueError:
        return [text.strip()] if text.strip() else []


def _js(text: str) -> str:
    import json

    return json.dumps(text)
