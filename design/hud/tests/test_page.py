"""How the page looks and what gets into it: sections 8.1 to 8.7, checks F1 to F5, F10 and F11, in a headless Edge."""
from __future__ import annotations

import http.server
import json
import re
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from devtools import HeadlessEdge, Page, ScriptError
from fake_claude import MARKDOWN
from helpers import PROGRAM, wait_until
from jarvis.ui.bridge import PARTS
import desk_data
from page_tools import DESK_SCENES, KEY_PANEL, SCENES, SIZES, STATES, conversation, hold, long_card, new_page, prepare, send, settle, show, state, taken

pytestmark = pytest.mark.window


@pytest.fixture
def page(edge: HeadlessEdge, tmp_path: Path) -> Iterator[Page]:
    made = new_page(edge)
    show(made, tmp_path)
    yield made
    errors = made.errors()
    made.close()
    assert errors == []


# ---------------------------------------------------------------------------------------------------------------------
# F1: nothing is cut off, nothing overlaps. look.py makes the pictures for the eyes.
# ---------------------------------------------------------------------------------------------------------------------

LAYOUT = r"""(() => {
  const bad = [];
  const name = e => e.tagName.toLowerCase() + (e.id ? "#" + e.id : "") + (typeof e.className === "string" && e.className ? "." + e.className.trim().replace(/\s+/g, ".") : "");
  const shown = e => e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true});
  const over = ["key-panel", "voice-panel", "model-panel", "card", document.body.classList.contains("large") ? "talk" : ""].map(id => document.getElementById(id)).find(e => e && shown(e) && e.getBoundingClientRect().width > 0);
  const area = over && over.getBoundingClientRect();
  // What the owner opens beside something may lie over the rest. It goes again with a click anywhere else.
  const floats = [...document.querySelectorAll("#pop, #launcher")].filter(shown);
  const covered = e => {                                    // as far as its own pane shows it at all
    if (!over || over.contains(e)) return false;
    const r = e.getBoundingClientRect(), w = window_of(e);
    return Math.max(r.left, w.left) >= area.left - 1 && Math.min(r.right, w.right) <= area.right + 1 && Math.max(r.top, w.top) >= area.top - 1 && Math.min(r.bottom, w.bottom) <= area.bottom + 1;
  };
  const window_of = e => {
    let [left, top, right, bottom] = [0, 0, innerWidth, innerHeight], scrolls = false;
    for (let p = e.parentElement; p; p = p.parentElement) {
      if (/auto|scroll/.test(getComputedStyle(p).overflowY + getComputedStyle(p).overflowX) && (p.scrollHeight > p.clientHeight || p.scrollWidth > p.clientWidth)) {
        const r = p.getBoundingClientRect(); scrolls = true;
        [left, top, right, bottom] = [Math.max(left, r.left), Math.max(top, r.top), Math.min(right, r.left + p.clientWidth + 1), Math.min(bottom, r.bottom)];
      }
    }
    return {left, top, right, bottom, scrolls};
  };
  // These stick out of their places on purpose. Their words are looked at one by one below.
  const FREE = ["next", "voice-name", "ring", "centre", "stage", "left", "when", "frame", "net", "links", "title", "clock", "dock"];
  // What ends in "…" says the rest when the mouse rests on it.
  const ends = e => { const s = getComputedStyle(e); return s.overflowX === "hidden" && (s.textOverflow === "ellipsis" || s.webkitLineClamp !== "none") && (!e.textContent.trim() || (e.closest("[title]")?.title ?? "").includes(e.textContent.trim())); };
  const inside = e => { for (let p = e; p; p = p.parentElement) if (ends(p)) return true; return false; };
  for (const e of document.querySelectorAll("html, body, body *")) {
    if (e.closest("svg, #lights") || !shown(e) || covered(e)) continue;             // the lights are only there to move
    const style = getComputedStyle(e);
    if (style.display === "inline" || style.display === "contents" || !e.getBoundingClientRect().width) continue;
    const table = e.querySelector("table") && /auto|scroll/.test(style.overflowX) && !["log", "steps"].includes(e.id) && !e.querySelector("#log");
    if (e.scrollWidth > e.clientWidth && !table && !FREE.includes(e.id) && !ends(e)) bad.push(`${name(e)}: ${e.scrollWidth} wide in ${e.clientWidth}`);
    // The letters of the gauges are taller than their lines, and nothing of them is hidden.
    const tall = style.overflowY === "visible" ? .35 * parseFloat(style.fontSize) : 0;
    if (!/auto|scroll/.test(style.overflowY) && e.scrollHeight > e.clientHeight + 1 + tall && !FREE.includes(e.id) && !ends(e)) bad.push(`${name(e)}: ${e.scrollHeight} high in ${e.clientHeight}`);
  }
  // Most boxes are only there to put things in their places, and what is drawn in the reactor lies over each other on purpose.
  const hides = (e, x, y) => {
    if (e.closest("svg, canvas, #last-seconds, #flare")) return false;
    const s = getComputedStyle(e);
    if (e.matches("img, input, textarea") || s.backgroundImage !== "none" && !e.matches(".dial, #log, #digital") || !/, 0\)$|\/ 0\)$/.test(s.backgroundColor)) return true;
    const range = document.createRange();
    return [...e.childNodes].some(node => {
      if (node.nodeType !== Node.TEXT_NODE || !node.data.trim()) return false;
      range.selectNodeContents(node);
      return [...range.getClientRects()].some(r => x > r.left && x < r.right && y > r.top && y < r.bottom);
    });
  };
  const look = (e, box, what) => {
    const w = window_of(e), x = (box.left + box.right) / 2, y = (box.top + box.bottom) / 2;
    if (box.left < w.left - 1 || box.right > w.right + 1) bad.push(`${what}: beyond the side`);
    if (!w.scrolls && (box.top < w.top - 1 || box.bottom > w.bottom + 1)) bad.push(`${what}: beyond the edge`);
    if (x <= w.left || x >= w.right || y <= w.top + 1 || y >= w.bottom - 1) return;
    // Notices and a card may cover the reactor, because they go again.
    const top = document.elementsFromPoint(x, y).find(hit => hit === e || e.contains(hit) || hides(hit, x, y) && !(hit.closest("#alerts, #card") && e.closest("#centre")));
    if (top && top !== e && !e.contains(top) && !top.contains(e) && !(top.id === "more" && e.closest("#log")) && !floats.some(f => f.contains(top))) bad.push(`${what}: under ${name(top)}`);
  };
  const touch = document.createElement("style");            // elementsFromPoint passes over what the mouse can't touch
  touch.textContent = "* { pointer-events: auto !important }"; document.head.append(touch);
  for (const e of document.querySelectorAll("button, input, textarea")) if (shown(e) && !covered(e)) look(e, e.getBoundingClientRect(), name(e));
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const node = texts.currentNode, e = node.parentElement;
    if (!node.data.trim() || /SCRIPT|STYLE/.test(e.tagName) || !shown(e) || covered(e) || e.closest("#next, #voice-name, .card-of") || inside(e)) continue;          // these end in "…", and of the compass only a part is seen
    const range = document.createRange(); range.selectNodeContents(node);
    for (const box of range.getClientRects()) if (box.width) look(e, box, `"${node.data.trim().slice(0, 30)}"`);
  }
  touch.remove();
  return [...new Set(bad)];
})()"""


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("name", [*SCENES, *DESK_SCENES])
def test_f01_nothing_is_cut_off(edge: HeadlessEdge, tmp_path: Path, size: str, name: str) -> None:
    page = new_page(edge, size)
    show(page, tmp_path)
    prepare(page, name)
    found = page.run(LAYOUT)
    page.close()
    assert found == []


