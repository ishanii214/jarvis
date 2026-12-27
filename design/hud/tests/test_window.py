"""The real program with its window hidden, driven over DevTools: checks A1 to A6, A8, A11, A12, A15, A16, F3, F6, F7, F14, F18, F20 and F21."""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psutil
import pytest
from PIL import Image

import program as programs
from devtools import Page, ScriptError
from fake_claude import FakeClaude
from fake_elevenlabs import FakeElevenLabs
from helpers import PROGRAM, command_line, wait_until
from limits import PATIENCE
from office import para, word
from page_tools import METHODS
from program import PYTHON, PYTHONW, Desktop, Program, family, free_port, switches

pytestmark = pytest.mark.window


# ---------------------------------------------------------------------------------------------------------------------
# A1 to A6: starting
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cold", [True, False], ids=["cold", "warm"])
def test_a01_and_a02_ready_and_typing_while_it_loads(program: Callable[..., Program], fake: FakeClaude, cold: bool) -> None:
    """Cold is the first start after the PC was off, before there is a pack (2.5)."""
    p = program(pack=False, TRIAL_COLD="6") if cold else program()
    page = p.ready()
    assert time.monotonic() - p.began < 15 * PATIENCE
    page.run('document.getElementById("input").focus()')
    page.type("say good morning")
    typed, state = page.run('[document.getElementById("input").value, document.body.dataset.state]')
    assert typed == "say good morning" and (state == "starting" or not cold)
    page.key("Enter")
    page.wait('document.getElementById("input").value === ""', seconds=2)
    p.until_state("idle")
    page.wait('document.getElementById("log").innerText.trim().endsWith("good morning")')
    assert p.log_text().count("say good morning") == 1
    asked = [r for r in fake.requests if r["path"].startswith("/v1/messages")]
    assert len(asked) == 1


def test_a03_without_a_key(program: Callable[..., Program], fake: FakeClaude) -> None:
    p = program(key=False, pack=False)
    p.ready()
    p.until_state("no_key")
    assert p.page.run('document.getElementById("key-panel").checkVisibility()')
    time.sleep(3)
    assert fake.requests == [] and p.page.run("document.body.dataset.state") == "no_key"


def test_a04_the_first_run_in_the_window(program: Callable[..., Program], fake: FakeClaude) -> None:
    p = program(key=False, pack=False)
    page = p.ready()
    p.until_state("no_key")
    page.click("#key-input")
    page.type(fake.key)
    page.click("#key-save")
    page.wait('!document.getElementById("key-panel").checkVisibility()', seconds=120)
    p.until_state("idle")
    p.send("say hello")
    page.wait('document.getElementById("log").innerText.trim().endsWith("hello")')
    assert (p.root / ".env").read_text().strip() == f"ANTHROPIC_API_KEY={fake.key}"


def test_a06_a_key_in_windows_never_reaches_a_test_server(program: Callable[..., Program], fake: FakeClaude) -> None:
    p = program(key=False, pack=False, ANTHROPIC_API_KEY="sk-ant-wrong-key-for-a-test-0000000000")
    p.ready()
    p.until_state("no_key")
    time.sleep(3)
    assert fake.requests == []


def test_a08_a_damaged_file(program: Callable[..., Program], tmp_path: Path) -> None:
    data = tmp_path / "one" / "root" / "data"
    data.mkdir(parents=True)
    (data / "memory.json").write_text("{broken")
    p = program()
    page = p.ready()
    p.until_state("idle")
    page.wait('document.getElementById("notices").innerText.includes("The file with your remembered facts was damaged.")')
    (aside,) = [f for f in data.iterdir() if f.name.startswith("memory.json.damaged-")]
    assert aside.read_text() == "{broken" and aside.name in page.run('document.getElementById("notices").innerText')
    p.send("say hello")
    page.wait('document.getElementById("log").innerText.trim().endsWith("hello")')


