"""A page for trying out the hands, in an Edge with a profile of its own. It writes down everything that arrives there."""
from __future__ import annotations

import json
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
FLAGS = (
    "--no-first-run", "--no-default-browser-check", "--window-size=900,700",
    # Otherwise the page is hidden from Windows whenever the owner's screen is dark.
    "--disable-features=CalculateNativeWinOcclusion",
    # Nothing goes to the internet, neither from the page nor from Edge itself.
    "--disable-background-networking", "--disable-component-update", "--disable-sync", "--disable-extensions",
    "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1 , EXCLUDE localhost , EXCLUDE *.localhost",
)

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Hands test</title><style>
body { font: 15px sans-serif } [contenteditable] { border: 1px solid; min-height: 30px } #chats li { cursor: pointer }
#talk { height: 90px; overflow-y: scroll; border: 1px solid }</style></head><body>
<h1>Test page</h1>
<h2>Asha</h2>
<div id="talk" tabindex="0" role="region" aria-label="Talk"></div>
<p><button id="send">Send</button> <button id="play" aria-label="Play">&#9654;</button>
<button id="nameless"><svg width="20" height="20"><circle cx="10" cy="10" r="8"/></svg></button>
<button id="twice" ondblclick="1">Save</button>
<span role="button" tabindex="0" id="divbutton">Delete chat</span> <span id="plain" style="cursor:pointer">A text without a role</span>
<button id="off" disabled>Undo</button> <button id="away" onclick="this.remove()">Goes away</button>
<button id="slow" onclick="setTimeout(() => say.textContent = 'Now it is there', 800)">Slow answer</button>
<a href="/next" id="next">Next</a> <a href="http://second.localhost:PORT/next" id="other">Other site</a>
<button id="popup" onclick="window.open('/next', '', 'width=500,height=400')">New window</button></p>
<p id="say">Nothing yet</p>
<form id="form" method="post" action="/form" target="answer">
<input id="name" name="name" aria-label="Name"> <input id="pw" name="pw" type="password" aria-label="Password" value="hunter2">
<input id="card" name="card" aria-label="Card number" value="4111 1111 1111 1111"> <input id="code" name="code" aria-label="Code">
<input id="pincode" name="pincode" aria-label="PIN code" value="110001"> <input id="about" name="about" aria-label="About you" value="An old text">
<textarea id="notes" name="notes" aria-label="Notes"></textarea>
<select id="colour" name="colour" aria-label="Colour"><option>Red</option><option>Blue</option><option>Green</option></select>
<input id="town" name="town" aria-label="Town" list="towns"><datalist id="towns"><option>Pune<option>Delhi</datalist>
<label><input type="checkbox" id="remember" name="remember"> Remember me</label>
<label><input type="radio" name="size" value="small" id="small"> Small</label> <label><input type="radio" name="size" value="large" id="large"> Large</label>
<input id="loud" name="loud" type="range" aria-label="Loudness" value="50"> <input id="count" name="count" type="number" aria-label="Count" value="2">
<button id="submit">Submit</button></form><iframe name="answer" hidden></iframe>
<input id="search" type="search" aria-label="Search">
<div id="msg" contenteditable="true" role="textbox" aria-multiline="true" aria-label="Type a message"></div>
<div id="deaf" contenteditable="true" role="textbox" aria-multiline="true" aria-label="Write here"></div> <span id="heard">0 letters</span>
<label><input type="checkbox" id="robot"> I'm not a robot</label>
<button id="ask" onclick="say.textContent = confirm('Delete 3 chats?') ? 'Deleted' : 'Kept'">Clear chats</button>
<button id="own" onclick="dialog.showModal()">Share</button> <input type="file" id="file" aria-label="Choose a photo">
<dialog id="dialog" aria-label="Share with"><button class="who">Ravi</button> <button onclick="dialog.close()">Cancel</button></dialog>
<h2>Chats</h2><ul id="chats" role="listbox" aria-label="Chat list"></ul>
FRAMES
<div id="many"></div>
<script>
const say = document.getElementById("say"), log = entry => fetch("/log", {method: "POST", body: JSON.stringify(entry)});
for (const kind of ["click", "input", "change", "keydown", "focusin", "submit"]) document.addEventListener(kind, event => {
  const it = event.target;
  log({kind, id: it.id || it.textContent.slice(0, 30) || it.tagName, trusted: event.isTrusted, key: event.key || "", checked: !!it.checked,
    value: kind === "keydown" ? event.key : String(it.value ?? it.innerText ?? "").slice(0, 400)}); }, true);