# Which texts lie over the lines of a round gauge or of a fan
OVER = r"""(() => {
  const lines = [], found = [];
  for (const shape of document.querySelectorAll(".dial > svg:not(.sign) :is(path, circle), .fan > svg .edge")) {
    const box = shape.getBoundingClientRect(), css = getComputedStyle(shape);
    if (!box.width || css.stroke === "none") continue;
    const matrix = shape.getScreenCTM(), scale = Math.hypot(matrix.a, matrix.b), length = shape.getTotalLength(), steps = Math.ceil(length * scale / 1.5);
    const half = parseFloat(css.strokeWidth) / 2 * scale, name = shape.closest(".dial, .fan").id;
    for (let n = 0; n <= steps; n++) {
      const point = shape.getPointAtLength(length * n / steps).matrixTransform(matrix);
      lines.push([point.x, point.y, half, name]);
    }
  }
  const boxes = [];
  for (const place of document.querySelectorAll("#left, #second, #weather, #links, #project, #right")) {
    const walker = document.createTreeWalker(place, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (!node.data.trim() || !node.parentElement.checkVisibility({opacityProperty: true, visibilityProperty: true})) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      // The letters are lower than their line.
      const size = parseFloat(getComputedStyle(node.parentElement).fontSize) * .35;
      for (const r of range.getClientRects()) {
        let [left, top, right, bottom] = [r.left, (r.top + r.bottom) / 2 - size, r.right, (r.top + r.bottom) / 2 + size];
        for (let e = node.parentElement; e; e = e.parentElement) {
          if (getComputedStyle(e).overflowX === "visible") continue;
          const c = e.getBoundingClientRect();
          [left, top, right, bottom] = [Math.max(left, c.left), Math.max(top, c.top), Math.min(right, c.right), Math.min(bottom, c.bottom)];
        }
        if (right > left && bottom > top) boxes.push([node.data.trim().slice(0, 40), left, top, right, bottom]);
      }
    }
  }
  for (const track of document.querySelectorAll("#player .track")) { const r = track.getBoundingClientRect(); if (r.width) boxes.push(["the line of the song", r.left, r.top, r.right, r.bottom]); }
  for (const [text, left, top, right, bottom] of boxes) {
    const over = {};
    for (const [x, y, half, name] of lines) {
      const deep = half - Math.hypot(Math.max(left - x, 0, x - right), Math.max(top - y, 0, y - bottom));
      if (deep > (over[name] ?? 0)) over[name] = deep;
    }
    for (const name in over) found.push(`"${text}" lies over ${name} (${over[name].toFixed(1)})`);
  }
  return found;
})()"""


@pytest.mark.parametrize("size", SIZES)
def test_no_text_lies_over_a_ring(edge: HeadlessEdge, tmp_path: Path, size: str) -> None:
    page = new_page(edge, size)
    show(page, tmp_path)
    found = {}
    on_battery, no_battery = ({"battery": battery} for battery in ({"percent": 100, "charging": False, "minutes": None}, None))
    for scene, events in {"usual": desk_data.usual(), "full": desk_data.full(), "on battery": [desk_data.gauges(**on_battery)], "no battery": [desk_data.gauges(**no_battery)]}.items():
        send(page, *events, state("idle"))
        found[scene] = page.run(OVER)
    page.close()
    assert found == dict.fromkeys(found, [])


# ---------------------------------------------------------------------------------------------------------------------
# F2: contrast
# ---------------------------------------------------------------------------------------------------------------------

CONTRAST = r"""(() => {
  const bad = [];
  let looked = 0;
  // Most colours are mixed, so the browser has to say what comes out.
  const brush = new OffscreenCanvas(1, 1).getContext("2d", {willReadFrequently: true}), known = {};
  const mixed = c => { brush.clearRect(0, 0, 1, 1); brush.fillStyle = c; brush.fillRect(0, 0, 1, 1); const [red, green, blue, there] = brush.getImageData(0, 0, 1, 1).data; return [red, green, blue, there / 255]; };
  const parse = c => [...known[c] ??= mixed(c)];
  const over = (top, under) => [0, 1, 2].map(i => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const behind = e => { const layers = []; for (let p = e; p; p = p.parentElement) { const c = parse(getComputedStyle(p).backgroundColor); if (c[3] > 0) layers.push(c); if (c[3] >= 1) break; } return layers.reverse().reduce((under, c) => over(c, under), parse(getComputedStyle(document.documentElement).backgroundColor)); };
  const light = c => { const v = c.slice(0, 3).map(x => (x /= 255) <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const contrast = (a, b) => { const [x, y] = [light(a), light(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
  const faded = e => { let o = 1; for (let p = e; p; p = p.parentElement) o *= Number(getComputedStyle(p).opacity); return o; };
  const shown = e => e.checkVisibility({checkVisibilityCSS: true});
  const judge = (e, colour, ground, least, what) => {
    const c = parse(colour); c[3] *= faded(e); looked++;
    const value = contrast(over(c, ground), ground);
    if (value < least) bad.push(`${what}: ${value.toFixed(2)} (${colour})`);
  };
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const node = texts.currentNode, e = node.parentElement;
    if (!node.data.trim() || /SCRIPT|STYLE/.test(e.tagName) || !shown(e) || e.matches("#last-seconds, #logo")) continue;      // the first ones stand on the drawn ball, and the name is painted
    if (e.closest(".waits")) continue;      // it has no value yet
    judge(e, e.closest("svg") ? getComputedStyle(e).fill : getComputedStyle(e).color, behind(e), 4.5, `"${node.data.trim().slice(0, 30)}"`);
  }
  for (const e of document.querySelectorAll("body *")) {
    if (!shown(e) || e.closest("svg")) continue;
    for (const part of ["::before", "::after"]) {
      const s = getComputedStyle(e, part);
      if (/^"\s*[^\s"]|counter/.test(s.content)) judge(e, s.color, behind(e), 4.5, `${part} of ${e.tagName}: ${s.content.slice(0, 20)}`);
    }
    if (e.matches("input, textarea") && e.placeholder && !e.closest(".waits")) judge(e, getComputedStyle(e, "::placeholder").color, behind(e), 4.5, "a placeholder");
    if (e.matches("button, input, textarea") && !e.disabled && !e.closest(".waits")) {
      const s = getComputedStyle(e);
      if (parseFloat(s.borderTopWidth) && s.borderTopStyle !== "none" && parse(s.borderTopColor)[3] > 0) judge(e, s.borderTopColor, behind(e.parentElement), 3, `the border of ${e.id || e.textContent}`);
    }
  }
  return {bad: [...new Set(bad)], looked};
})()"""