def test_g05_a_document_and_a_picture(program: Callable[..., Program], fake: FakeClaude) -> None:
    """Scripts of their own read them, which have to be found while everything else comes out of the pack (2.5)."""
    p = program()
    documents = p.root / "home" / "Documents"
    documents.mkdir(parents=True, exist_ok=True)
    word(documents / "a.docx", para("The rent is 900 euros."))
    Image.new("RGB", (60, 30), "red").save(documents / "b.png")
    p.ready()
    p.until_state("idle")
    for name, wanted in (("a.docx", "The rent is 900 euros."), ("b.png", "(picture, 60 x 30)")):
        before = len(fake.requests)
        p.send("call read_file " + json.dumps({"path": f"Documents\\{name}"}))
        wait_until(lambda: len(fake.requests) >= before + 2, 40, "the request with the result")
        (result,) = [part for part in fake.requests[-1]["body"]["messages"][-1]["content"] if part["type"] == "tool_result"]
        assert not result.get("is_error") and wanted in json.dumps(result["content"]), str(result)[:600]
        assert (name == "b.png") is any(part["type"] == "image" for part in result["content"] if isinstance(part, dict))
        p.until_state("idle")
    assert p.close()[0] == 0 and p.left() == [] and p.errors == ""


def test_a_file_and_an_earlier_conversation(program: Callable[..., Program], fake: FakeClaude) -> None:
    """A file gets from the page to Python in pieces of a megabyte. Only the real window shows whether it takes them."""
    p = program()
    page = p.ready()
    p.until_state("idle")
    page.run("""(() => { const files = new DataTransfer(), box = document.getElementById("files");
                files.items.add(new File(["The rent is 900 euros. ".repeat(200000)], "lease.txt", {type: "text/plain"}));
                box.files = files.files; box.dispatchEvent(new Event("change")); })()""")
    page.wait('document.querySelector("#attached li")?.dataset.state === "ready"', seconds=40)
    work = p.root / "data" / "work"
    (kept,) = work.rglob("lease.txt")
    assert kept.read_bytes() == b"The rent is 900 euros. " * 200_000
    p.send("say Got it.")
    page.wait('document.getElementById("log").innerText.trim().endsWith("Got it.")')
    p.until_state("idle")
    about, said = asked_last(fake)[-1]["content"][1:]
    assert "The rent is 900 euros." in about["text"] and said["text"] == "say Got it."
    page.click("#new")
    page.wait('!document.getElementById("log").innerText.includes("Got it.")')
    p.close()
    again = program()
    page = again.ready()
    again.until_state("idle")
    assert not list(work.rglob("lease.txt")), "the copies are gone"
    page.key("h", ctrl=True)
    page.wait('document.querySelector("#talks-list .open")?.checkVisibility()')
    page.click("#talks-list .open")
    page.wait('document.getElementById("log").innerText.includes("Got it.") && !document.getElementById("talks-panel").checkVisibility()')
    again.send("say Still here.")
    page.wait('document.getElementById("log").innerText.trim().endsWith("Still here.")')
    assert [m["role"] for m in asked_last(fake)] == ["user", "assistant", "user"]
    again.until_state("idle")
    assert again.close()[0] == 0 and again.left() == [] and again.errors == ""


def asked_last(fake: FakeClaude) -> list[dict[str, Any]]:
    """The messages of the owner's last request, not of one that only gets the next one ready."""
    return [r["body"] for r in fake.requests if r["path"].startswith("/v1/messages") and r["body"].get("max_tokens", 1) > 1][-1]["messages"]


# ---------------------------------------------------------------------------------------------------------------------
# A11: only one at a time
# ---------------------------------------------------------------------------------------------------------------------

def test_a11_a_second_start(program: Callable[..., Program]) -> None:
    first = program()
    first.ready()
    first.until_state("idle")
    second = program()
    began = time.monotonic()
    assert second.process.wait(20 * PATIENCE) == 0 and time.monotonic() - began < 8 * PATIENCE
    first.send("say still here")
    first.page.wait('document.getElementById("log").innerText.trim().endsWith("still here")')
    other = program("two")
    other.ready()
    other.until_state("idle")
    first.send("say both run")
    first.page.wait('document.getElementById("log").innerText.trim().endsWith("both run")')
    assert first.process.poll() is None and other.process.poll() is None


def test_a11_two_starts_at_once(program: Callable[..., Program]) -> None:
    """An owner who doesn't see anything yet double-clicks again. Either of the two may be the first (2.5)."""
    both = [program(), program()]
    wait_until(lambda: any(p.process.poll() is not None for p in both), 40, "the end of one of them")
    [over] = [p for p in both if p.process.poll() is not None]
    [stays] = [p for p in both if p is not over]
    assert over.process.returncode == 0, over.errors
    stays.ready()
    stays.until_state("idle")
    stays.send("say only me")
    stays.page.wait('document.getElementById("log").innerText.trim().endsWith("only me")')
    assert stays.close()[0] == 0


