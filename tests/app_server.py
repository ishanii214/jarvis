r"""Serves the web app (folder `app`) on this PC, below a folder of a site as it may lie later, and stands in for Claude and
ElevenLabs behind it. The page asks here instead of the real servers when it is opened with ?trial, and only on this very PC.

    python tests\app_server.py

It starts both stand-ins and prints the address. With ANTHROPIC_API_KEY in its environment, and --real, what the page asks
Claude goes to the real one with that key. The page itself gets a made-up key, and the real one is never written or shown.
"""
from __future__ import annotations

import argparse
import array
import base64
import hashlib
import http.client
import json
import math
import os
import secrets
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from fake_claude import DEFAULT_KEY as CLAUDE_KEY
from fake_claude import FakeClaude
from fake_elevenlabs import DEFAULT_KEY as ELEVEN_KEY
from fake_elevenlabs import FakeElevenLabs

APP = Path(__file__).resolve().parents[1] / "app"
FOLDER = "/some/where/jarvis/"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".png": "image/png",
         ".woff2": "font/woff2", ".webmanifest": "application/manifest+json", ".txt": "text/plain; charset=utf-8", ".md": "text/plain; charset=utf-8"}
OWN_HEADERS = {"host", "connection", "content-length", "transfer-encoding", "accept-encoding", "origin", "referer", "user-agent"}
LIVE = "/v1/speech-to-text/realtime"
TOKEN = "/v1/single-use-token/realtime_scribe"
WANTED = {"model_id": "scribe_v3_live", "audio_format": "pcm_16000", "language_code": "hi", "secondary_languages": "en", "multilang_mode": "true",
          "commit_strategy": "turn_prediction", "end_of_turn_threshold": "0.7"}
LOUD = 0.02
END_OF_TURN = 0.7