@pytest.mark.parametrize("scene", [*STATES, "card", "key panel", "switched off", "planned", "scrolled up", *DESK_SCENES])
def test_f02_contrast(page: Page, scene: str) -> None:
    if scene in ("planned", "scrolled up", *DESK_SCENES):
        prepare(page, scene)
    else:
        send(page, *desk_data.usual(), *conversation(), state(scene if scene in STATES else "approval"))
    if scene == "card":
        send(page, long_card() | {"remember_label": "Yes, and always allow"})
    if scene == "key panel":
        send(page, KEY_PANEL)
    if scene == "switched off":
        send(page, state("idle"), {"type": "mic", "state": "loading"}, {"type": "voice", "on": False}, {"type": "can_stop", "on": False})
    settle(page, 0.8)
    result = page.run(CONTRAST)
    assert result["bad"] == [] and result["looked"] > 40


def test_f02_the_selection(page: Page) -> None:
    send(page, *conversation())
    ground, words = page.run('''(s => { const parse = c => { const brush = new OffscreenCanvas(1, 1).getContext("2d"); brush.fillStyle = c; brush.fillRect(0, 0, 1, 1); return [...brush.getImageData(0, 0, 1, 1).data]; };
      return [parse(s.backgroundColor), parse(s.color)]; })(getComputedStyle(document.querySelector("#log p, #log div"), "::selection"))''')
    light = lambda colour: sum(share * (part / 255) ** 2.2 for share, part in zip((0.2126, 0.7152, 0.0722), colour))
    assert ground[3] == words[3] == 255 and (light(words) + 0.05) / (light(ground) + 0.05) > 4.5 and light(ground) > 0.02, "it is seen, and so are the words on it"


# ---------------------------------------------------------------------------------------------------------------------
# F3 and F4: the policy, and what mustn't be in the files
# ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def listener() -> Iterator[tuple[str, list[str]]]:
    """A web server that writes down who comes."""
    came: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            came.append(self.path)
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

        do_POST = do_GET

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", came
    server.shutdown()
    server.server_close()


def policy_of(html: str) -> str:
    found = re.findall(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)"', html)
    assert len(found) == 1
    return found[0]


def test_f03_the_policy() -> None:
    from jarvis.ui.bridge import build_page
    first, second = build_page("blue"), build_page("orange")
    nonces = []
    for html in (first, second):
        ((nonce),) = re.findall(r"'nonce-([\w-]{22})'", policy_of(html))
        assert policy_of(html) == (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; img-src data:; font-src data:; "
                                   "base-uri 'none'; form-action 'none'")
        assert re.findall(r"<script\b[^>]*>", html) == [f'<script nonce="{nonce}">'] and len(re.findall(r"<style\b", html)) == 1
        assert html.index("Content-Security-Policy") < min(html.index("<script"), html.index("<style"))
        nonces.append(nonce)
    assert nonces[0] != nonces[1]


ATTACKS = r"""(async url => {
  window.ran = [];
  const add = html => { const d = document.createElement("div"); d.innerHTML = html; document.body.append(d); return d; };
  const quietly = async f => { try { await f(); } catch (e) {} };
  add(`<img src="${url}/img"><img src=x onerror="ran.push('onerror')"><button onclick="ran.push('onclick')">x</button>`).querySelector("button").click();
  const script = document.createElement("script"); script.textContent = "ran.push('script')"; document.body.append(script);
  const far = document.createElement("script"); far.src = url + "/script"; document.body.append(far);
  add(`<iframe src="${url}/frame"></iframe><iframe srcdoc="<script>parent.ran.push('srcdoc')</script>"></iframe><object data="${url}/object"></object><embed src="${url}/embed">`);
  add(`<iframe src="javascript:parent.ran.push('frame')"></iframe><video src="${url}/video"></video><audio src="${url}/audio"></audio>`);
  add(`<link rel="stylesheet" href="${url}/sheet"><style>@import url(${url}/import); body { background-image: url(${url}/background) }</style><p style="background:url(${url}/style)">x</p>`);
  add(`<svg><image href="${url}/svg"></image><script>ran.push('svg')</script></svg>`);
  add(`<form action="${url}/form" target="_self"><input name=a value=b></form>`).querySelector("form").submit();
  const base = document.createElement("base"); base.href = url + "/base/"; document.head.append(base);
  await quietly(() => fetch(url + "/fetch"));
  await quietly(() => navigator.sendBeacon(url + "/beacon", "x"));
  await quietly(() => new WebSocket(url.replace("http", "ws") + "/socket"));
  await quietly(() => new EventSource(url + "/events"));
  await quietly(() => new Function("ran.push('Function')")());
  await quietly(() => setTimeout("ran.push('timeout')", 0));
  await new Promise(done => setTimeout(done, 1500));
  return window.ran;
})"""


def test_f03_nothing_runs_and_nothing_is_loaded(edge: HeadlessEdge, tmp_path: Path, listener: tuple[str, list[str]]) -> None:
    url, came = listener
    page = new_page(edge)
    show(page, tmp_path)
    assert page.run(ATTACKS, url) == []
    assert came == []
    assert page.run("document.baseURI").startswith("file:")
    send(page, state("thinking"))
    assert page.run('document.getElementById("word").textContent') == "THINKING"
    page.close()