# ---------------------------------------------------------------------------------------------------------------------
# A12: closing the window
# ---------------------------------------------------------------------------------------------------------------------

# What the owner asks for themselves is done without a card. This one always has one.
ASKED_ABOUT = 'call run_powershell {"script": "Get-Date", "purpose": "x"}'


@pytest.mark.parametrize("while_", ["idle", "starting", "slow", "headers", "card", "hang", "speaking"])
def test_a12_closing_the_window(program: Callable[..., Program], fake: FakeClaude, while_: str) -> None:
    p = program()
    page = p.ready()
    if while_ != "starting":
        p.until_state("idle")
    if while_ == "slow":
        p.send("play slow")
        page.wait('document.getElementById("log").innerText.includes("001")')
    elif while_ == "headers":
        p.send("play headers")
        fake.wait(lambda: any(r["path"].startswith("/v1/messages") for r in fake.requests))
    elif while_ == "card":
        p.send(ASKED_ABOUT)
        page.wait('document.getElementById("card").checkVisibility()')
    elif while_ == "hang":
        p.send('call build_skill {"request": "Count words, please. build:hang"}')
        page.wait('document.getElementById("card").checkVisibility()', seconds=60)
        page.run("new Promise(done => setTimeout(done, 800))")
        page.click("#card-yes")
        wait_until(lambda: any("jarvis-hang-test" in command_line(q) for q in p.processes()), 120, "the second process of the skill")
    elif while_ == "speaking":
        p.send("Tell me a story")
        p.until_state("speaking")
    code, seconds = p.close()
    assert code == 0, f"exit code {code & 0xFFFFFFFF:#x}"
    assert seconds < 5 * PATIENCE
    assert p.left() == []


@pytest.mark.parametrize("while_", ["late", "speaking"])
def test_h23_closing_the_window(program: Callable[..., Program], fake: FakeClaude, eleven: FakeElevenLabs, tmp_path: Path, while_: str) -> None:
    """With ElevenLabs: while Jarvis waits for a sentence, and in the middle of one."""
    root = tmp_path / "one" / "root"
    (root / "data").mkdir(parents=True)
    (root / "data" / "settings.json").write_text('{"voice_id": "voice000000000000003", "voice_name": "Arthur"}')
    (root / ".env").write_text(f"ANTHROPIC_API_KEY={fake.key}\nELEVENLABS_API_KEY={eleven.key}\n")
    p = program(key=False, JARVIS_ELEVENLABS_URL=eleven.url)
    page = p.ready()
    page.wait('document.getElementById("voice-name").textContent === "Arthur"', seconds=90)
    p.until_state("idle")
    if while_ == "late":
        eleven.plan("speak", "late")
    p.send("Tell me a story")
    if while_ == "late":
        eleven.wait(lambda: len(eleven.of("speak")) == 1, 20)
    else:
        p.until_state("speaking")
    code, seconds = p.close()
    assert code == 0, f"exit code {code & 0xFFFFFFFF:#x}"
    assert seconds < 5 * PATIENCE and p.left() == [] and eleven.key not in p.logs()


def test_a12_starting_again_at_once(program: Callable[..., Program], fake: FakeClaude) -> None:
    """The browser processes of a closed window live on for some seconds and hold the folder that the next window needs."""
    for text in ("first", "second", "third"):
        p = program()
        page = p.ready()
        p.send(f"say {text}")
        page.wait('text => document.getElementById("log").innerText.trim().endsWith(text)', text, seconds=180)
        assert p.close()[0] == 0
    assert "error" not in p.logs().lower()


# ---------------------------------------------------------------------------------------------------------------------
# F20: the page's process ends, as Windows does it when memory runs out
# ---------------------------------------------------------------------------------------------------------------------

GONE = "Jarvis's window has stopped working. Start Jarvis again."


def kill_page(p: Program) -> float:
    """Ends the process that draws the page of this Jarvis, and of no other program. Gives back when."""
    p.browser("renderer").kill()
    return time.monotonic()


def on_screen(page: Page) -> dict[str, str]:
    """What stands in the window, without what changes by itself."""
    return page.run("""Object.fromEntries(["log", "notices", "steps", "card", "countdown", "mic", "voice", "word", "stop"].map(id => { const e = document.getElementById(id);
        return [id, e.checkVisibility() ? e.innerText.replace(/\\d:\\d\\d counts as no/, "").trim() + (e.disabled ? " (off)" : "") : ""]; }))""")


