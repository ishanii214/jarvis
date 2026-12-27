"""Shows the sites on this PC while they are made: a small server that only this PC reaches, and only for their folders.

A page gets one script of Jarvis added on its way to the browser. It shows how the work goes on, puts in what has been
written, loads the page again when its files have changed, and reports the errors of the page. Nothing of that is in the
files of the site.
"""

from __future__ import annotations

import json
import queue
import re
import secrets
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, quote, unquote, urlsplit

from jarvis import log

if TYPE_CHECKING:
    from jarvis.cancel import CancelToken

HERE = Path(__file__).parent
KINDS = {
    ".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif", ".ico": "image/x-icon", ".avif": "image/avif",
    ".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".mp4": "video/mp4", ".webm": "video/webm",
    ".mp3": "audio/mpeg", ".pdf": "application/pdf", ".webmanifest": "application/manifest+json",
}
LIBRARIES = "https://cdn.jsdelivr.net https://unpkg.com https://cdnjs.cloudflare.com"
POLICY = "; ".join((
    "default-src 'self'",
    f"script-src 'self' 'unsafe-inline' {LIBRARIES}",
    f"style-src 'self' 'unsafe-inline' https://fonts.googleapis.com {LIBRARIES}",
    f"font-src 'self' data: https://fonts.gstatic.com {LIBRARIES}",
    "img-src 'self' data: blob: https:",
    "media-src 'self' data: blob: https:",
    "connect-src 'self'",
    "frame-src 'self' https://www.youtube-nocookie.com https://www.youtube.com https://player.vimeo.com "
    "https://www.openstreetmap.org https://www.google.com",
    "form-action 'self'",
    "base-uri 'none'",
    "frame-ancestors 'self'",
))
HEAD = re.compile(rb"<head[^>]*>", re.IGNORECASE)
WATCHED = {".html", ".htm", ".css", ".js"}
MOST_WATCHED = 400
LOOK_EVERY = 1.0
# With this behind its address, a page comes as it is on the disk, for Jarvis's own look at it.
PLAIN = "plain"
HEARTBEAT = 12.0
MOST_PROBLEMS = 40
LISTEN_SECONDS = 2.0
# These phases are news for a moment only. Who opens the page later needn't hear of them.
OVER = ("ready", "failed", "idle")
NEWS_SECONDS = 6.0
LONGEST_REPORT = 20_000
LONGEST_PROBLEM = 600
# A picture that is still being looked for.
SOON = (
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 30" preserveAspectRatio="none">'
    b'<rect width="40" height="30" fill="#8886"/></svg>'
)

Event = dict[str, Any]