class AppServer:
    """hears: what the live recognition makes of each sound, one after the other. The last one stays.
    live: "good", "no_end" (it never says that a sentence is over by itself), "deaf" (no word at all, not even when it is asked
    to finish), "broken" (the connection breaks after the first words), "closed" (there is no connection) or an error's name."""

    def __init__(self, root: Path = APP, real_key: str = "", port: int = 0) -> None:
        self.root = root
        self.claude, self.eleven = FakeClaude(), FakeElevenLabs()
        self.real_key = real_key
        self.hears = ["What time is it?"]
        self.live = "good"
        self.asked: list[str] = []
        self.sockets: list[dict[str, Any]] = []
        self.violations: list[str] = []
        self.tokens: set[str] = set()
        self.is_off = False
        self._server = _Server(("127.0.0.1", port), _Handler)
        self._server.app = self
        self.origin = f"http://127.0.0.1:{self._server.server_port}"
        self.address = self.origin + FOLDER + "?trial"

    def __enter__(self) -> AppServer:
        self.claude.__enter__()
        self.eleven.__enter__()
        threading.Thread(target=self._server.serve_forever, args=(0.05,), name="app server", daemon=True).start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self.eleven.__exit__(None, None, None)
        self.claude.__exit__(None, None, None)


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    app: AppServer

    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: _Server

    def log_message(self, *_: Any) -> None:
        pass

    def do_GET(self) -> None:
        self._answer()

    do_POST = do_GET

    def _answer(self) -> None:
        app = self.server.app
        app.asked.append(f"{self.command} {self.path}")
        if app.is_off:
            self.close_connection = True
            self.connection.close()
        elif self.path.startswith("/trial/claude/"):
            self._pass_on(app.claude.url, self.path.removeprefix("/trial/claude"), "claude")
        elif self.path.startswith("/trial/eleven/"):
            path = self.path.removeprefix("/trial/eleven")
            if path == TOKEN:
                self._give_token()
            elif path.startswith(LIVE):
                _Live(self).listen()
            else:
                self._pass_on(app.eleven.url, path, "eleven")
        else:
            self._give_file()

    def _give_file(self) -> None:
        app, path = self.server.app, urlsplit(self.path).path
        name = path.removeprefix(FOLDER) or "index.html"
        if path.endswith("/index.html"):
            # As Cloudflare Pages does it
            return self._send(308, b"", "text/plain", {"Location": path.removesuffix("index.html")})
        file = (app.root / name).resolve()
        if not path.startswith(FOLDER) or not file.is_relative_to(app.root.resolve()) or not file.is_file():
            return self._send(404, b"Not here", "text/plain")
        # As GitHub Pages does it, so that a new version has to get past the store of the browser, too
        self._send(200, file.read_bytes(), TYPES[file.suffix], {"Cache-Control": "max-age=600"})

    def _send(self, status: int, body: bytes, kind: str = "application/json", more: dict[str, str] | None = None) -> None:
        self.send_response(status)
        for name, value in {"Content-Type": kind, "Content-Length": str(len(body)), **(more or {})}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _pass_on(self, url: str, path: str, whose: str) -> None:
        """Hands a request on and gives the answer back piece by piece, as it comes."""
        app = self.server.app
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        headers = {n: v for n, v in self.headers.items() if n.lower() not in OWN_HEADERS and not n.lower().startswith("sec-")}
        there = urlsplit(url)
        link: http.client.HTTPConnection = http.client.HTTPConnection(there.hostname or "", there.port, timeout=100)
        if whose == "claude" and app.real_key:
            headers["x-api-key"] = app.real_key
            link = http.client.HTTPSConnection("api.anthropic.com", timeout=100)
        try:
            link.request(self.command, path, body or None, headers)
            answer = link.getresponse()
        except OSError:
            self.close_connection = True
            return
        self.send_response(answer.status)
        self.send_header("Content-Type", answer.getheader("Content-Type") or "application/json")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            while piece := answer.read1(65536):
                self.wfile.write(f"{len(piece):x}\r\n".encode() + piece + b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
        except (OSError, http.client.HTTPException):
            # One of the two has left, and the other one has to notice.
            self.close_connection = True
        finally:
            link.close()

    def _give_token(self) -> None:
        app = self.server.app
        if self.headers.get("xi-api-key") != ELEVEN_KEY:
            return self._send(401, json.dumps({"detail": {"code": "invalid_api_key", "message": "The API key you used isn't valid."}}).encode())
        token = "sutkn_" + secrets.token_hex(8)
        app.tokens.add(token)
        self._send(200, json.dumps({"token": token}).encode())


class _Live:
    """The live recognition: it hears the sound the page sends, and answers when that is loud and when it is quiet again."""

    def __init__(self, handler: _Handler) -> None:
        self._handler, self._app = handler, handler.server.app

    def listen(self) -> None:
        handler, app = self._handler, self._app
        asked = {name: values[0] for name, values in parse_qs(urlsplit(handler.path).query).items()}
        token = asked.pop("token", "")
        if asked != WANTED or token not in app.tokens:
            app.violations.append(f"live: {asked}, a known token: {token in app.tokens}")
        app.tokens.discard(token)
        if app.live == "closed":
            handler.close_connection = True
            handler.connection.close()
            return
        accept = base64.b64encode(hashlib.sha1((handler.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        handler.wfile.write((f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n").encode())
        handler.close_connection = True
        seen: dict[str, Any] = {"seconds": 0.0, "loud": 0.0, "asked_to_finish": False, "pieces": 0}
        app.sockets.append(seen)
        self._tell("session_started", session_id="trial")
        if app.live not in ("good", "no_end", "deaf", "broken"):
            self._tell(app.live, error="This is how it looks when something is wrong.")
            return
        words, quiet, is_over = app.hears[0], 0.0, False
        while (message := self._receive()) is not None:
            given = json.loads(message)
            if set(given) != {"message_type", "audio_base_64", "commit", "sample_rate"} or given["message_type"] != "input_audio_chunk":
                app.violations.append(f"live: a message with {sorted(given)}")
            sound = array.array("h", base64.b64decode(given["audio_base_64"]))
            seconds = len(sound) / 16_000
            seen["seconds"] += seconds
            seen["pieces"] += 1
            is_loud = bool(sound) and math.sqrt(sum(x * x for x in sound[::4]) / len(sound[::4])) / 32768 > LOUD
            if is_loud:
                seen["loud"] += seconds
                quiet = 0.0
                if app.live != "deaf" and not is_over:
                    so_far = words[:max(4, round(len(words) * min(1.0, seen["loud"] / 1.0)))]
                    self._tell("partial_transcript", text=so_far)
                    if app.live == "broken" and seen["loud"] > 0.4:
                        handler.connection.close()
                        return
            else:
                quiet += seconds
            seen["asked_to_finish"] |= given["commit"]
            is_end = given["commit"] or quiet >= END_OF_TURN and app.live == "good"
            if seen["loud"] and is_end and not is_over and app.live in ("good",):
                is_over = True
                if len(app.hears) > 1:
                    app.hears.pop(0)
                self._tell("committed_transcript", text=words)

    def _tell(self, kind: str, **more: Any) -> None:
        data = json.dumps({"message_type": kind, **more}).encode()
        head = bytes([0x81, len(data)]) if len(data) < 126 else bytes([0x81, 126]) + struct.pack(">H", len(data))
        try:
            self._handler.wfile.write(head + data)
            self._handler.wfile.flush()
        except OSError:
            pass

    def _receive(self) -> str | None:
        read, message = self._handler.rfile.read, b""
        try:
            while True:
                head = read(2)
                if len(head) < 2:
                    return None
                kind, length = head[0] & 15, head[1] & 127
                if length == 126:
                    (length,) = struct.unpack(">H", read(2))
                elif length == 127:
                    (length,) = struct.unpack(">Q", read(8))
                mask = read(4)
                data = read(length)
                plain = (int.from_bytes(data, "big") ^ int.from_bytes((mask * (length // 4 + 1))[:length], "big")).to_bytes(length, "big")
                if kind == 8:
                    return None
                if kind in (0, 1):
                    message += plain
                    if head[0] & 0x80:
                        return message.decode()
        except OSError:
            return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--real", action="store_true", help="ask the real Claude, with the key in ANTHROPIC_API_KEY")
    chosen = parser.parse_args()
    key = os.environ.pop("ANTHROPIC_API_KEY", "") if chosen.real else ""
    with AppServer(real_key=key, port=chosen.port) as app:
        print(f"{app.address}\nThe made-up keys: {CLAUDE_KEY} and {ELEVEN_KEY}", flush=True)
        while True:
            time.sleep(3600)


if __name__ == "__main__":
    main()