def test_f20_while_a_reply_streams(program: Callable[..., Program], fake: FakeClaude, tmp_path: Path) -> None:
    data = tmp_path / "one" / "root" / "data"
    data.mkdir(parents=True)
    (data / "settings.json").write_text('{"voice_on": false}')          # reading 200 numbers aloud takes minutes
    p = program()
    p.ready()
    p.until_state("idle")
    p.send("say before that")
    p.page.wait('document.getElementById("log").innerText.trim().endsWith("before that")')
    p.send("play slow")
    p.page.wait('document.getElementById("log").innerText.includes("020")', seconds=20)
    ended = kill_page(p)
    page = p.page_again(20)
    back = time.monotonic() - ended
    page.wait('document.getElementById("log").innerText.includes("020")', seconds=2)
    page.wait('document.getElementById("log").innerText.trim().endsWith("199, 200.")', seconds=20)
    words = page.run('document.getElementById("log").innerText')
    assert words.count("before that") == 2 and words.count("play slow") == 1
    assert [int(n) for n in re.findall(r"\b\d{3}\b", words.partition("play slow")[2])] == list(range(1, 201)), "something is missing or stands there twice"
    p.until_state("idle")
    p.send("say still here")
    page.wait('document.getElementById("log").innerText.trim().endsWith("still here")')
    assert back < 5 * PATIENCE, f"the page was back after {back:.1f} s"
    assert p.close()[0] == 0 and p.left() == [] and p.errors == ""


def test_f20_with_an_open_card(program: Callable[..., Program], fake: FakeClaude) -> None:
    p = program()
    page = p.ready()
    p.until_state("idle")
    p.send(ASKED_ABOUT)
    left = "(m => m && Number(m[1]) * 60 + Number(m[2]))(/No answer in (\\d):(\\d\\d) counts as no/.exec(document.getElementById('card').innerText))"
    page.wait('document.getElementById("card").checkVisibility()')
    time.sleep(3)
    before, at, seen = page.run(left), time.monotonic(), on_screen(page)
    kill_page(p)
    page = p.page_again(20)
    page.wait('document.getElementById("card").checkVisibility()', seconds=2)
    now, gone = page.run(left), time.monotonic() - at
    assert abs(before - gone - now) <= 2, f"{before} s were left, {gone:.1f} s have gone, and now it says {now}"
    assert on_screen(page) == seen
    page.run("new Promise(done => setTimeout(done, 800))")
    page.click("#card-yes")
    page.wait('document.getElementById("log").innerText.includes("Finished.")', seconds=20)
    assert '"powershell"' in (p.root / "data" / "dry_run.jsonl").read_text(encoding="utf-8")


def test_f20_with_a_plan_and_a_notice(program: Callable[..., Program], tmp_path: Path) -> None:
    data = tmp_path / "one" / "root" / "data"
    data.mkdir(parents=True)
    (data / "memory.json").write_text("{broken")
    p = program()
    page = p.ready()
    p.until_state("idle")
    p.send('call power {"action": "shut_down", "minutes": 30}')
    page.wait('/Shutting down at \\d\\d:\\d\\d/.test(document.getElementById("countdown").innerText)', seconds=20)
    p.until_state("idle")
    seen = on_screen(page)
    assert "was damaged" in seen["notices"]
    kill_page(p)
    page = p.page_again(20)
    p.until_state("idle")
    page.wait("seen => document.getElementById('countdown').innerText.trim() === seen", seen["countdown"], seconds=2)
    assert on_screen(page) == seen
    page.click("#countdown-stop")
    page.wait('!document.getElementById("countdown").checkVisibility()', seconds=5)


@pytest.mark.slow
def test_f20_four_times(program: Callable[..., Program]) -> None:
    p = program()
    p.ready()
    p.until_state("idle")
    p.processes()
    for _ in range(3):
        kill_page(p)
        p.page_again(20)
        p.until_state("idle")
    assert p.process.poll() is None and p.errors == ""
    kill_page(p)
    assert p.process.wait(30 * PATIENCE) == 1 and p.errors == GONE and p.left() == []


def test_f20_the_browser_ends(program: Callable[..., Program]) -> None:
    p = program()
    p.ready()
    p.until_state("idle")
    p.browser("").kill()
    assert p.process.wait(30 * PATIENCE) == 1 and p.errors == GONE and p.left() == []


