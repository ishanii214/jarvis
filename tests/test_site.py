"""The page to install from (site), as each device sees it, and the builder that puts the whole website together."""
from __future__ import annotations

import http.server
import os
import re
import subprocess
import sys
import threading
from collections.abc import Iterator
from functools import partial
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

from app_page import ANDROID, IPHONE, MAC, turn
from devtools import HeadlessEdge
from test_page import CONTRAST

ROOT = Path(__file__).resolve().parents[1]
PICTURES = os.environ.get("PICTURES_OF_THE_APP", "")
WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36 Edg/147.0.0.0"
LINUX = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36"
SEEN_ON = {"iphone": (IPHONE, 390, 844), "android": (ANDROID, 360, 740), "windows": (WINDOWS, 1280, 800), "mac": (MAC, 1280, 800), "linux": (LINUX, 1106, 700)}


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_: object) -> None:
        pass


class _Website(http.server.ThreadingHTTPServer):
    request_queue_size = 100                            # the app asks for all of its files at once


@pytest.fixture(scope="module")
def website(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Built as it would go online, with the real setup file in it."""
    folder = tmp_path_factory.mktemp("website")
    for script, *more in (("build.py", str(folder / "setup")), ("site.py", str(folder / "setup"), str(folder / "site"))):
        done = subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT / "installer" / script), str(ROOT), *more],
                              capture_output=True, text=True, encoding="utf-8", timeout=120)
        assert done.returncode == 0, done.stdout + done.stderr
    return folder / "site"


def serve(website: Path) -> _Website:
    server = _Website(("127.0.0.1", 0), partial(_Quiet, directory=str(website)))
    threading.Thread(target=server.serve_forever, daemon=True, name="website").start()
    return server


@pytest.fixture(scope="module")
def address(website: Path) -> Iterator[str]:
    server = serve(website)
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def edge(tmp_path_factory: pytest.TempPathFactory) -> Iterator[HeadlessEdge]:
    browser = HeadlessEdge(tmp_path_factory.mktemp("edge"))
    yield browser
    browser.close()


def test_nothing_is_left_to_fill_in_and_nothing_private_goes_online(website: Path) -> None:
    page = (website / "index.html").read_text("utf-8")
    assert "{" not in page and len(list(website.glob("Jarvis-Setup-*.exe"))) == 1
    assert not list(website.rglob("READ ME.md")) and not (website / "app" / "_headers").exists()


def test_something_private_stops_the_builder(website: Path) -> None:
    sys.path.insert(0, str(ROOT / "installer"))
    try:
        # Python has a module called site already.
        spec = spec_from_file_location("jarvis_site_builder", ROOT / "installer" / "site.py")
        assert spec and spec.loader
        builder = module_from_spec(spec)
        spec.loader.exec_module(builder)
    finally:
        sys.path.remove(str(ROOT / "installer"))
    assert builder.wrong_in(website) == []
    planted = website / "app" / "planted.js"
    planted.write_text("const key = 'sk-ant-api03-abcdefghijklmnop0123';", "utf-8")
    try:
        assert any("a key of Anthropic" in line for line in builder.wrong_in(website))
    finally:
        planted.unlink()


@pytest.mark.window
@pytest.mark.parametrize("device", SEEN_ON)
def test_each_device_finds_its_own_part_first(edge: HeadlessEdge, address: str, device: str) -> None:
    agent, width, height = SEEN_ON[device]
    is_touched = device in ("iphone", "android")
    page = edge.open(width, height)
    page.call("Emulation.setUserAgentOverride", userAgent=agent)
    page.call("Emulation.setTouchEmulationEnabled", enabled=is_touched, maxTouchPoints=5 if is_touched else 1)
    turn(page, width, height, is_touched)
    page.call("Page.navigate", url=address)
    page.wait("document.readyState === 'complete' && document.querySelector('.here') !== null")
    found = page.run("""(() => {
        const parts = [...document.querySelectorAll('#devices details')];
        const button = parts[0].querySelector('.button').getBoundingClientRect();
        return {first: parts[0].id, open: parts.filter(p => p.open).length, fits: document.documentElement.scrollWidth <= innerWidth,
                isLarge: button.height >= 44, isSeen: button.bottom <= innerHeight, hasNoCode: document.getElementById('phone').hidden};
    })()""")
    contrast = page.run(CONTRAST)
    if PICTURES:
        page.screenshot(Path(PICTURES) / f"site-{device}.png")
    page.close()
    assert found == {"first": device, "open": 1, "fits": True, "isLarge": True, "isSeen": True, "hasNoCode": True}
    assert not contrast["bad"], contrast["bad"]


def test_every_link_leads_somewhere(website: Path) -> None:
    page = (website / "index.html").read_text("utf-8")
    links = {link.partition("#")[0] for link in re.findall(r'(?:href|src)="([^"]+)"', page)}
    assert links and all((website / link).exists() for link in links), links


@pytest.mark.window
def test_the_app_of_the_website_opens_without_a_connection(edge: HeadlessEdge, website: Path) -> None:
    server = serve(website)
    page = edge.open(390, 844)
    page.call("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/app/")
    page.wait("document.body?.dataset.state === 'no_key'")
    page.wait("navigator.serviceWorker.controller !== null", seconds=30)
    # The website is really gone, because the setting for the page alone doesn't hold for the service worker.
    server.shutdown()
    server.server_close()
    page.call("Network.emulateNetworkConditions", offline=True, latency=0, downloadThroughput=-1, uploadThroughput=-1)
    page.run("window.isOld = true")
    page.call("Page.reload")
    page.wait("!window.isOld && document.body?.dataset.state === 'no_key' && document.querySelector('#panel').open")
    assert "Connect Jarvis to Claude" in page.run("document.querySelector('#panel').innerText")
    page.close()