class Stage:
    """What the preview of one site shows. While the site is being built, files says what the page is made of instead of
    those on the disk, and each new listener gets everything that has been told so far. is_patient: changes wait until
    the owner isn't in the middle of something on the page."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root
        self.is_patient = False
        self.files: dict[str, bytes] = {}
        self._told: dict[tuple[str, str], Event] = {}
        self._listeners: set[queue.SimpleQueue[Event | None]] = set()
        self._problems: list[str] = []
        self._over_at = 0.0
        self._lock = threading.Lock()

    @property
    def is_building(self) -> bool:
        return bool(self.files)

    @property
    def is_watched(self) -> bool:
        with self._lock:
            return bool(self._listeners)

    def tell(self, kind: str, id_: str = "", **values: Any) -> None:
        """Something new for the page. Only the last of each kind and id is kept for those who come later."""
        event = {"kind": kind, "id": id_, **values}
        with self._lock:
            self._told.pop((kind, id_), None)
            self._told[kind, id_] = event
            self._over_at = time.monotonic() if values.get("phase") in OVER else self._over_at
            for listener in self._listeners:
                listener.put(event)

    def reload(self) -> None:
        """The page is made of something else now. What was told about parts of the old one no longer matters."""
        with self._lock:
            self._told = {key: event for key, event in self._told.items() if key[0] in ("phase", "plan")}
            for listener in self._listeners:
                listener.put({"kind": "reload", "id": ""})

    def finish(self) -> None:
        """From now on the page is what is on the disk."""
        self.files = {}
        self.reload()

    def look_now(self) -> None:
        """Files on the disk have changed."""
        with self._lock:
            for listener in self._listeners:
                listener.put(None)

    def add_problem(self, text: str) -> None:
        text = " ".join(text.split())[:LONGEST_PROBLEM]
        with self._lock:
            if text and text not in self._problems:
                self._problems = [*self._problems, text][-MOST_PROBLEMS:]

    def complaints(self, token: CancelToken) -> list[str]:
        """What the page that the owner sees reports about what is there now. It gets a moment to do so."""
        if self.is_watched:
            token.wait(LISTEN_SECONDS)
            token.check()
        return self.take_problems()

    def take_problems(self) -> list[str]:
        """What the page has reported since the last time."""
        with self._lock:
            problems, self._problems = self._problems, []
        return problems

    def state(self) -> str:
        """Changes when a file of the site changes. The part after the dot is for the stylesheets."""
        if self.files or not self.root:
            return "building"
        pages, styles = 0, 0
        for file in _watched_files(self.root):
            with suppress(OSError):
                about = file.stat()
                number = hash((file.as_posix(), about.st_mtime_ns, about.st_size))
                if file.suffix.lower() == ".css":
                    styles ^= number
                else:
                    pages ^= number
        return f"{pages & 0xFFFFFFFFFFFF:x}.{styles & 0xFFFFFFFFFFFF:x}"

    def follow(self, seen: str, is_over: Callable[[], bool]) -> Iterator[Event | None]:
        """Events for one page, and None now and then to see whether it is still there. seen: the state of the files
        that the page was made of."""
        listener: queue.SimpleQueue[Event | None] = queue.SimpleQueue()
        with self._lock:
            is_old = time.monotonic() - self._over_at > NEWS_SECONDS
            events = [event for event in self._told.values() if not (is_old and event.get("phase") in OVER)]
            self._listeners.add(listener)
        try:
            yield from events
            quiet_since = time.monotonic()
            while not is_over():
                now = self.state()
                if now != seen:
                    only_styles = "." in now and "." in seen and now.split(".")[0] == seen.split(".")[0]
                    kind = "styles" if only_styles else "reload"
                    yield {"kind": kind, "id": "", "is_patient": self.is_patient}
                    seen, quiet_since = now, time.monotonic()
                with suppress(queue.Empty):
                    event = listener.get(timeout=LOOK_EVERY)
                    if event:
                        yield event
                        quiet_since = time.monotonic()
                if time.monotonic() - quiet_since > HEARTBEAT:
                    yield None
                    quiet_since = time.monotonic()
        finally:
            with self._lock:
                self._listeners.discard(listener)


def _watched_files(root: Path) -> list[Path]:
    files = []
    # The owner may delete or rename a folder at any moment.
    with suppress(OSError):
        for folder in (root, *(path for path in root.iterdir() if path.is_dir() and not path.name.startswith("."))):
            files += [path for path in folder.iterdir() if path.suffix.lower() in WATCHED]
    return files[:MOST_WATCHED]


class Preview:
    """The server. It starts when the first site is shown."""

    def __init__(self, neon: Callable[[], str] = lambda: "#4fd2ff") -> None:
        """neon: the colour that Jarvis's own window has at the moment. What it adds to a page takes it too."""
        self.neon = neon
        self._stages: dict[str, Stage] = {}
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._secret = secrets.token_urlsafe(9)
        self.is_over = False

    def stage(self, name: str, root: Path | None = None) -> Stage:
        """The stage of the site with this name. The name stands in the address."""
        with self._lock:
            stage = self._stages.setdefault(name, Stage())
            if root:
                stage.root = root
            return stage

    def move(self, old: str, new: str, root: Path) -> None:
        """A site that has got its real name. The old address goes on working."""
        with self._lock:
            stage = self._stages[old]
            stage.root = root
            self._stages[new] = stage

    def address(self, name: str) -> str:
        with self._lock:
            if self._server is None:
                self._server = _start(self)
            port = self._server.server_address[1]
        return f"http://127.0.0.1:{port}/{self._secret}/{quote(name)}/"

    def close(self) -> None:
        self.is_over = True
        with self._lock:
            server, self._server = self._server, None
        if server:
            server.shutdown()
            server.server_close()

    def find(self, path: str) -> tuple[Stage, str] | None:
        """The stage and the path inside the site for the path of a request."""
        secret, _, rest = path.lstrip("/").partition("/")
        if not secrets.compare_digest(secret.encode(), self._secret.encode()):
            return None
        name, slash, inside = rest.partition("/")
        with self._lock:
            stage = self._stages.get(unquote(name))
        return (stage, unquote(inside)) if stage and slash else None

    def owns(self, path: str) -> bool:
        return path.startswith(f"/{self._secret}/")