def test_f03_the_listener_would_notice(edge: HeadlessEdge, listener: tuple[str, list[str]]) -> None:
    """The same attacks on a page without a policy, so that an empty list above means something."""
    url, came = listener
    page = new_page(edge)
    assert {"onerror", "onclick", "script", "timeout"} <= set(page.run(ATTACKS.replace("add(`<form", "if (0) add(`<form"), url))
    wait_until(lambda: {"/img", "/script", "/frame", "/sheet", "/import", "/fetch", "/beacon", "/socket", "/events"} <= set(came), 10)
    page.close()


@pytest.mark.parametrize("name", ["page.html", *[name for name in PARTS if name.endswith(".js")]])
def test_f04_forbidden_constructs(name: str) -> None:
    text = (PROGRAM / "jarvis" / "ui" / name).read_text(encoding="utf-8")
    forbidden = ["innerHTML", "outerHTML", "insertAdjacentHTML", r"document\.write", r"\beval\b", r"new\s+Function", r"\bFunction\s*\(", r"<a\b", r"<form\b",
                 r"target\s*=\s*[\"']", r"window\.open", r"\blocation\b\s*(=|\.(href|assign|replace))", "srcdoc", "createContextualFragment", "DOMParser",
                 "javascript:", r"set(Timeout|Interval)\(\s*[\"'`]", r"\s(on[a-z]+)\s*=\s*[\"']", r"setAttribute\(\s*[\"']on", "setHTMLUnsafe",
                 r"\bimport\s*\("]
    assert [f for f in forbidden if re.search(f, text)] == []


def test_f04_no_address_in_the_page() -> None:
    """The page loads nothing, so no address may stand in its files but those of the key page and of the search, which Python opens."""
    for name in ("page.html", *PARTS):
        text = (PROGRAM / "jarvis" / "ui" / name).read_text(encoding="utf-8")
        assert set(re.findall(r"https?://[\w./-]+", text)) <= {"http://www.w3.org/2000/svg", "https://platform.claude.com/keys/api-keys", "https://www.google.com/search"}, name


# ---------------------------------------------------------------------------------------------------------------------
# F5: what the model writes
# ---------------------------------------------------------------------------------------------------------------------

REPLY = '[...document.querySelectorAll("#log button")]'


def reply(page: Page, *pieces: str) -> None:
    send(page, {"type": "reply_open", "time": "14:32"}, *[{"type": "reply_text", "text": p} for p in pieces], {"type": "reply_close", "note": ""})
    settle(page)


def styles(page: Page, words: str) -> dict[str, Any]:
    """How the text node with these words is shown, and in what it stands."""
    return page.run("""words => {
      const texts = document.createTreeWalker(document.getElementById("log"), NodeFilter.SHOW_TEXT);
      while (texts.nextNode()) if (texts.currentNode.data.includes(words)) {
        const e = texts.currentNode.parentElement, s = getComputedStyle(e), inside = [];
        for (let p = e; p.id !== "log"; p = p.parentElement) inside.push(p.tagName.toLowerCase());
        return {weight: Number(s.fontWeight), style: s.fontStyle, family: s.fontFamily, size: s.fontSize, line: s.lineHeight, inside};
      }
      return null;
    }""", words)


def test_f05_markdown(page: Page) -> None:
    reply(page, MARKDOWN)
    assert page.run('document.querySelectorAll("#log script, #log img, #log a, #log iframe, #log svg, #log form, #log input").length') == 0
    assert page.run("document.title") != "hacked"
    links = page.run(f"{REPLY}.filter(b => b.title.startsWith('http')).map(b => [b.textContent.replace(/\\s+/g, ' ').trim(), b.title])")
    assert links[0] == ["link (example.com)", "https://example.com/page"] and links[-1] == ["good (example.com)", "https://example.com/page"]
    assert len(links) == 3 and links[1][1] == "https://example.org/bare" and links[1][0].startswith("https://example.org/bare")
    shown = " ".join(page.run('document.getElementById("log").innerText').split())
    assert "Here is everything at once, boss. It has code and a link (example.com) in it." in shown
    assert "Some text with italic, bold and inline code," in shown and 'print("<b>not bold</b>")' in shown
    assert '<script>document.title = "hacked"</script>' in shown and "onerror=" in shown
    assert re.search(r"bad\b.*? and https://example\.org/bare", shown)
    assert styles(page, "everything")["weight"] >= 600 and styles(page, "italic")["style"] == "italic"
    for words in ("inline code", "not bold"):
        assert "Cascadia Mono" in styles(page, words)["family"]
    heading = styles(page, "A heading")
    assert heading["weight"] == 600 and heading["size"] == styles(page, "Some text with")["size"]
    assert [styles(page, w)["inside"].count("li") for w in ("first", "second level", "third level", "another", "one", "two point one")] == [1, 2, 3, 1, 1, 2]
    assert "ol" in styles(page, "two point one")["inside"] and "ul" in styles(page, "third level")["inside"]
    assert "table" in styles(page, "a.txt")["inside"] and "blockquote" in styles(page, "A quote.")["inside"]
    size = lambda words: float(styles(page, words)["size"].removesuffix("px"))
    assert size("Here is") > 1.1 * size("Some text with"), "the first words are the answer"


@pytest.mark.parametrize("length", [1, 3, 8, 50])
def test_f05_markdown_in_pieces(page: Page, length: int) -> None:
    """A reply that streams must look the same in the end, wherever it was cut."""
    reply(page, MARKDOWN)
    whole = page.run('document.getElementById("log").lastElementChild.innerHTML')
    send(page, {"type": "cleared"}, {"type": "reply_open", "time": "14:32"})
    for i in range(0, len(MARKDOWN), length * 40):
        send(page, *[{"type": "reply_text", "text": MARKDOWN[k:k + length]} for k in range(i, min(i + length * 40, len(MARKDOWN)), length)])
    send(page, {"type": "reply_close", "note": ""})
    settle(page)
    assert page.run('document.getElementById("log").lastElementChild.innerHTML') == whole


@pytest.mark.parametrize("text", [
    "[x](JaVaScRiPt:alert(1))", "[x](java\tscript:alert(1))", "[x](data:text/html,<script>alert(1)</script>)", "[x](vbscript:x)", "[x](file:///c:/x)",
    "[x](//evil.example/x)", "[x](\\\\evil.example\\x)", "[x](ms-settings:privacy)", "<javascript:alert(1)>", "[x]()", "[x](https://)", "[x](mailto:a@b.example)",
])
def test_f05_addresses_that_are_no_links(page: Page, text: str) -> None:
    reply(page, text)
    assert page.run(f"{REPLY}.filter(b => b.title || b.textContent.includes('x')).length") == 0
    shown = page.run('document.getElementById("log").innerText')
    assert "x" in shown or "alert" in shown