def test_f20_the_message_box(program: Callable[..., Program]) -> None:
    """As the owner would see it, on a desktop that nobody sees."""
    desktop, user = Desktop(), ctypes.windll.user32
    try:
        p = program(desktop=desktop, JARVIS_HIDDEN=None)
        p.ready()
        p.until_state("idle")
        p.browser("").kill()
        pids = {q.pid for q in p.processes()}

        def words(handle: int) -> list[str]:
            """The texts inside a window."""
            found: list[str] = []

            @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def each(child: int, _: int) -> bool:
                room = ctypes.create_unicode_buffer(300)
                user.GetWindowTextW(ctypes.c_void_p(child), room, 300)
                found.append(room.value)
                return True

            user.EnumChildWindows(ctypes.c_void_p(handle), each, 0)
            return found

        box = wait_until(lambda: desktop.do(lambda: [h for h, _ in programs.windows_of(pids) if GONE in words(h)]), 30, "the message box")[0]
        desktop.do(lambda: user.PostMessageW(ctypes.c_void_p(box), programs.WM_CLOSE, 0, 0))
        assert p.process.wait(20 * PATIENCE) == 1 and p.left() == []
    finally:
        desktop.close()


# ---------------------------------------------------------------------------------------------------------------------
# A15: Start Jarvis.bat
# ---------------------------------------------------------------------------------------------------------------------