def file_in(root: Path, inside: str) -> Path | None:
    """The file that a path means, if it is a kind of file that belongs to a site and really is in this folder."""
    steps = inside.split("/")
    if any(step in ("", ".", "..") or step[0] in ".~" or step[-1] in ". " for step in steps):
        return None
    if any(sign in inside for sign in '\\:*?"<>|\0') or not inside.isprintable():
        return None
    path = root.joinpath(*steps)
    if path.suffix.lower() not in KINDS:
        return None
    try:
        real, home = path.resolve(strict=True), root.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    return real if real.is_relative_to(home) and real.is_file() else None


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A page that has been closed breaks off its connections. That is no fault."""
        if not isinstance(sys.exception(), OSError):
            log.error("site-preview")


def _start(preview: Preview) -> ThreadingHTTPServer:
    class Handler(_Handler):
        pass

    Handler.preview = preview
    server = _Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.2,), name="site-preview", daemon=True).start()
    return server


class _Handler(BaseHTTPRequestHandler):
    preview: Preview
    protocol_version = "HTTP/1.1"
    server_version = "Preview"
    sys_version = ""
    timeout = 30

    def log_message(self, *_: Any) -> None:
        """Addresses of pages don't belong in any log."""

    def _is_from_here(self) -> bool:
        """Another site can lead its own name to this PC. Then the name in the request isn't one of these."""
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        try:
            self._answer_get()
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception:
            log.error("site-preview")
            self.close_connection = True

    def _answer_get(self) -> None:
        asked = urlsplit(self.path)
        if not self._is_from_here():
            return self._refuse(403)
        if self.preview.owns(asked.path) and asked.path.count("/") == 2 and asked.path.endswith("/_live.js"):
            return self._send((HERE / "live.js").read_bytes(), KINDS[".js"])
        found = self.preview.find(asked.path)
        if not found:
            return self._refuse(404)
        stage, inside = found
        if inside == "_live":
            return self._follow(stage, parse_qs(asked.query).get("seen", [""])[0])
        inside = f"{inside}index.html" if not inside or inside.endswith("/") else inside
        data = stage.files.get(inside)
        if data is None:
            file = file_in(stage.root, inside) if stage.root else None
            if not file:
                return self._send_soon() if stage.is_building and inside.startswith("images/") else self._refuse(404)
            data = file.read_bytes()
        kind = KINDS[Path(inside).suffix.lower()]
        if kind.startswith("text/html") and asked.query != PLAIN:
            data = self._with_script(data, stage)
        self._send(data, kind)

    def _with_script(self, page: bytes, stage: Stage) -> bytes:
        head = self.path.split("/")[1]
        about = f'data-seen="{stage.state()}" data-neon="{escape(self.preview.neon())}"'
        tag = f'<script src="/{head}/_live.js" {about}></script>'.encode()
        found = HEAD.search(page)
        return page[: found.end()] + tag + page[found.end() :] if found else tag + page

    def _follow(self, stage: Stage, seen: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        for event in stage.follow(seen, lambda: self.preview.is_over):
            line = f"data: {json.dumps(event, ensure_ascii=False)}\n\n" if event else ": here\n\n"
            self.wfile.write(line.encode("utf-8", "replace"))
            self.wfile.flush()

    def do_POST(self) -> None:
        """The only thing that a page can send: what went wrong in it."""
        try:
            port = self.server.server_address[1]
            origin = self.headers.get("Origin", "")
            length = int(self.headers.get("Content-Length") or 0)
            # It is read even when it is refused, because what stays unread breaks the connection before the answer.
            text = self.rfile.read(length) if 0 < length <= LONGEST_REPORT else b""
            found = self.preview.find(urlsplit(self.path).path) if self._is_from_here() else None
            is_own = origin in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")
            if not found or found[1] != "_report" or not is_own or not text:
                self.close_connection = True
                return self._refuse(403)
            problems = json.loads(text)
            for problem in problems if isinstance(problems, list) else []:
                found[0].add_problem(str(problem))
            self._send(b"", KINDS[".txt"])
        except (ConnectionError, TimeoutError, ValueError):
            self.close_connection = True

    def _send_soon(self) -> None:
        self._send(SOON, KINDS[".svg"])

    def _send(self, data: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if kind.startswith(("text/html", "image/svg")):
            self.send_header("Content-Security-Policy", POLICY)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _refuse(self, code: int) -> None:
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()