@pytest.mark.parametrize("text, title, host", [
    ('[x](https://a.example/" onclick="alert(1))', None, None), ("[https://good.example](https://evil.example/x)", "https://evil.example/x", "evil.example"),
    ("[good.example (good.example)](https://evil.example)", "https://evil.example", "evil.example"),
    ("[x](https://good.example@evil.example/)", None, "evil.example"), ("[x](HTTPS://Evil.Example/A)", None, "evil.example"),
])
def test_f05_a_link_shows_where_it_leads(page: Page, text: str, title: str | None, host: str | None) -> None:
    reply(page, text)
    buttons = page.run(f"{REPLY}.filter(b => b.title).map(b => ({{title: b.title, names: b.getAttributeNames(), last: b.textContent.trim().split(' ').pop()}}))")
    for button in buttons:
        assert not [n for n in button["names"] if n.startswith("on")]
        assert title is None or button["title"].rstrip("/") == title.rstrip("/")
        assert host is None or button["last"].lower() == f"({host})"


def test_f05_a_text_that_begins_like_the_real_address(page: Page) -> None:
    """The text is the address of another site. Its first letters are those of the real one, but it isn't the real one."""
    reply(page, "[https://bank.example.com/login](https://bank.example.co/login)")
    assert "(bank.example.co)" in page.run('document.getElementById("log").innerText')


def test_f05_the_host_cannot_be_turned_round(page: Page) -> None:
    """Strangers write the titles of web pages. One that ends with U+202E would show moc.elgoog.evil.example as elpmaxe.live.google.com."""
    address, host = "https://moc.elgoog.evil.example/", "moc.elgoog.evil.example"
    reply(page, f"[Sign in\u202e]({address})")
    send(page, {"type": "sources", "items": [{"title": "Sign in\u202e", "url": address, "host": host}]})
    settle(page)
    runs = page.run("""host => { const found = [], walker = document.createTreeWalker(document.getElementById("log"), NodeFilter.SHOW_TEXT);
      const left = (node, at) => { const r = document.createRange(); r.setStart(node, at); r.setEnd(node, at + 1); return r.getBoundingClientRect().left; };
      for (let node; (node = walker.nextNode());) { const at = node.data.indexOf(host); if (at >= 0) found.push(left(node, at) < left(node, at + host.length - 1)); }
      return found; }""", host)
    assert runs == [True, True]


def test_f05_pictures_and_entities_stay_text(page: Page) -> None:
    reply(page, "![photo](https://evil.example/x.png?secret=1) and &lt;b&gt; and <b>this</b>")
    assert page.run('document.querySelectorAll("#log img, #log b, #log picture").length') == 0
    shown = page.run('document.getElementById("log").innerText')
    assert "&lt;b&gt;" in shown and "<b>this</b>" in shown


@pytest.mark.parametrize("text", [
    "*" * 5000, "_a" * 3000, "[" * 5000, "[a](" * 2000, "`" * 5000, "> " * 3000, "| " * 3000 + "\n" + "|-" * 3000, "**a" * 2500, "https://" * 1500,
    "\n".join("  " * n + "- x" for n in range(150)), "<" * 5000, "a" * 20000, "(" * 5000, "1. " * 2000, "# " * 3000, "\\" * 5000, "![" * 3000, "~" * 5000,
    "***a** b" * 1500, "\n" * 10000, "- " * 5000,
])
def test_f05_text_that_wants_to_hang_the_page(page: Page, text: str) -> None:
    """Whoever writes a web page that Jarvis reads could make it repeat such text. Stop has to work then too."""
    for _ in range(3):                                       # on a busy PC even a short text may take that long once
        took = page.run("""text => { const from = performance.now();
          jarvis.receive([{type: "reply_open", time: "1"}, {type: "reply_text", text}, {type: "reply_close", note: ""}]); return performance.now() - from; }""", text)
        more = page.run("(() => { const from = performance.now(); return new Promise(done => setTimeout(() => done(performance.now() - from), 120)); })()")
        if took < 1000 and more < 1000:
            return
    pytest.fail(f"{took:.0f} ms, and {more:.0f} ms later")


# ---------------------------------------------------------------------------------------------------------------------
# F10 and F11: the core
# ---------------------------------------------------------------------------------------------------------------------

TURNS = {"outer": 90, "band": -70, "sweep": 50, "inner": -36}            # seconds of one turn at idle, the minus runs the other way
BARS = 88
TURNED = """async names => {
  const look = () => [performance.now(), ...names.map(name => parseFloat(getComputedStyle(document.querySelector(`#ring .${name}`)).rotate) || 0)];
  const before = look();
  await new Promise(done => setTimeout(done, 1000));
  return look().map((value, n) => value - before[n]);
}"""

# The bars are painted on a canvas. For each of the 45 from the bottom to the top, on both sides, how far out the line in the colour of the voice goes.
BARS_NOW = r"""(() => {
  const canvas = document.getElementById("level"), {data, width} = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
  const [r, g, b] = getComputedStyle(document.getElementById("word")).color.match(/\d+/g).map(Number);
  const isLit = (turn, far) => {
    const at = 4 * (Math.floor(width * (.5 + Math.sin(turn) * far / 284)) * width + Math.floor(width * (.5 + Math.cos(turn) * far / 284)));
    return data[at + 3] > 120 && Math.abs(data[at] - r) + Math.abs(data[at + 1] - g) + Math.abs(data[at + 2] - b) < 60;
  };
  const long = n => { let far = 140; while (far > 95 && !isLit(n / 88 * 2 * Math.PI + Math.PI / 2, far)) far -= .5; return far > 95 ? far : 0; };
  return [1, -1].map(side => Array.from({length: 45}, (_, n) => long(side * n)));
})()"""


def lit(page: Page) -> int:
    """How many of the 88 bars a voice moves, or a question holds up."""
    right, left = page.run(BARS_NOW)
    return sum(far > 0 for far in (*right, *left[1:-1]))


def traced(page: Page) -> int:
    """How much of the line beside the name is painted."""
    return page.run('''(c => c.width ? c.getContext("2d").getImageData(0, 0, c.width, c.height).data.filter((v, n) => n % 4 === 3 && v > 20).length : 0)(
      document.getElementById("trace"))''')


def turning(page: Page) -> list[float]:
    """How fast the rings turn, each against its own speed at idle, in one second."""
    passed, *ways = page.run(TURNED, [*TURNS])
    return [(way if TURNS[name] > 0 else -way) % 360 * abs(TURNS[name]) / 360 / passed * 1000 for name, way in zip(TURNS, ways)]


