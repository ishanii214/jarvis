"""The files of the web app: complete, safe to put on any web space, and with an up-to-date service worker."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import app_files
from app_files import APP, ICONS, WORKER

PAGE = (APP / "index.html").read_text(encoding="utf-8")
STYLE = (APP / "app.css").read_text(encoding="utf-8")
SCRIPTS = {p.name: p.read_text(encoding="utf-8") for p in sorted((APP / "js").glob("*.js"))}
ALL = {"index.html": PAGE, "app.css": STYLE, "sw.js": WORKER.read_text(encoding="utf-8"), **SCRIPTS}


def rules() -> dict[str, list[str]]:
    found = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', PAGE)
    assert found
    return {name: values for name, *values in (part.split() for part in found[1].split(";"))}


def test_the_service_worker_knows_the_files_as_they_are_now() -> None:
    worker = ALL["sw.js"]
    assert app_files.stamped(worker) == worker, "run tests\\app_files.py, or installed apps never see this change"


def test_everything_that_is_kept_is_there_and_small() -> None:
    names = app_files.files()
    assert "./" in names and "index.html" not in names and "js/main.js" in names and "sw.js" not in names
    assert sum((APP / n).stat().st_size for n in names) < 600_000


def test_only_three_places_can_be_reached() -> None:
    given = rules()
    assert given["default-src"] == ["'none'"] and given["script-src"] == ["'self'"] and given["style-src"] == ["'self'"]
    assert given["connect-src"] == ["'self'", "https://api.anthropic.com", "https://api.elevenlabs.io", "wss://api.elevenlabs.io"]
    assert given["base-uri"] == given["form-action"] == ["'none'"] and given["require-trusted-types-for"] == ["'script'"]
    outside = {name: re.findall(r"(?<![\w/])(?:src|href)=\"(https?:[^\"]+)", text) for name, text in ALL.items()}
    assert not any(outside.values()), "nothing may be loaded from another site"
    assert "url(http" not in STYLE and "@import" not in STYLE


def test_the_page_has_no_script_or_style_inside() -> None:
    assert not re.search(r"<script(?![^>]*\bsrc=)", PAGE) and "<style" not in PAGE
    assert not re.search(r"\son\w+=|\sstyle=", PAGE)


@pytest.mark.parametrize("name", SCRIPTS)
def test_no_text_can_become_html(name: str) -> None:
    code = re.sub(r"//.*", "", SCRIPTS[name])
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|DOMParser|srcdoc", code)


def test_every_import_leads_to_a_file_and_to_something_it_gives() -> None:
    given = {name: set(re.findall(r"^export (?:async )?(?:function\*?|const|class|let) (\w+)", text, re.M)) for name, text in SCRIPTS.items()}
    wrong, unused = [], []
    for name, text in SCRIPTS.items():
        for names, file in re.findall(r"^import \{([^}]*)\} from \"\./([\w.]+)\";", text, re.M):
            for one in filter(None, (n.strip() for n in names.split(","))):
                if one not in given.get(file, set()):
                    wrong.append(f"{name}: {one} from {file}")
                if len(re.findall(rf"\b{one}\b", text)) < 2:
                    unused.append(f"{name}: {one}")
    assert not wrong and not unused


def test_all_addresses_are_relative() -> None:
    """So that the app also works below a folder of a site."""
    assert not re.search(r'(?:src|href)="/', PAGE) and "url(/" not in STYLE
    manifest = json.loads((APP / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert [manifest[n] for n in ("id", "start_url", "scope")] == ["./"] * 3
    assert not any(icon["src"].startswith("/") for icon in manifest["icons"])


def test_the_manifest_is_enough_to_install_the_app() -> None:
    from PIL import Image

    manifest = json.loads((APP / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["name"] == manifest["short_name"] == "Jarvis" and manifest["display"] == "standalone"
    kinds = {(icon["sizes"], icon["purpose"]) for icon in manifest["icons"]}
    assert {("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")} <= kinds
    for icon in manifest["icons"]:
        with Image.open(APP / icon["src"]) as picture:
            assert "x".join(map(str, picture.size)) == icon["sizes"] and picture.format == "PNG"


@pytest.mark.parametrize(("name", "size", "scale", "is_filled"), ICONS)
def test_the_icons(name: str, size: int, scale: float, is_filled: bool) -> None:
    from PIL import Image

    with Image.open(APP / "icons" / f"{name}.png") as picture:
        assert picture.size == (size, size)
        # An iPhone shows black where an icon has holes, and Android cuts the corners of a maskable one.
        assert (picture.mode == "RGB") is is_filled
        pixels = picture.convert("RGB")
    if name.startswith("maskable"):
        middle, reach = size / 2, size * .4
        outside = [(x, y) for x in range(0, size, 3) for y in range(0, size, 3) if (x - middle) ** 2 + (y - middle) ** 2 > reach ** 2]
        assert {pixels.getpixel(p) for p in outside} == {app_files.DARK}, "only the inner four fifths are always seen"


def test_nothing_of_the_owner_is_in_the_folder() -> None:
    for file in APP.rglob("*"):
        if file.is_file():
            data = file.read_bytes().lower()
            for private in (b"c:\\", b"c:/", b"users\\", b"jarviss", Path.home().name.lower().encode()):
                assert private not in data, f"{file.name}: {private.decode()}"
            assert not re.search(rb"sk-ant-(?!\\xe2)[\w-]{12,}|\bsk_[0-9a-f]{20,}", data), file.name


def test_the_guide_tells_every_way() -> None:
    guide = (APP / "READ ME.md").read_text(encoding="utf-8")
    for words in ("Cloudflare Pages", "GitHub Pages", "iPhone and iPad", "Android", "Mac", "Windows", "Add to Home Screen", "Add to Dock"):
        assert words in guide