def test_a15_the_batch_file(fake: FakeClaude, tmp_path: Path) -> None:
    root = tmp_path / "one" / "root"
    root.mkdir(parents=True)
    (root / ".env").write_text(f"ANTHROPIC_API_KEY={fake.key}\n")
    port = free_port()
    env = switches(root, fake, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f"--remote-debugging-port={port}")
    before = {p.pid for p in psutil.process_iter()}

    def ours() -> list[psutil.Process]:
        """The program that the batch file has started. Its parent has ended, so only its switches tell whose it is."""
        found = []
        for q in psutil.process_iter():
            try:
                if q.pid not in before and q.name().lower() == "pythonw.exe" and q.environ().get("JARVIS_DATA_DIR") == str(root):
                    found.append(q)
            except psutil.Error:
                pass
        return found

    try:
        with (tmp_path / "output.txt").open("wb") as output:      # not a pipe, because the program that is started would keep it open
            console = subprocess.Popen(["cmd", "/c", str(PROGRAM / "Start Jarvis.bat")], cwd=tmp_path, env=env, stdin=subprocess.DEVNULL, stdout=output,
                                       stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        assert (console.wait(10), (tmp_path / "output.txt").read_bytes()) == (0, b"")
        started = wait_until(ours, 20, "pythonw")
        page = programs.Page(programs.pages_at(port, 90)[0]["webSocketDebuggerUrl"].replace("localhost", "127.0.0.1"))
        page.wait('document.body && document.body.dataset.ready === "1"', seconds=90)
        page.close()
        assert not any(q.name().lower() in ("cmd.exe", "conhost.exe") for q in family(started[0].pid) if q.pid not in before)
    finally:
        everything = [r for s in ours() for r in family(s.pid)]
        for q in everything:
            try:
                q.kill()
            except psutil.Error:
                pass
        psutil.wait_procs(everything, timeout=10)


def test_a15_without_a_python_folder(tmp_path: Path) -> None:
    """The file is copied to a folder that has no .venv next to it."""
    copy = tmp_path / "Jarvis copy" / "Start Jarvis.bat"
    copy.parent.mkdir()
    copy.write_bytes((PROGRAM / "Start Jarvis.bat").read_bytes())
    done = subprocess.run(["cmd", "/c", str(copy)], cwd=tmp_path, input=b"\r\n", capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW,
                          env=switches(tmp_path / "root", None))
    text = " ".join(done.stdout.decode("utf-8", "replace").split())
    assert ("Start Jarvis only works inside the Jarvis folder. If you moved it, put it back. For the desktop, right-click it there and choose Show more options, Send to, "
            "Desktop (create shortcut). If it is in its folder, the folder .venv is missing: copy the whole Jarvis folder again.") in text


# ---------------------------------------------------------------------------------------------------------------------
# F6: what the page can reach in Python
# ---------------------------------------------------------------------------------------------------------------------

CALLS = """(async () => {
  const api = window.pywebview.api, raw = window.pywebview._jsApiCallback, answers = [];
  const ask = async (name, call) => { try { answers.push([name, String(await Promise.race([call(), new Promise(done => setTimeout(() => done("no answer"), 1500))]))]); }
                                      catch (e) { answers.push([name, "error: " + e + " " + (e.stack || "") + " " + JSON.stringify(e)]); } };
  const direct = (name, ...given) => () => new Promise((resolve, reject) => { const id = String(Math.random()).slice(2);
    window.pywebview._returnValuesCallbacks[name] = window.pywebview._returnValuesCallbacks[name] || {};
    window.pywebview._returnValuesCallbacks[name][id] = r => r.isError ? reject(new Error(r.value)) : resolve(r.value); raw(name, given, id); });
  CALLS
  return answers;
})()"""
LISTED = """await ask("answer_card", () => api.answer_card(1, {}));
  await ask("send_text null", () => api.send_text(null));
  await ask("open_link", () => api.open_link("file:///c:/"));
  await ask("save_key", () => api.save_key({}));
  await ask("post unknown", direct("_post", "no_such_name", []));
  await ask("post finish", direct("_post", "finish_stop", []));
  await ask("post texts", direct("_post", "send_text", "say x"));"""
MISCOUNTED = """await ask("send_text nothing", () => api.send_text());
  await ask("send_text two", () => api.send_text("say a", "say b"));
  await ask("answer_card one", () => api.answer_card("c1"));
  await ask("stop one", () => api.stop(1));
  await ask("post nothing", direct("_post"));"""


def test_f06_bad_calls_from_the_page(program: Callable[..., Program], fake: FakeClaude) -> None:
    p = program()
    page = p.ready()
    p.until_state("idle")
    assert page.run('Object.keys(window.pywebview.api).filter(n => typeof window.pywebview.api[n] === "function" && !n.startsWith("_")).sort().join()') == ",".join(sorted(METHODS))
    count = len(fake.requests)
    assert traces(page.run(CALLS.replace("CALLS", LISTED), seconds=90)) == []
    time.sleep(0.5)
    assert p.process.poll() is None and len(fake.requests) == count
    log = p.root / "data" / "dry_run.jsonl"
    assert not log.exists() or "open_url" not in log.read_text()
    p.send("say still fine")
    page.wait('document.getElementById("log").innerText.trim().endsWith("still fine")')


def traces(answers: list[list[str]]) -> list[str]:
    return [f"{name}: {text[:200]}" for name, text in answers if any(word in text for word in ("Traceback", ".py", "C:\\", "jarviss", "site-packages"))]


def test_f06_too_few_or_too_many_arguments(program: Callable[..., Program], fake: FakeClaude) -> None:
    """These calls fail before the function that checks everything, so pywebview might send its own trace (8.6)."""
    p = program()
    page = p.ready()
    p.until_state("idle")
    count = len(fake.requests)
    answers = page.run(CALLS.replace("CALLS", MISCOUNTED), seconds=90)
    time.sleep(0.5)
    assert p.process.poll() is None and len(fake.requests) == count
    assert traces(answers) == []


def test_f03_the_policy_holds_in_the_window(program: Callable[..., Program], tmp_path: Path) -> None:
    """The same attacks as in test_page.py, in the browser that Jarvis really uses."""
    import http.server
    import threading

    from test_page import ATTACKS
    came: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            came.append(self.path)
            self.send_response(200)
            self.end_headers()

        do_POST = do_GET

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    p = program()
    p.ready()
    p.until_state("idle")
    assert p.page.run(ATTACKS, f"http://127.0.0.1:{server.server_port}") == [] and came == []
    server.shutdown()
    server.server_close()
    p.send("say still fine")
    p.page.wait('document.getElementById("log").innerText.includes("still fine")')


def test_f07_shortcuts_in_the_window(program: Callable[..., Program]) -> None:
    """A browser could keep Ctrl+N and Ctrl+M for itself. And reloading, as in a browser, would lose the page."""
    p = program()
    page = p.ready()
    page.wait('!document.getElementById("mic").disabled', seconds=120)
    p.send("say hello")
    page.wait('document.getElementById("log").innerText.includes("hello") && document.body.dataset.state !== "thinking"', seconds=60)
    before = page.run('document.getElementById("mic").innerText')
    page.key("m", ctrl=True)
    page.wait('before => document.getElementById("mic").innerText !== before', before)
    page.run("window.same = true")
    page.key("r", ctrl=True)
    page.key("F5")
    page.run("new Promise(done => setTimeout(done, 1000))")
    assert page.run("window.same") is True and "hello" in page.run('document.getElementById("log").innerText')
    page.key("n", ctrl=True)
    page.wait('document.getElementById("log").textContent.trim() === ""')


def test_the_page_cannot_be_replaced(program: Callable[..., Program], tmp_path: Path) -> None:
    """A browser opens a file or a link that is dropped on it, and pywebview gives its functions to every page that has loaded. Such a page could agree to its own
    commands. A drop needs the mouse, so a script leads the page away here. What stops the one stops the other."""
    p = program()
    page = p.ready()
    p.until_state("idle")
    other = tmp_path / "other.html"
    other.write_text("<title>other</title>")
    try:
        page.run(f"location.href = {json.dumps(other.as_uri())}")
    except (ScriptError, ConnectionError):
        pass
    time.sleep(2)
    (target,) = programs.pages_at(p.port)
    if target["title"] == "other":
        there = programs.Page(target["webSocketDebuggerUrl"].replace("localhost", "127.0.0.1"))
        can = there.run('Object.keys(window.pywebview?.api ?? {}).join()')
        there.close()
        pytest.fail(f"another page has taken the place of Jarvis's, and can call: {can or 'nothing'}")
    p.send("say still here")
    page.wait('document.getElementById("log").innerText.includes("still here")')


# ---------------------------------------------------------------------------------------------------------------------
# F14 and F18: a window outside the screen
# ---------------------------------------------------------------------------------------------------------------------

class Offscreen:
    def __init__(self, folder: Path) -> None:
        env = switches(folder / "root", None)
        self.process = subprocess.Popen([str(PYTHON), str(Path(__file__).with_name("offscreen.py")), str(folder / "webview")], cwd=PROGRAM, env=env, text=True,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        words = self._line().split()
        assert words[0] == "ready"
        self.handle = int(words[1])

    def _line(self) -> str:
        assert self.process.stdout
        line = self.process.stdout.readline()
        assert line, "the test window has gone"
        return line.strip()

    def do(self, command: str) -> str:
        assert self.process.stdin
        self.process.stdin.write(command + "\n")
        self.process.stdin.flush()
        return self._line()

    def load(self, seconds: float) -> float:
        """The share of one core that all its processes used."""
        def used() -> float:
            total = 0.0
            for q in family(self.process.pid):
                try:
                    total += sum(q.cpu_times()[:2])
                except psutil.Error:
                    pass
            return total

        before, began = used(), time.monotonic()
        time.sleep(seconds)
        return (used() - before) / (time.monotonic() - began)

    def close(self) -> None:
        for q in reversed(family(self.process.pid)):
            try:
                q.kill()
            except psutil.Error:
                pass
        self.process.wait(10)


def minutes_untouched() -> float:
    """How long nobody has used the mouse or the keyboard."""
    last = (ctypes.c_uint32 * 2)(8)
    assert ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last))
    return ((ctypes.windll.kernel32.GetTickCount() - last[1]) & 0xFFFFFFFF) / 60_000