def ball(page: Page) -> tuple[float, float]:
    """How large the ball in the middle is, and how clearly it is seen."""
    return tuple(page.run('(s => [parseFloat(s.scale) || 1, Number(s.opacity)])(getComputedStyle(document.querySelector("#ring .disc")))'))


@pytest.mark.parametrize("name", STATES)
def test_f10_states(page: Page, name: str) -> None:
    word, signal, speed, bars = STATES[name]
    send(page, state(name, "A hint for a test."))
    hold(page, 20)
    settle(page, 0.8)
    assert page.run('[document.body.dataset.state, document.getElementById("word").textContent, document.getElementById("hint").textContent]') == [
        name, word, "A hint for a test."]
    rgb = "rgb({}, {}, {})".format(*(int(signal[i:i + 2], 16) for i in (1, 3, 5)))
    assert page.run('getComputedStyle(document.getElementById("word")).color') == rgb
    assert page.run('[...new Set([...document.querySelectorAll("#ring .bright")].map(e => getComputedStyle(e).stroke))]') == [rgb]
    assert page.run('document.querySelector("#ring .state-word").textContent') == word
    assert lit(page) == {"dark": 0, "chase": 0, "full": BARS, "level": BARS}[bars]
    assert (page.run('getComputedStyle(document.querySelector("#ring .chase")).visibility') == "visible") is (bars == "chase")
    assert ball(page)[1] == pytest.approx(0.7 if name in ("starting", "no_key") else 1, abs=0.01)
    # A voice turns them faster.
    hold(page, 0)
    settle(page, 1.5)
    # On a busy PC a picture may come late, and then they turn more slowly.
    wait_until(lambda: turning(page) == pytest.approx([speed] * 4, abs=0.12 * speed), 12)


def test_f10_the_rings_rest(page: Page) -> None:
    """On battery they stop three minutes after the last sign of the owner, because they cost a part of a core all day. Behind other windows they always do."""
    page.run("(real => { window.later = 0; performance.now = () => real() + window.later; })(performance.now.bind(performance))")
    battery = lambda text: {"type": "status", "time": "14:32", "battery": text, "cpu": "12%", "memory": "6.1 of 7.7 GB", "cost": "$0.04"}

    def shows(*events: dict[str, Any], minutes: float = 0) -> bool:
        page.run(f"jarvis.receive({json.dumps(events)})")
        page.run("minutes => { window.later += minutes * 60000; }", minutes)
        settle(page, 0.3)
        speeds = turning(page)
        assert all(speeds) or not any(speeds), speeds
        return any(speeds)

    send(page, state("idle"))
    assert shows(battery("82%")) and shows(minutes=2)
    assert not shows(minutes=2) and not shows()
    assert shows(battery("81%, charging")), "the plug is in again"
    assert shows(battery("none"), minutes=20), "a PC without a battery"
    assert not shows(battery("80%"), minutes=4)
    assert shows(state("thinking")) and shows(minutes=20), "while Jarvis works they turn as always"
    assert not shows({"type": "behind", "on": True}) and shows({"type": "behind", "on": False})


@pytest.mark.parametrize("name", ["listening", "speaking"])
def test_f10_the_voice_is_seen(page: Page, name: str) -> None:
    """The bars show its tones, the deepest at the bottom and both sides alike. The ball grows with it, the rings move, and a trace runs beside the name."""
    send(page, state(name))
    settle(page, 0.5)
    assert lit(page) == 0 and traced(page) == 0 and ball(page)[0] == 1
    for bands, loud, quiet in (([90] * 7 + [0] * 15, 0, 40), ([0] * 15 + [90] * 7, 40, 0)):
        hold(page, 20, bands)
        wait_until(lambda: ball(page)[0] == pytest.approx(1.16, abs=0.005), 5)
        settle(page, 0.8)
        right, left = page.run(BARS_NOW)
        assert right == pytest.approx(left, abs=2)
        assert right[loud] > 112 and right[quiet] == 0, right
        assert traced(page) > 200
    hold(page, 10)
    wait_until(lambda: ball(page)[0] == pytest.approx(1.08, abs=0.005), 5)
    hold(page, 0)
    wait_until(lambda: lit(page) == 0 and ball(page)[0] == 1, 5, "without a voice it stands still again")
    wait_until(lambda: traced(page) == 0, 12, "the trace has run out")


def test_f10_a_late_level_lights_nothing(page: Page) -> None:
    send(page, state("listening"))
    hold(page, 20)
    settle(page, 0.3)
    send(page, state("idle"))
    wait_until(lambda: lit(page) == 0 and ball(page)[0] == 1, 5, "although more of it comes")


def test_f10_the_room_is_seen_a_little(page: Page) -> None:
    """Before anybody has called it, the window shows that Jarvis has ears, but less than of a voice that it listens to."""
    send(page, state("idle"))
    hold(page, 0, [100] * 22, "room")
    wait_until(lambda: lit(page) == BARS, 5)
    settle(page, 0.5)
    in_the_room = page.run(BARS_NOW)[0][10]
    assert ball(page)[0] == 1
    send(page, state("listening"))
    wait_until(lambda: lit(page) == 0, 5, "only the voice counts now")
    hold(page, 20, [100] * 22)
    settle(page, 0.8)
    assert page.run(BARS_NOW)[0][10] > in_the_room + 5
    send(page, state("thinking"))
    hold(page, 0, [100] * 22, "room")
    wait_until(lambda: lit(page) == 0, 5)


def test_f10_the_drawing(page: Page) -> None:
    layers = page.run("""[...document.querySelectorAll("#stage .layer")].map(e =>
      [e.classList[1] ?? e.id, e.getAttribute("aria-hidden"), e.tagName === "CANVAS" || e.childElementCount > 1, e.getBoundingClientRect().width > 100])""")
    assert [name for name, *_ in layers] == ["arcs", "compass", "outer", "level", "band", "sweep", "still", "inner", "chase", "disc"]
    assert all(rest == ["true", True, True] for _, *rest in layers), "a picture for the eyes only, with something in it"


