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
from page_tools import KEY_PANEL, QUIET, SCENES, SIZES, STATES, conversation, long_card, new_page, prepare, send, settle, show, state, taken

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
  const over = ["key-panel", "voice-panel", "card"].map(id => document.getElementById(id)).find(e => e && shown(e) && e.getBoundingClientRect().width > 0);
  const area = over && over.getBoundingClientRect();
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
  for (const e of document.querySelectorAll("html, body, body *")) {
    if (e.closest("svg") || !shown(e) || covered(e)) continue;
    const style = getComputedStyle(e);
    if (style.display === "inline" || style.display === "contents" || !e.getBoundingClientRect().width) continue;
    const table = e.querySelector("table") && /auto|scroll/.test(style.overflowX) && !["log", "steps"].includes(e.id) && !e.querySelector("#log");
    if (e.scrollWidth > e.clientWidth && !table && !["next", "voice-name"].includes(e.id)) bad.push(`${name(e)}: ${e.scrollWidth} wide in ${e.clientWidth}`);
    if (!/auto|scroll/.test(style.overflowY) && e.scrollHeight > e.clientHeight + 1) bad.push(`${name(e)}: ${e.scrollHeight} high in ${e.clientHeight}`);
  }
  const look = (e, box, what) => {
    const w = window_of(e), x = (box.left + box.right) / 2, y = (box.top + box.bottom) / 2;
    if (box.left < w.left - 1 || box.right > w.right + 1) bad.push(`${what}: beyond the side`);
    if (!w.scrolls && (box.top < w.top - 1 || box.bottom > w.bottom + 1)) bad.push(`${what}: beyond the edge`);
    if (x <= w.left || x >= w.right || y <= w.top + 1 || y >= w.bottom - 1) return;
    const top = document.elementFromPoint(x, y);
    if (top && top !== e && !e.contains(top) && !top.contains(e) && !(top.id === "more" && e.closest("#log"))) bad.push(`${what}: under ${name(top)}`);
  };
  const touch = document.createElement("style");            // elementFromPoint passes over what the mouse can't touch
  touch.textContent = "* { pointer-events: auto !important }"; document.head.append(touch);
  for (const e of document.querySelectorAll("button, input, textarea")) if (shown(e) && !covered(e)) look(e, e.getBoundingClientRect(), name(e));
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const node = texts.currentNode, e = node.parentElement;
    if (!node.data.trim() || /SCRIPT|STYLE/.test(e.tagName) || !shown(e) || covered(e) || e.closest("#next, #voice-name")) continue;          // these end in "…"
    const range = document.createRange(); range.selectNodeContents(node);
    for (const box of range.getClientRects()) if (box.width) look(e, box, `"${node.data.trim().slice(0, 30)}"`);
  }
  touch.remove();
  return [...new Set(bad)];
})()"""


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("name", SCENES)
def test_f01_nothing_is_cut_off(edge: HeadlessEdge, tmp_path: Path, size: str, name: str) -> None:
    page = new_page(edge, size)
    show(page, tmp_path)
    prepare(page, name)
    found = page.run(LAYOUT)
    page.close()
    assert found == []


# ---------------------------------------------------------------------------------------------------------------------
# F2: contrast
# ---------------------------------------------------------------------------------------------------------------------

CONTRAST = r"""(() => {
  const bad = [];
  let looked = 0;
  const parse = c => { const n = c.match(/-?[\d.]+(e-?\d+)?/g).map(Number); if (/^color\(/.test(c)) for (const i of [0, 1, 2]) n[i] *= 255; return [n[0], n[1], n[2], n.length > 3 ? n[3] : 1]; };
  const over = (top, under) => [0, 1, 2].map(i => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
  const behind = e => { const layers = []; for (let p = e; p; p = p.parentElement) { const c = parse(getComputedStyle(p).backgroundColor); if (c[3] > 0) layers.push(c); if (c[3] >= 1) break; } return layers.reverse().reduce((under, c) => over(c, under), [6, 11, 18, 1]); };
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
    if (!node.data.trim() || /SCRIPT|STYLE/.test(e.tagName) || !shown(e)) continue;
    judge(e, getComputedStyle(e).color, behind(e), 4.5, `"${node.data.trim().slice(0, 30)}"`);
  }
  for (const e of document.querySelectorAll("body *")) {
    if (!shown(e) || e.closest("svg")) continue;
    for (const part of ["::before", "::after"]) {
      const s = getComputedStyle(e, part);
      if (/^"\s*[^\s"]|counter/.test(s.content)) judge(e, s.color, behind(e), 4.5, `${part} of ${e.tagName}: ${s.content.slice(0, 20)}`);
    }
    if (e.matches("input, textarea") && e.placeholder) judge(e, getComputedStyle(e, "::placeholder").color, behind(e), 4.5, "a placeholder");
    if (e.matches("button, input, textarea")) {
      const s = getComputedStyle(e);
      if (parseFloat(s.borderTopWidth) && s.borderTopStyle !== "none" && parse(s.borderTopColor)[3] > 0) judge(e, s.borderTopColor, behind(e.parentElement), 3, `the border of ${e.id || e.textContent}`);
    }
  }
  return {bad: [...new Set(bad)], looked};
})()"""


@pytest.mark.parametrize("scene", [*STATES, "card", "key panel", "switched off", "planned", "scrolled up"])
def test_f02_contrast(page: Page, scene: str) -> None:
    if scene in ("planned", "scrolled up"):
        prepare(page, scene)
    else:
        send(page, *conversation(), state(scene if scene in STATES else "approval"))
    if scene == "card":
        send(page, long_card() | {"remember_label": "Yes, and always allow"})
    if scene == "key panel":
        send(page, KEY_PANEL)
    if scene == "switched off":
        send(page, state("idle"), {"type": "mic", "state": "loading"}, {"type": "voice", "on": False}, {"type": "can_stop", "on": False})
    settle(page, 0.3)
    result = page.run(CONTRAST)
    assert result["bad"] == [] and result["looked"] > 40


def test_f02_the_selection(page: Page) -> None:
    send(page, *conversation())
    colours = page.run('(s => [s.backgroundColor, s.color])(getComputedStyle(document.querySelector("#log p, #log div"), "::selection"))')
    assert colours[0] == "rgb(29, 90, 117)" and colours[1] in ("rgb(220, 232, 242)", "rgba(0, 0, 0, 0)")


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
    first, second = build_page(), build_page()
    nonces = []
    for html in (first, second):
        ((nonce),) = re.findall(r"'nonce-([\w-]{22})'", policy_of(html))
        assert policy_of(html) == (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; "
                                   "form-action 'none'")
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


@pytest.mark.parametrize("name", ["page.html", "page.js"])
def test_f04_forbidden_constructs(name: str) -> None:
    text = (PROGRAM / "jarvis" / "ui" / name).read_text(encoding="utf-8")
    forbidden = ["innerHTML", "outerHTML", "insertAdjacentHTML", r"document\.write", r"\beval\b", r"new\s+Function", r"\bFunction\s*\(", r"<a\b", r"<form\b",
                 r"target\s*=\s*[\"']", r"window\.open", r"\blocation\b\s*(=|\.(href|assign|replace))", "srcdoc", "createContextualFragment", "DOMParser",
                 "javascript:", r"set(Timeout|Interval)\(\s*[\"'`]", r"\s(on[a-z]+)\s*=\s*[\"']", r"setAttribute\(\s*[\"']on", "setHTMLUnsafe",
                 r"\bimport\s*\("]
    assert [f for f in forbidden if re.search(f, text)] == []


def test_f04_no_address_in_the_page() -> None:
    """The page loads nothing, so no address may stand in its files but the one of the key page, which Python opens."""
    for name in ("page.html", "page.js", "page.css"):
        text = (PROGRAM / "jarvis" / "ui" / name).read_text(encoding="utf-8")
        assert set(re.findall(r"https?://[\w./-]+", text)) <= {"http://www.w3.org/2000/svg", "https://platform.claude.com/keys/api-keys"}, name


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
    assert (heading["weight"], heading["size"], heading["line"]) == (600, "15px", "22.5px")
    assert [styles(page, w)["inside"].count("li") for w in ("first", "second level", "third level", "another", "one", "two point one")] == [1, 2, 3, 1, 1, 2]
    assert "ol" in styles(page, "two point one")["inside"] and "ul" in styles(page, "third level")["inside"]
    assert "table" in styles(page, "a.txt")["inside"] and "blockquote" in styles(page, "A quote.")["inside"]
    assert (styles(page, "Here is")["size"], styles(page, "Here is")["line"]) == ("18px", "27px")
    assert (styles(page, "Some text with")["size"], styles(page, "Some text with")["line"]) == ("15px", "22.5px")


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
    took = page.run("""text => { const from = performance.now();
      jarvis.receive([{type: "reply_open", time: "1"}, {type: "reply_text", text}, {type: "reply_close", note: ""}]); return performance.now() - from; }""", text)
    more = page.run("(() => { const from = performance.now(); return new Promise(done => setTimeout(() => done(performance.now() - from), 120)); })()")
    assert took < 1000 and more < 1000


# ---------------------------------------------------------------------------------------------------------------------
# F10 and F11: the reactor
# ---------------------------------------------------------------------------------------------------------------------

REACTOR = r"""(() => {
  const svg = document.querySelector('svg[viewBox="-120 -120 240 240"]');
  const hex = c => { const n = (c.match(/[\d.]+/g) || []).map(Number); return n.length < 3 ? c : "#" + n.slice(0, 3).map(x => Math.round(x).toString(16).padStart(2, "0")).join("").toUpperCase(); };
  return [...svg.querySelectorAll("path, circle, line")].map(e => {
    const s = getComputedStyle(e), b = e.getBBox(), x = b.x + b.width / 2, y = b.y + b.height / 2;
    let opacity = 1, group = null;
    for (let p = e; p !== svg; p = p.parentElement) { opacity *= Number(getComputedStyle(p).opacity); if (!group && p.tagName === "g") group = p; }
    return {tag: e.tagName, radius: e.tagName === "circle" ? e.r.baseVal.value : Math.hypot(x, y), angle: (Math.atan2(x, -y) * 180 / Math.PI + 360) % 360,
            width: parseFloat(s.strokeWidth), colour: hex(s.stroke), group: [...svg.querySelectorAll("g")].indexOf(group), opacity, scale: e.getScreenCTM().a / svg.getScreenCTM().a,
            shown: e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})};
  });
})()"""
UNLIT = "#17303F"


class Reactor:
    """The drawing taken apart by radius and stroke, as 8.4 describes it, because its elements have no fixed ids."""

    def __init__(self, page: Page) -> None:
        self.parts = page.run(REACTOR)
        thick = [p for p in self.parts if p["tag"] == "path" and p["width"] == 12 and abs(p["radius"] - 77) < 1]
        groups = {g: [p for p in thick if p["group"] == g] for g in {p["group"] for p in thick}}
        (self.level,) = [ps for ps in groups.values() if len(ps) == 40]
        (self.chase,) = [ps for ps in groups.values() if len(ps) == 5]

    def at(self, radius: float, width: float) -> list[dict[str, Any]]:
        return [p for p in self.parts if p["tag"] in ("path", "circle") and abs(p["radius"] - radius) < 12 and p["width"] == width]

    @property
    def lit(self) -> list[float]:
        return sorted(p["angle"] for p in self.level if p["colour"] != UNLIT)


RINGS = (40_000, 60_000, 90_000)            # the times of one turn


def animations(page: Page) -> list[list[float]]:
    """The time of one turn and the speed of everything in the reactor that can move. A speed of 0 is standing still."""
    return page.run("""document.getAnimations().filter(a => a.effect.target.closest("svg") && a.effect.target.checkVisibility({checkOpacity: true}))
        .map(a => [a.effect.getTiming().duration, a.playState === "running" ? a.playbackRate : 0])""")


@pytest.mark.parametrize("name", STATES)
def test_f10_states(page: Page, name: str) -> None:
    word, signal, speed, ring = STATES[name]
    send(page, state(name, "A hint for a test."), {"type": "level", "value": 7})
    settle(page, 0.3)
    assert page.run('[document.body.dataset.state, document.getElementById("word").textContent, document.getElementById("hint").textContent]') == [
        name, word, "A hint for a test."]
    red, green, blue = (int(signal[i:i + 2], 16) for i in (1, 3, 5))
    assert page.run('getComputedStyle(document.getElementById("word")).color') == f"rgb({red}, {green}, {blue})"
    r = Reactor(page)
    expected = {"dark": 0, "chase": 0, "full": 40, "level": 14}[ring]
    assert len(r.lit) == expected and {p["colour"] for p in r.level} <= {UNLIT, signal}
    assert all(p["shown"] is (ring == "chase") for p in r.chase)
    if ring == "chase":
        assert {p["colour"] for p in r.chase} == {signal}
    (disc,) = [p for p in r.parts if p["tag"] == "circle" and p["radius"] == 40]
    assert disc["opacity"] == pytest.approx(0.55 if name in ("starting", "no_key", "idle") else 1, abs=0.01)
    assert {p["colour"] for p in r.at(102, 5)} == {signal, QUIET[signal]} and {p["colour"] for p in r.at(59, 2)} == {QUIET[signal]}
    assert {p["colour"] for p in r.at(92, 1.5)} == {signal}
    running = animations(page)
    turning = {duration: rate for duration, rate in running if duration in RINGS}
    assert turning == ({duration: speed for duration in RINGS} if speed else {d: 0 for d in turning})
    assert ([rate for duration, rate in running if duration == 1400] != []) is (ring == "chase")


@pytest.mark.parametrize("name", STATES)
def test_f10_the_rings_on_battery(page: Page, name: str) -> None:
    """At idle they stand still, because turning costs a tenth of a core all day. While Jarvis works they turn as always (8.4)."""
    speed = STATES[name][2]

    def shows(*events: dict[str, Any]) -> set[float]:
        send(page, *events)
        return {rate for duration, rate in animations(page) if duration in RINGS}

    def status(battery: str) -> dict[str, Any]:
        return {"type": "status", "time": "14:32", "battery": battery, "cpu": "12%", "memory": "6.1 of 7.7 GB", "cost": "$0.04"}

    on_battery = 0 if name == "idle" else speed
    assert shows(status("82%"), state(name)) == {on_battery}
    assert shows(status("81%, charging")) == {speed}
    assert shows(status("7%")) == {on_battery}
    assert shows(status("none")) == {speed}, "a PC without a battery"
    assert shows(status("100%"), state("thinking")) == {STATES["thinking"][2]}
    assert shows(state(name)) == {on_battery}
    assert shows(status("100%, charging")) == {speed}


@pytest.mark.parametrize("name", ["listening", "speaking"])
@pytest.mark.parametrize("value", [0, 1, 2, 10, 19, 20])
def test_f10_levels(page: Page, name: str, value: int) -> None:
    """Level n lights n segments up each side from the bottom, and the disc grows with it."""
    send(page, state(name), {"type": "level", "value": 13}, {"type": "level", "value": value})
    settle(page, 0.3)
    r = Reactor(page)
    away = [180 - a for a in r.lit]
    assert len([a for a in away if a > 0]) == len([a for a in away if a < 0]) == value
    dark = [abs(180 - p["angle"]) for p in r.level if p["colour"] == UNLIT]
    assert not away or not dark or max(map(abs, away)) <= min(dark) + 3.1
    (disc,) = [p for p in r.parts if p["tag"] == "circle" and p["radius"] == 40]
    assert disc["scale"] == pytest.approx(0.92 + 0.008 * value, abs=0.002)


def test_f10_a_late_level_lights_nothing(page: Page) -> None:
    send(page, state("listening"), {"type": "level", "value": 20}, state("idle"))
    send(page, {"type": "level", "value": 15})
    settle(page, 0.3)
    assert Reactor(page).lit == []


def test_f10_the_drawing(page: Page) -> None:
    r = Reactor(page)
    assert page.run('document.querySelector(\'svg[viewBox="-120 -120 240 240"]\').getAttribute("aria-hidden")') == "true"
    ticks = [p for p in r.parts if p["tag"] == "line"]
    assert len(ticks) in (0, 60)        # they may also be drawn as one or two paths
    outer = sorted(r.at(102, 5), key=lambda p: p["angle"])
    assert len(outer) == 24 and len([p for p in outer if p["colour"] == STATES["idle"][1]]) == 3
    assert len(r.at(92, 1.5)) == 3 and len(r.at(59, 2)) == 6
    angles = sorted(p["angle"] for p in r.level)
    assert all(b - a == pytest.approx(9, abs=0.2) for a, b in zip(angles, angles[1:]))
    chase = sorted(p["angle"] for p in r.chase)
    gaps = [(b - a) % 360 for a, b in zip(chase, chase[1:] + chase[:1])]
    assert sorted(round(g) for g in gaps) == [9, 9, 9, 9, 324]
    steps = page.run("""document.getAnimations().map(a => [a.effect.getTiming().duration, getComputedStyle(a.effect.target).animationTimingFunction])""")
    assert {(d, f.replace(", end", "").replace(", jump-end", "")) for d, f in steps if d in (60_000, 40_000, 90_000)} == {
        (60_000, "steps(900)"), (40_000, "steps(600)"), (90_000, "steps(1350)")}


@pytest.mark.parametrize("name", STATES)
def test_f11_reduced_motion(edge: HeadlessEdge, tmp_path: Path, name: str) -> None:
    page = new_page(edge)
    page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    show(page, tmp_path)
    send(page, *conversation(), state(name))
    settle(page, 0.3)
    assert page.run('document.getAnimations().filter(a => a.playState === "running").length') == 0
    r = Reactor(page)
    assert all(p["shown"] is (name == "thinking") for p in r.chase)
    page.close()


def test_f11_the_level_changes_four_times_a_second(edge: HeadlessEdge, tmp_path: Path) -> None:
    page = new_page(edge)
    page.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    show(page, tmp_path)
    send(page, state("speaking"))
    changes = page.run("""(async () => {
      const ring = [...document.querySelectorAll('svg[viewBox="-120 -120 240 240"] path')].filter(p => getComputedStyle(p).strokeWidth === "12px");
      const lit = () => ring.filter(p => getComputedStyle(p).stroke !== "rgb(23, 48, 63)").length;
      let last = lit(), changes = 0;
      const until = performance.now() + 3000;
      for (let n = 0; performance.now() < until; n++) {
        jarvis.receive([{type: "level", value: n % 21}]);
        await new Promise(done => setTimeout(done, 40));
        const now = lit(); if (now !== last) changes++; last = now;
      }
      return changes;
    })()""")
    assert 6 <= changes <= 13
    page.close()


# ---------------------------------------------------------------------------------------------------------------------
# Measures, fonts and names of 8.2, 8.3 and 8.7
# ---------------------------------------------------------------------------------------------------------------------

def look(page: Page, selector: str) -> dict[str, Any]:
    return page.run("""s => { const e = document.querySelector(s), c = getComputedStyle(e), r = e.getBoundingClientRect();
      return {font: c.fontFamily.split(",")[0].replace(/"/g, ""), size: parseFloat(c.fontSize), line: parseFloat(c.lineHeight), weight: Number(c.fontWeight),
              colour: c.color, ground: c.backgroundColor, corner: c.borderTopLeftRadius, width: r.width, height: r.height, left: r.left, top: r.top}; }""", selector)


@pytest.mark.parametrize("size, word, reactor", [("normal", (22, 28), 264), ("small", (18, 24), 148), ("large", (22, 28), 264)])
def test_f01_measures(edge: HeadlessEdge, tmp_path: Path, size: str, word: tuple[int, int], reactor: int) -> None:
    page = new_page(edge, size)
    show(page, tmp_path)
    send(page, *conversation(), state("idle"))
    settle(page)
    width, _ = SIZES[size]
    assert (look(page, "#word")["size"], look(page, "#word")["line"], look(page, "#word")["font"]) == (*word, "Bahnschrift")
    svg = look(page, 'svg[viewBox="-120 -120 240 240"]')
    assert (svg["width"], svg["height"]) == (reactor, reactor)
    assert (look(page, "#hint")["size"], look(page, "#hint")["line"]) == (13, 18) and look(page, "#hint")["width"] <= 248
    for name in ("#send", "#stop", "#mic", "#voice"):
        button = look(page, name)
        assert button["height"] == 40 and button["width"] >= 72 and button["corner"] == "3px"
        assert (button["size"], button["line"], button["weight"], button["font"]) == (13, 18, 600, "Bahnschrift")
    box = look(page, "#input")
    assert box["height"] == 40 and (box["size"], box["line"], box["font"], box["ground"]) == (15, 22.5, "Segoe UI", "rgb(11, 21, 32)")
    assert look(page, "#send")["ground"] == "rgb(79, 216, 255)" and look(page, "#send")["colour"] == "rgb(4, 32, 43)"
    conversation_width = width - (296 + 272 if width >= 960 else 248)
    assert look(page, "#log")["left"] == 0 and abs(look(page, "#log")["width"] - conversation_width) <= 1
    assert look(page, "#new")["height"] == 28
    send(page, long_card())
    panel = look(page, "#card")
    assert abs(panel["width"] - conversation_width) <= 1 and panel["top"] == 40
    assert (look(page, "#card-title")["size"], look(page, "#card-title")["line"], look(page, "#card-title")["weight"]) == (18, 25, 600)
    assert look(page, "#card-yes")["ground"] == "rgb(255, 181, 71)" and look(page, "#card-yes")["colour"] == "rgb(42, 23, 0)"
    assert page.run("(r => r.bottom <= innerHeight)(document.getElementById('card-yes').getBoundingClientRect())")
    page.close()


def test_f01_the_input_grows_to_five_lines(page: Page) -> None:
    page.click("#input")
    for lines in range(1, 9):
        page.type("line" if lines == 1 else "\nline")
        settle(page, 0.02)
        assert look(page, "#input")["height"] == pytest.approx(min(40 + (lines - 1) * 22.5, 128), abs=5.6)
    assert look(page, "#input")["height"] == 128
    send(page, {"type": "accepted"})
    settle(page, 0.05)
    assert page.run('document.getElementById("input").value') == "" and look(page, "#input")["height"] == 40


def test_names_for_screen_readers(page: Page) -> None:
    send(page, *conversation(), state("idle"))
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
    for words in ("Conversation", "New conversation", "Activity", "Send", "Stop", "Connect Jarvis to Claude", "Your key", "Open the key page", "Save key",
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
    """For the page time passes as fast as it can. Afterwards it stands still."""
    seen = len(page.events)
    page.call("Emulation.setVirtualTimePolicy", policy="advance", budget=seconds * 1000)
    page.wait_event("Emulation.virtualTimeBudgetExpired", 30, after=seen)


def test_a_start_that_stands_still(edge: HeadlessEdge, tmp_path: Path) -> None:
    """The notice `slow-start` of 10.2. The page has its words itself, because nothing may come from Python any more."""
    words = "Jarvis is taking much longer than usual to get ready. If it isn't ready in another minute, close it and start it again."
    told = "[...document.querySelectorAll('#notices .notice p')].map(p => p.textContent)"
    for in_time in (False, True):
        page = new_page(edge)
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