@pytest.fixture
def offscreen(tmp_path: Path) -> Iterator[Offscreen]:
    """This window is on the owner's own desktop, because only there anything is drawn or flashes, and for a moment it takes the keyboard."""
    if minutes_untouched() < 10:
        pytest.skip("the owner is at the PC")
    window = Offscreen(tmp_path)
    yield window
    window.close()


@pytest.mark.slow
def test_f14_how_much_it_uses(offscreen: Offscreen, record_property: Callable[[str, Any], None]) -> None:
    offscreen.do("state idle")
    time.sleep(4)
    idle = offscreen.load(10)
    offscreen.do("minimize")
    time.sleep(2)
    minimised = offscreen.load(10)
    record_property("idle", round(idle, 3))
    record_property("minimised", round(minimised, 3))
    print(f"idle {idle:.1%} of one core, minimised {minimised:.1%}")
    assert idle <= 0.20 and minimised <= 0.02


def test_f18_calling_attention(offscreen: Offscreen) -> None:
    """What the owner types elsewhere mustn't land on a card."""
    offscreen.do("minimize")
    assert json.loads(offscreen.do("quietly")) == {"minimised": [True, True], "same": True}
    assert json.loads(offscreen.do("attention")) == {"minimised": [True, False], "same": True}
    for command in ("attention", "quietly"):
        assert json.loads(offscreen.do(command)) == {"minimised": [False, False], "same": True}


