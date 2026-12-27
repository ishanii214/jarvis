"""Jarvis's browser without its window: the same code on the headless Edge of devtools.py."""
from __future__ import annotations

import base64
import contextlib
import http.server
import json
import threading
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from devtools import HeadlessEdge, WebSocket
from jarvis.browser.downloads import Downloads
from jarvis.browser.wire import Sent, WireProblem

PAGES = Path(__file__).with_name("pages")


class EdgeWire:
    """One page of the headless Edge, spoken to as Jarvis speaks to the one in its window."""

    def __init__(self, edge: HeadlessEdge, downloads: Downloads | None = None, width: int = 1100, height: int = 780) -> None:
        request = urllib.request.Request(f"http://127.0.0.1:{edge.port}/json/new?about:blank", method="PUT")
        with urllib.request.urlopen(request, timeout=40) as answer:
            about = json.load(answer)
        self._socket = WebSocket(about["webSocketDebuggerUrl"])
        self._lock = threading.Lock()
        self._last = 0
        self._under_way: dict[int, Sent] = {}
        self._heard: dict[str, list[Callable[[dict[str, Any], str], None]]] = {}
        self._coming: dict[str, Any] = {}
        self.calls: list[str] = []
        threading.Thread(target=self._read, name="edge-wire", daemon=True).start()
        self.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1, "mobile": False}).wait()
        if downloads:
            self._catch_downloads(downloads)

    def send(self, method: str, params: dict[str, Any], session: str = "") -> Sent:
        sent = Sent(method)
        with self._lock:
            self._last += 1
            number = self._last
            self._under_way[number] = sent
            self.calls.append(method)
        try:
            self._socket.send(json.dumps({"id": number, "method": method, "params": params} | ({"sessionId": session} if session else {})))
        except OSError:
            sent.answer(WireProblem("gone"))
        return sent

    def listen(self, event: str, heard: Callable[[dict[str, Any], str], None]) -> None:
        self._heard.setdefault(event, []).append(heard)

    def stand_in(self, site: Site, *addresses: str) -> None:
        """The page finds the site under these addresses too, such as https://web.whatsapp.com, and nothing else anywhere."""
        def paused(said: dict[str, Any], session: str) -> None:
            address = said["request"]["url"]
            known = next((one for one in (*addresses, site.address, site.elsewhere) if address.startswith(one)), None)
            if known is None:
                self.send("Fetch.failRequest", {"requestId": said["requestId"], "errorReason": "NameNotResolved"}, session)
                return
            status, body, headers = site.answer(address.removeprefix(known) or "/")
            self.send("Fetch.fulfillRequest", {
                "requestId": said["requestId"], "responseCode": status, "body": base64.b64encode(body).decode(),
                "responseHeaders": [{"name": name, "value": value} for name, value in headers.items()],
            }, session)

        self.listen("Fetch.requestPaused", paused)
        self.send("Fetch.enable", {"patterns": [{"urlPattern": "http*"}]}).wait()

    def close(self) -> None:
        with contextlib.suppress(WireProblem):
            self.send("Page.close", {}).wait(5)
        self._socket.close()

    def _read(self) -> None:
        while True:
            try:
                message = self._socket.receive()
            except (OSError, ValueError):
                message = None
            if message is None:
                for sent in list(self._under_way.values()):
                    sent.answer(WireProblem("gone"))
                return
            value = json.loads(message)
            if "id" in value:
                sent = self._under_way.pop(value["id"])
                sent.answer(WireProblem("refused", value["error"]["message"]) if "error" in value else value["result"])
            else:
                for heard in self._heard.get(value["method"], []):
                    heard(value["params"], value.get("sessionId", ""))

    def _catch_downloads(self, downloads: Downloads) -> None:
        """What the window does with the events of WebView2."""
        folder = downloads._usual.parent / "coming"
        folder.mkdir(parents=True, exist_ok=True)

        def begins(said: dict[str, Any], session: str) -> None:
            coming = downloads.begin(said["suggestedFilename"])
            self._coming[said["guid"]] = coming
            if coming is None:
                self.send("Browser.cancelDownload", {"guid": said["guid"]})

        def goes_on(said: dict[str, Any], session: str) -> None:
            coming = self._coming.get(said["guid"])
            if coming and said["state"] == "completed":
                (folder / said["guid"]).rename(coming.path)
                downloads.update(coming, "done", int(said["receivedBytes"]))
            elif coming and said["state"] == "canceled":
                downloads.update(coming, "failed")

        self.listen("Browser.downloadWillBegin", begins)
        self.listen("Browser.downloadProgress", goes_on)
        self.send("Browser.setDownloadBehavior", {"behavior": "allowAndName", "downloadPath": str(folder), "eventsEnabled": True}).wait()


class Site:
    """A small web site on this PC: the files of tests\\pages, and what a test puts there."""

    def __init__(self) -> None:
        site = self
        self.pages: dict[str, tuple[str, bytes, dict[str, str]]] = {}
        self.asked: list[str] = []

        class Answer(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                status, body, headers = site.answer(self.path)
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: object) -> None:
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, name="site", daemon=True).start()
        self.port = self._server.server_port
        self.address = f"http://127.0.0.1:{self.port}"
        self.elsewhere = f"http://localhost:{self.port}"

    def answer(self, asked: str) -> tuple[int, bytes, dict[str, str]]:
        path = asked.partition("#")[0].partition("?")[0]
        self.asked.append(asked)
        kind, body, more = self.pages.get(path) or self._file(path)
        headers = {"Content-Type": kind, "Content-Length": str(len(body or b"")), "Cache-Control": "no-store", **more}
        return 200 if body is not None else 404, body or b"", headers

    def put(self, path: str, body: str | bytes, kind: str = "text/html; charset=utf-8", **headers: str) -> str:
        """Returns the address."""
        named = {name.replace("_", "-"): value for name, value in headers.items()}
        self.pages[path] = (kind, body.encode() if isinstance(body, str) else body, named)
        return self.address + path

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def _file(self, path: str) -> tuple[str, bytes | None, dict[str, str]]:
        file = PAGES / path.lstrip("/")
        kinds = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".mp4": "video/mp4", ".jpg": "image/jpeg"}
        return kinds.get(file.suffix, "application/octet-stream"), file.read_bytes() if file.is_file() else None, {}