def test_f10_what_the_graphics_chip_draws(tmp_path: Path) -> None:
    """The figure and the space behind it, also after Windows has started the chip anew. All other tests go without."""
    from PIL import Image, ImageStat
    edge = HeadlessEdge(tmp_path / "profile")
    try:
        page = new_page(edge, "screen")
        show(page, tmp_path)
        if page.run('document.documentElement.classList.contains("plain")'):
            pytest.skip("this PC has no graphics chip")
        send(page, state("listening"))
        place = look(page, "#figure")

        def light() -> float:
            settle(page, 1)
            page.screenshot(tmp_path / "now.png")
            with Image.open(tmp_path / "now.png") as picture:
                return ImageStat.Stat(picture.convert("L").crop(tuple(round(place[side]) for side in ("left", "top", "right", "bottom")))).mean[0]
        drawn = light()
        for name in ("figure", "space"):
            assert page.run("""name => new Promise(done => {
              const canvas = document.getElementById(name), chip = canvas.getContext("webgl").getExtension("WEBGL_lose_context");
              canvas.addEventListener("webglcontextrestored", () => done(true), {once: true});
              chip.loseContext();
              setTimeout(() => chip.restoreContext(), 300);
            })""", name)
        again = light()
        page.run('document.getElementById("figure").style.visibility = "hidden"')
        without = light()
        assert page.errors() == []
    finally:
        edge.close()
    assert drawn > without + 4 and again > without + 4, (drawn, again, without)


@pytest.mark.parametrize("on", [True, False])
def test_the_red_mark_says_whether_the_microphone_is_on(page: Page, on: bool) -> None:
    send(page, state("idle"), {"type": "mic", "state": "on" if on else "off"})
    settle(page, 0.5)
    assert page.run('[...new Set([...document.querySelectorAll("#ring .ear")].map(e => getComputedStyle(e).opacity))]') == ["1" if on else "0"]


@pytest.mark.parametrize("name", STATES)
def test_f11_reduced_motion(edge: HeadlessEdge, tmp_path: Path, name: str) -> None:
    page = new_page(edge)
    page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    show(page, tmp_path)
    send(page, *desk_data.usual(), *conversation(), state(name))
    settle(page, 0.3)
    assert page.run('document.getAnimations().filter(a => a.playState === "running").length') == 0
    assert (page.run('getComputedStyle(document.querySelector("#ring .chase")).visibility') == "visible") is (name == "thinking")
    page.call("Input.dispatchMouseEvent", type="mouseMoved", x=300, y=200)
    settle(page, 0.3)
    assert turning(page) == [0] * 4 and page.run('getComputedStyle(document.getElementById("stage")).transform') in ("none", "matrix(1, 0, 0, 1, 0, 0)")
    page.close()


def test_f11_the_level_changes_four_times_a_second(edge: HeadlessEdge, tmp_path: Path) -> None:
    page = new_page(edge)
    page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    show(page, tmp_path)
    send(page, state("speaking"))
    changes = page.run("""(async () => {
      const seen = () => %s.join();
      let last = seen(), changes = 0;
      const until = performance.now() + 3000;
      for (let n = 0; performance.now() < until; n++) {
        jarvis.receive([{type: "level", value: n %% 21}]);
        await new Promise(done => setTimeout(done, 40));
        const now = seen(); if (now !== last) changes++; last = now;
      }
      return changes;
    })()""" % BARS_NOW)
    assert 6 <= changes <= 13
    page.close()


# ---------------------------------------------------------------------------------------------------------------------
# Measures, fonts and names of 8.2, 8.3 and 8.7
# ---------------------------------------------------------------------------------------------------------------------

def look(page: Page, selector: str) -> dict[str, Any]:
    return page.run("""s => { const e = document.querySelector(s), c = getComputedStyle(e), r = e.getBoundingClientRect();
      return {font: c.fontFamily.split(",")[0].replace(/"/g, ""), size: parseFloat(c.fontSize), line: parseFloat(c.lineHeight), weight: Number(c.fontWeight),
              colour: c.color, ground: c.backgroundColor, width: r.width, height: r.height, left: r.left, top: r.top, right: r.right, bottom: r.bottom}; }""", selector)


# Letters under 10 pixels, and controls that are hard to hit. The days are as narrow as the window makes them, and what is drawn grows with the reactor.
TOO_SMALL = """(() => {
  const found = [], texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const e = texts.currentNode.parentElement, size = parseFloat(getComputedStyle(e).fontSize);
    if (texts.currentNode.data.trim() && e.checkVisibility() && !e.closest("svg") && size < (e.closest("#log, #notices, #card, #input, #headlines .title") ? 11 : 10)) found.push(`${e.id || e.className || e.tagName}: letters of ${size}`);
  }
  for (const e of document.querySelectorAll("button, input, textarea, select")) {
    const r = e.getBoundingClientRect();
    if (!e.checkVisibility() || e.closest("#days, .stretch, .sources")) continue;          // nor are the links inside a text buttons
    if (r.width < (e.closest("#month, #frame") ? 15 : 23) || r.height < (e.id === "city" ? 19.9 : 21)) found.push(`${e.id || e.title || e.textContent.trim()}: ${r.width.toFixed(0)} x ${r.height.toFixed(0)}`);
  }
  return [...new Set(found)];
})()"""


@pytest.mark.parametrize("size", SIZES)
def test_f01_measures(edge: HeadlessEdge, tmp_path: Path, size: str) -> None:
    page = new_page(edge, size)
    show(page, tmp_path)
    send(page, *desk_data.usual(), *conversation(), state("idle"))
    settle(page)
    assert page.run(TOO_SMALL) == []
    width, height = SIZES[size]
    unit = page.run("parseFloat(getComputedStyle(document.documentElement).fontSize)")
    assert unit == pytest.approx(max(8.6, min(width / 88, height / 60, 11)) if width < 1080 else max(8.6, min(width / 128, height / 64, 24)), abs=0.05)
    near = lambda value, units: value == pytest.approx(units * unit, abs=1)
    fonts = [look(page, name)["font"] for name in ("#word", "#send", "#input", "#logo", "#system b")]
    assert fonts == ["Rajdhani", "Rajdhani", "Segoe UI", "Orbitron", "Orbitron"]
    loaded = page.run("[...document.fonts].map(f => [f.family, f.weight, f.status])")
    assert [["Rajdhani", "500", "loaded"], ["Rajdhani", "700", "loaded"]] == loaded[:2] and loaded[2][::2] == ["Orbitron", "loaded" if width >= 1080 else loaded[2][2]]
    ring, centre = look(page, "#ring"), look(page, "#centre")
    part = min(centre["height"], centre["width"]) / 258 if width < 1080 else min(centre["height"] / 452, centre["width"] / 850)
    assert ring["width"] == pytest.approx(208 * part, rel=0.02) and ring["height"] == pytest.approx(208 * part, rel=0.02) and ring["width"] > 130
    for name in ("#send", "#stop", "#mic", "#voice", "#input"):
        assert near(look(page, name)["height"], 3.6), name
    assert look(page, "#send")["ground"] == "rgb(30, 155, 255)"
    assert look(page, "#input")["width"] > 0.35 * look(page, "#talk")["width"], "the box for the words has most of the room"
    page.click("#clock" if width >= 1080 else "#days .today button")
    settle(page)
    assert page.run(TOO_SMALL) == []
    page.key("Escape")
    send(page, long_card())
    panel, talk = look(page, "#card"), look(page, "#talk")
    if width >= 1080:
        assert panel["left"] >= talk["right"], "the conversation stays in sight beside the card"
    else:
        assert abs(panel["left"] - talk["left"]) <= 1 and panel["right"] >= talk["right"] - 1, "it lies over the conversation"
    assert panel["width"] >= 38 * unit and panel["bottom"] <= height
    assert look(page, "#card-title")["size"] >= 16 and look(page, "#card-title")["weight"] == 600
    assert look(page, "#card-yes")["ground"] == "rgb(255, 176, 46)"
    assert page.run("(r => r.bottom <= innerHeight)(document.getElementById('card-yes').getBoundingClientRect())") and page.run(TOO_SMALL) == []
    page.close()