@pytest.mark.parametrize("voice", [True, False], ids=["heard", "not heard"])
def test_f18_a_reminder_while_minimised(program: Callable[..., Program], tmp_path: Path, voice: bool) -> None:
    """The window holds the whole conversation, and the owner may be showing others their screen. A window with JARVIS_HIDDEN calls for nobody, so this one is on
    a desktop that nobody sees."""
    desktop, user = Desktop(), ctypes.windll.user32
    data = tmp_path / "one" / "root" / "data"
    data.mkdir(parents=True)
    (data / "settings.json").write_text(json.dumps({"voice_on": voice}))
    try:
        p = program(desktop=desktop, JARVIS_HIDDEN=None)
        page = p.ready()
        p.until_state("idle")
        window = ctypes.c_void_p(p.window())
        minimised = lambda: bool(desktop.do(lambda: user.IsIconic(window)))
        p.send('call set_reminder {"text": "water the plants", "when": "+1"}')
        set_at = time.monotonic()
        page.wait('document.getElementById("log").innerText.includes("is set for")')
        desktop.do(lambda: user.PostMessageW(window, 0x0112, 0xF020, 0))                    # as its minimise button does
        wait_until(minimised, 10, "minimised")
        toast = 'document.getElementById("notices").innerText.includes("water the plants")'
        assert not page.run(toast)
        page.wait(toast, seconds=75)
        assert time.monotonic() - set_at > 50 and minimised() is voice or not voice
        if voice:
            out = tmp_path / "one" / "out.wav"
            wait_until(lambda: out.exists() and out.stat().st_size > 60_000, 20, "the spoken reminder")
            time.sleep(1)
            assert minimised()
        else:
            wait_until(lambda: not minimised(), 3, "the window")
    finally:
        desktop.close()


# ---------------------------------------------------------------------------------------------------------------------
# F21: the right mouse button
# ---------------------------------------------------------------------------------------------------------------------

EDITING = {"undo", "redo", "cut", "copy", "paste", "selectAll"}


def test_f21_the_right_mouse_button(program: Callable[..., Program], tmp_path: Path) -> None:
    """Never Back, Reload, Save, Print or Inspect. Reload would lose the conversation, and Inspect would open the way to the page's functions."""
    seen = tmp_path / "menus.txt"
    p = program(TRIAL_MENU=str(seen))
    page = p.ready()
    p.until_state("idle")
    p.send("play markdown")
    page.wait('document.querySelector("#log .link") !== null', seconds=30)
    p.until_state("idle")
    go = seen.with_name("menus.txt.now")
    go.touch()
    wait_until(lambda: not go.exists(), 15, "the look at the menus")
    menus = lambda: [json.loads(line) for line in seen.read_text(encoding="utf-8").splitlines()] if seen.exists() else []

    def menu(selector: str) -> set[str]:
        """What is left to choose from after a click with the right button. A page may also keep the browser from asking."""
        before = len(menus())
        page.click(selector, "right")
        until = time.monotonic() + 2
        while len(menus()) == before and time.monotonic() < until:
            time.sleep(0.05)
        new = menus()[before:]
        assert len(new) <= 1
        return set() if not new or new[0]["none"] else set(new[0]["names"])

    page.run('getSelection().selectAllChildren(document.querySelector("#log p"))')
    assert menu("#log p") == {"copy"}
    page.run("getSelection().removeAllRanges()")
    for place in ("#log p", "#log .link", "#word", "svg", "#steps", "#send"):
        assert menu(place) == set(), place
    page.run('document.getElementById("input").focus()')
    page.type("some words")
    page.run('document.getElementById("input").select()')
    left = menu("#input")
    assert {"cut", "copy", "paste"} <= left <= EDITING
    page.run('jarvis.receive([{type: "key_panel", open: true, message: "", kind: "info"}])')
    left = menu("#key-input")
    assert "paste" in left and left <= EDITING
    assert len(menus()) >= 3, "nobody asked for a menu at all"


def test_a_hidden_window_never_appears(program: Callable[..., Program]) -> None:
    """The owner works at this PC during trial runs, so a card and a second start mustn't bring a window up."""
    import ctypes
    from ctypes import wintypes
    user = ctypes.WinDLL("user32")
    p = program()
    p.ready()
    p.until_state("idle")
    handle = p.window()
    p.send(ASKED_ABOUT)
    p.page.wait('document.getElementById("card").checkVisibility()')
    second = program()
    second.process.wait(20 * PATIENCE)
    assert not user.IsWindowVisible(wintypes.HWND(handle))
    p.page.key("Escape")


def test_pythonw_is_there() -> None:
    assert PYTHONW.exists() and os.access(PYTHONW, os.X_OK)