for (const name of ["Asha 10:32 See you at five", "Ravi 10:20 ok bhai", "Meera 09:58 photo"]) {
  const row = chats.appendChild(document.createElement("li")); row.textContent = name; row.setAttribute("role", "option"); row.tabIndex = 0;
  row.onclick = () => { for (const other of chats.children) other.setAttribute("aria-selected", other === row); say.textContent = "Open: " + name.split(" ")[0]; };
}
chats.children[0].setAttribute("aria-selected", "true");
send.onclick = () => { talk.append(msg.innerText || document.getElementById("name").value, document.createElement("br")); msg.innerText = ""; log({kind: "sent", id: "send", value: talk.innerText}); };
document.getElementById("msg").addEventListener("keydown", event => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); send.click(); } });
deaf.addEventListener("beforeinput", () => heard.textContent = deaf.innerText.length + 1 + " letters");
talk.innerHTML = Array.from({length: 60}, (_, n) => `<div>Old message ${n}</div>`).join("");
many.innerHTML = Array.from({length: 150}, (_, n) => `<div><a href="#l${n}">Message ${n} from somebody</a> <button>Reply ${n}</button> <span>12:0${n % 10}</span></div>`).join("");
</script></body></html>"""
FRAMES = """<iframe title="Help" src="http://other.localhost:PORT/other"></iframe>
<iframe title="Pay here" src="http://bank.localhost:PORT/bank"></iframe><iframe title="Editor" srcdoc="<p>Text of the editor</p><button>Bold</button>"></iframe>"""
# What a form sends besides its texts, two editors for code, and a mail whose title and address change while it is saved.
ANSWERS = """<!doctype html><title>Answers</title><h1>Your feedback</h1>
<textarea class="inputarea monaco-mouse-cursor-text" aria-label="Code">x = 1</textarea>
<div class="cm-content cm-lineWrapping" contenteditable="true" role="textbox" aria-multiline="true" aria-label="Script" style="min-height: 20px"></div>
<fieldset><legend>How do you like it?</legend><label><input type="radio" name="like"> Four</label> <label><input type="radio" name="like" checked> Five</label></fieldset>
<div role="radiogroup" aria-label="Size"><span role="radio" aria-checked="true" tabindex="0">Large</span> <span role="radio" aria-checked="false" tabindex="0">Small</span></div>
<select aria-label="City"><option>Pune</option><option>Delhi</option></select> <input type="range" aria-label="How likely" value="8" max="10">
<label><input type="checkbox" checked> Send me a copy</label> <label><input type="checkbox"> Tell others</label> <input type="file" id="photo" aria-label="Your photo"> <button>Submit</button>
<p><button onclick="mail.ariaLabel = 'Draft saved'">One</button> <button onclick="letter.textContent = 'Hello all'">Three</button>
<button onclick="mail.ariaLabel = 'Plan'; history.replaceState(null, '', '/answers?compose=17a')">Two</button></p>
<div role="dialog" aria-label="New Message" id="mail"><input aria-label="To" value="asha@example.com"> <input aria-label="Subject" value="Plan">
<div id="letter" contenteditable="true" role="textbox" aria-multiline="true" aria-label="Message Body">Hello<div>See you</div></div>
<button onclick="sent.textContent += ' sent'">Send</button></div><p id="sent">Mails:</p>
<script>const data = new DataTransfer(); data.items.add(new File(["x"], "beach.jpg")); photo.files = data.files;</script>"""
OTHERS = {
    "/answers": ANSWERS,
    "/next": "<title>Second page</title><h1>Another page</h1><p>You came here</p><button>Go on</button><a href='/'>Back</a>",
    "/other": "<title>Help</title><p>Help from another site</p><button>Call me</button>",
    "/bank": "<title>Bank</title><p>Your balance is 5</p><button>Pay the bank</button>",
    "/empty": "<title>Empty</title>",
}


class TestPage:
    """The server. entries: what the page has reported, forms: what was sent off."""

    __test__ = False

    def __init__(self, frame_delay: float = 0.0) -> None:
        self.entries: list[dict[str, Any]] = []
        self.forms: list[dict[str, str]] = []
        self.frame_delay = frame_delay
        page = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.answer(page.html(urlsplit(self.path).path, urlsplit(self.path).query))

            def do_POST(self) -> None:
                data = self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8")
                if self.path == "/log":
                    page.entries.append(json.loads(data))
                else:
                    page.forms.append({name: values[0] for name, values in parse_qs(data).items()})
                self.answer("ok")

            def answer(self, text: str) -> None:
                body = text.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: object) -> None: ...

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_port
        self.url = f"http://127.0.0.1:{self.port}/"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def html(self, path: str, query: str) -> str:
        if path != "/":
            if path in ("/other", "/bank"):
                time.sleep(self.frame_delay)
            return OTHERS.get(path, "")
        return PAGE.replace("FRAMES", FRAMES if query == "frames" else "").replace("PORT", str(self.port))

    def told(self, kind: str, target: str = "") -> list[dict[str, Any]]:
        return [entry for entry in self.entries if entry["kind"] == kind and target in ("", entry["id"])]

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


def open_edge(url: str, profile: Path, *more: str) -> subprocess.Popen[bytes]:
    """As an app window, on the desktop of this program."""
    return subprocess.Popen([EDGE, f"--user-data-dir={profile}", *FLAGS, *more, f"--app={url}"])