def test_f01_the_input_grows_to_five_lines(page: Page) -> None:
    page.click("#input")
    one, line = look(page, "#input")["height"], look(page, "#input")["line"]
    highest = 12 * page.run("parseFloat(getComputedStyle(document.documentElement).fontSize)")
    assert one + 3.4 * line < highest < one + 4.4 * line, "about five lines"
    for lines in range(1, 9):
        page.type("line" if lines == 1 else "\nline")
        settle(page, 0.02)
        assert look(page, "#input")["height"] == pytest.approx(min(one + (lines - 1) * line, highest), abs=1)
    send(page, {"type": "accepted"})
    settle(page, 0.05)
    assert page.run('document.getElementById("input").value') == "" and look(page, "#input")["height"] == one


def test_names_for_screen_readers(page: Page) -> None:
    send(page, *desk_data.usual(), *conversation(), state("idle"))
    roles = page.run("""(() => { const near = (id, role) => !!document.getElementById(id).closest(`[role="${role}"]`);
      return [document.getElementById("log").getAttribute("role"), near("word", "status"), near("hint", "status"),
              document.querySelectorAll('#notices [role="alert"]').length || Number(document.getElementById("notices").getAttribute("role") === "alert")]; })()""")
    assert roles[:3] == ["log", True, True] and roles[3] >= 1
    send(page, long_card())
    assert page.run('document.getElementById("card").getAttribute("role")') == "dialog"
    nodes = page.call("Accessibility.getFullAXTree")["nodes"]
    controls = [(n["role"]["value"], n.get("name", {}).get("value", "")) for n in nodes if n.get("role", {}).get("value") in ("button", "textbox") and not n["ignored"]]
    assert len(controls) > 5 and all(re.search("[A-Za-z]{2}", name) for _, name in controls), controls


def test_the_words_of_the_page(page: Page) -> None:
    text = re.sub(r"\s+", " ", page.run("document.body.textContent"))
    named = page.run('[...document.querySelectorAll("[aria-label]")].map(e => e.getAttribute("aria-label"))')
    assert {"Conversation", "New conversation", "What Jarvis is doing", "Send", "Type to Jarvis", "Talk to Jarvis", "Mute"} <= set(named)
    for words in ("Stop", "Connect Jarvis to Claude", "Your key", "Open the key page", "Save key",
                  "Jarvis thinks with Claude, and that needs a key from your Anthropic account. You only do this once.",
                  "The key is kept in a file on this PC and is only ever sent to Anthropic. Using Claude costs money, and a new account needs some credit before "
                  "Jarvis can answer. You add it on the same site, under Billing. A Claude subscription doesn't pay for Jarvis by itself, but Max, Ultra and Team come "
                  "with monthly API credit: claim it on claude.ai, in the settings under Billing.",
                  "Open the key page, sign in or sign up, and create a key.", "Copy it straight away. The page shows it only once.", "Paste it here and save."):
        assert words in text, words
    assert page.run('(e => [e.type, e.autocomplete])(document.getElementById("key-input"))') == ["password", "off"]
    assert page.run('document.getElementById("input").placeholder').startswith("Type to Jarvis")
    ids = ("word hint log input send stop mic voice new card card-title card-yes card-remember card-no notices agents steps next more countdown countdown-stop "
           "key-panel key-open key-input key-save key-status").split()
    assert page.run("ids => ids.filter(id => document.querySelectorAll('#' + id).length !== 1)", ids) == []


def pass_time(page: Page, seconds: float) -> None:
    """For the page time passes as fast as it can. Afterwards it stands still, and for every other page of this browser too."""
    seen = len(page.events)
    page.call("Emulation.setVirtualTimePolicy", policy="advance", budget=seconds * 1000)
    page.wait_event("Emulation.virtualTimeBudgetExpired", 30, after=seen)


@pytest.fixture
def edge_of_its_own(tmp_path: Path) -> Iterator[HeadlessEdge]:
    browser = HeadlessEdge(tmp_path / "edge", "--disable-3d-apis")
    yield browser
    browser.close()


def test_a_start_that_stands_still(edge_of_its_own: HeadlessEdge, tmp_path: Path) -> None:
    """The notice `slow-start` of 10.2. The page has its words itself, because nothing may come from Python any more."""
    words = "Jarvis is taking much longer than usual to get ready. If it isn't ready in another minute, close it and start it again."
    told = "[...document.querySelectorAll('#notices .notice p')].map(p => p.textContent)"
    for in_time in (False, True):
        page = new_page(edge_of_its_own)
        # Nothing has to move for this, and a minute of movement would be drawn in seconds.
        page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
        show(page, tmp_path)
        pass_time(page, 50)
        assert page.run(told) == []
        if in_time:
            page.run(f"jarvis.receive({json.dumps([state('thinking')])})")
        pass_time(page, 15)
        assert page.run(told) == ([] if in_time else [words])
        page.run(f"jarvis.receive({json.dumps([state('listening')])})")
        assert page.run(told) == [] and page.errors() == []
        page.close()


def test_unknown_events_do_no_harm(page: Page) -> None:
    try:
        page.run('jarvis.receive([{type: "constructor"}, {type: "__proto__"}, {type: "new thing", text: "x"}])')
    except ScriptError:
        pass
    send(page, state("thinking"))
    assert page.run('document.getElementById("word").textContent') == "THINKING"
    assert taken(page, "ready") == [[]]
    page.events.clear()
