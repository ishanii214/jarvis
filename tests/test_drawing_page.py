"""What the hidden browser makes of a drawing: exact sizes, sharp lines, clear logos and paper, and a page that can do nothing. In a real Edge that nobody sees."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw

from bench import real_bench
from jarvis.brain.cost import Meter
from jarvis.cancel import CancelToken
from jarvis.drawing.canvas import Canvas
from jarvis.drawing.drawings import Drawings
from jarvis.drawing.page import framed
from jarvis.drawing.sizes import size_of
from jarvis.drawing.typefaces import faces_for
from jarvis.insets import Inset
from jarvis.sites import edge
from jarvis.sites.web import Web
from test_drawing import GOOD, PAGE, RED, Pen

pytestmark = pytest.mark.skipif(edge.find_browser() is None, reason="Edge isn't on this PC")
FONT = (Path(__file__).resolve().parents[1] / "jarvis" / "ui" / "fonts" / "rajdhani-bold.woff2").read_bytes()
Show = Callable[..., Canvas]


@pytest.fixture(scope="module")
def browser(tmp_path_factory: pytest.TempPathFactory) -> Iterator[edge.Browser]:
    browser = edge.Browser(tmp_path_factory.mktemp("drawing"), CancelToken())
    yield browser
    browser.close()


@pytest.fixture
def show(browser: edge.Browser, tmp_path: Path) -> Show:
    """Puts what stands in the body of a page before the browser. told: what was measured then."""
    def put(body: str, size: str = "square", insets: tuple[Inset, ...] = (), head: str = "") -> Canvas:
        chosen = size_of(size)
        canvas = Canvas(browser, chosen)
        page = f"<!doctype html><html><head><title>Before</title>{head}</head><body>{body}</body></html>"
        faces, missing = faces_for(page, tmp_path, lambda address: FONT)
        assert missing == []
        canvas.told = canvas.show(framed(page, chosen, faces, insets))                                                   # type: ignore[attr-defined]
        return canvas
    return put


def opened(data: bytes) -> Image.Image:
    return Image.open(BytesIO(data))


def test_nothing_runs_and_nothing_is_loaded(browser: edge.Browser, show: Show) -> None:
    before = len(browser.events)
    show("""<script>document.title = "ran"</script><img id="far" src="https://example.com/a.png" onerror="document.title = 'ran'"><img id="here" src="file:///C:/Windows/Web/Screen/img100.jpg">
      <iframe src="https://example.com/"></iframe><object data="https://example.com/x"></object><p class="far">Hello</p><meta http-equiv="refresh" content="0; url=https://example.com/">""",
         head="""<link rel="stylesheet" href="https://example.com/a.css"><style>@import url("https://example.com/b.css"); @font-face { font-family: Far; src: url("https://example.com/f.woff2") }
      .far { font-family: Far; background: url("https://example.com/c.png") }</style>""")
    assert browser.run("[document.title, far.naturalWidth, here.naturalWidth, location.href]") == ["Before", 0, 0, "about:blank"]
    came = [event["params"]["response"]["url"] for event in browser.events[before:] if event.get("method") == "Network.responseReceived"]
    assert [address for address in came if not address.startswith(("data:", "about:"))] == []


FAULTS = [
    ('<p style="left: 900px">Over the edge</p>', '"Over the edge" sticks out of the page by', "(right)."), ('<p style="left: -40px">Left of it</p>', '"Left of it" sticks out', "(left)."),
    ('<div style="position: absolute; width: 120px; height: 60px; overflow: hidden"><p style="position: static">Cut by its box</p></div>', '"Cut by its box" is cut off', "box it stands in."),
    ('<p style="left: 60px">One line</p><p style="left: 80px; top: 12px">And another</p>', '"One line" and "And another" lie on top', "of each other."),
    ('<p style="font-size: 14px">Tiny</p>', '"Tiny" is 14 pixels high.', "be read."),
    ('<svg width="400" height="100" viewBox="0 0 800 200"><text y="60" font-size="30">In a drawing</text></svg>', '"In a drawing" is 15 pixels high.', "be read."),
    ('<svg width="400" height="100" viewBox="0 0 400 100"><text x="300" y="60" font-size="40">Cut by the drawing</text></svg>', '"Cut by the drawing" is cut off', "box it stands in."),
]
FINE = """<p style="left: 60px; top: 60px; line-height: 1">Close lines</p><p style="left: 60px; top: 100px; line-height: 1">that are fine</p><p style="left: 60px; top: 300px">हिन्दी में ट्ठ्रू</p>
<p style="opacity: 0">Unseen</p><p style="visibility: hidden">Unseen too</p><p style="left: 60px; top: 400px">Twice</p><p style="left: 63px; top: 403px; color: #ccc">Twice</p>
<div style="position: absolute; left: 0; top: 900px; width: 1080px; height: 180px; overflow: hidden"><i style="position: absolute; left: 900px; width: 400px; height: 400px; background: red"></i><p>Beside it</p></div>"""
PLACED = "<style>body { font: 40px/1.2 Georgia } p { position: absolute; margin: 0; white-space: nowrap }</style>"


@pytest.mark.parametrize("body, beginning, end", FAULTS)
def test_what_is_wrong_with_words_is_found(show: Show, body: str, beginning: str, end: str) -> None:
    [told] = show(body, head=PLACED).told                                                                                # type: ignore[attr-defined]
    assert told.startswith(beginning) and told.endswith(end)


def test_what_is_fine_is_not_told(show: Show) -> None:
    assert show(FINE, head=PLACED).told == []                                                                            # type: ignore[attr-defined]


@pytest.mark.parametrize("size", ["square", "story", "1500x500", "3001x4001", "5000x3000", "16x16"])
def test_a_picture_is_exactly_as_large_as_it_should_be(show: Show, size: str) -> None:
    corner = "position: absolute; width: 1px; height: 1px; background: #000"
    canvas = show(f'<i style="{corner}; left: 0; top: 0"></i><i style="{corner}; right: 0; bottom: 0"></i>', size, head="<style>html { position: relative } body { background: #fff }</style>")
    wanted = size_of(size)
    for ending, form in ((".png", "PNG"), (".jpg", "JPEG")):
        picture = opened(canvas.save(ending))
        assert (picture.format, picture.size) == (form, (wanted.across, wanted.down))
        assert max(picture.convert("RGB").getpixel((0, 0))) < 30                                                         # type: ignore[arg-type]


def test_lines_are_as_sharp_as_the_file_is_large(show: Show) -> None:
    line = "position: absolute; left: 100px; top: 100px; width: 1px; height: 50px; background: #000"
    picture = opened(show(f'<i style="{line}"></i>').save(".png")).convert("L")
    assert [picture.getpixel((x, 250)) for x in range(198, 204)] == [255, 255, 0, 0, 255, 255]


def test_what_claude_sees(show: Show) -> None:
    for size in ("a4", "story", "3001x4001", "logo"):
        picture = opened(show("<p>x</p>", size).look())
        wanted = size_of(size)
        assert picture.format == "JPEG" and 1_500_000 < picture.width * picture.height < 2_100_000
        assert abs(picture.width / picture.height - wanted.across / wanted.down) < 0.01 and min(picture.getpixel((picture.width - 2, 2))) > 250


def test_one_looks_through_a_logo(show: Show) -> None:
    circle = '<svg width="1000" height="1000"><circle cx="500" cy="500" r="300" fill="#0b6b4f"/></svg>'
    canvas = show(circle, "logo")
    assert min(opened(canvas.look()).getpixel((3, 3))) > 250
    picture = opened(canvas.save(".png"))
    assert picture.mode == "RGBA" and picture.getpixel((5, 5))[3] == 0 and picture.getpixel((1000, 1000)) == (11, 107, 79, 255)        # type: ignore[index]
    assert min(opened(canvas.save(".jpg")).getpixel((3, 3))) > 250
    # The next drawing in the same browser has its ground again.
    assert opened(show(circle, "square").save(".png")).convert("RGBA").getpixel((5, 5)) == (255, 255, 255, 255)


def test_the_owners_pictures(show: Show) -> None:
    photo, logo = BytesIO(), BytesIO()
    Image.new("RGB", (300, 200), (200, 30, 30)).save(photo, "JPEG")
    clear = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
    ImageDraw.Draw(clear).rectangle((100, 50, 200, 150), fill=(0, 0, 255, 255))
    clear.save(logo, "PNG")
    place = "position: absolute; top: 300px; width: 150px; height: 100px"
    canvas = show(f"""<img src="picture-1" style="{place}; left: 300px"><img src='picture-2' style="{place}; left: 500px"><div style="{place}; left: 700px; background: url(picture-1)"></div>
      <svg style="{place}; left: 900px"><image href="picture-1" width="150" height="100"/></svg>""", insets=(Inset("a.jpg", photo.getvalue(), 300, 200), Inset("b.png", logo.getvalue(), 300, 200)))
    picture = opened(canvas.save(".png")).convert("RGB")
    for place, wanted in (((750, 700), (200, 30, 30)), ((1010, 610), (255, 255, 255)), ((1150, 700), (0, 0, 255)), ((1550, 700), (200, 30, 30)), ((1950, 700), (200, 30, 30))):
        assert all(abs(one - other) < 9 for one, other in zip(picture.getpixel(place), wanted, strict=True)), place       # type: ignore[call-overload, arg-type]


def test_the_typefaces(browser: edge.Browser, show: Show) -> None:
    show('<p style="font: 700 60px Syne">Ground</p><svg><text y="40" font-family="Teko">Air</text></svg>')
    assert set(browser.run("[...document.fonts].filter((face) => face.status === 'loaded').map((face) => face.family)")) == {"Syne", "Teko"}


@pytest.mark.parametrize("size, width, height", [("a4", 595.3, 842), ("a4_wide", 842, 595.3), ("card", 252, 144), ("logo", 750, 750), ("1500x500", 1125, 375)])
def test_on_paper(show: Show, size: str, width: float, height: float) -> None:
    from pypdf import PdfReader

    data = show('<main style="height: 100%; background: #fdf3d8"><h1>Happy new year</h1><p style="font: 60px Nirmala UI">नया साल</p></main>', size).save(".pdf")
    [page] = PdfReader(BytesIO(data)).pages
    assert abs(float(page.mediabox.width) - width) < 1.5 and abs(float(page.mediabox.height) - height) < 1.5
    # Real letters, so that it can be searched and printed as sharp as the printer can.
    assert "Happy new year" in page.extract_text()


def test_a_whole_drawing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pen, bench = Pen(), real_bench(tmp_path)
    monkeypatch.setattr(Web, "get", lambda self, address: FONT)
    mind: dict[str, Any] = {"client": lambda: pen, "plain": lambda: False, "model": lambda: "claude-opus-5-6", "meter": Meter()}
    bench.services.drawings = Drawings(bench.paths, **mind)
    pen.answers = [PAGE.replace("<h1>", '<h1 style="position: absolute; left: 700px; white-space: nowrap">'), RED, GOOD]
    assert "2160 x 2700 pixels" in bench.text("draw_picture", wish="Asha turns 7", path="Pictures\\Asha.png")
    assert '"Asha turns 7" sticks out of the page by' in pen.asked(1) and pen.seen(1) == 1
    picture = Image.open(bench.paths.pictures / "Asha.png")
    assert picture.size == (2160, 2700) and (204, 0, 0) in {color for _, color in picture.convert("RGB").getcolors(2**24) or ()}
    pen.answers = [PAGE, GOOD]
    bench.text("draw_picture", wish="To print", path="Documents\\Asha.pdf", size="a4", like="Pictures\\Asha.png")
    assert (bench.paths.documents / "Asha.pdf").read_bytes().startswith(b"%PDF")
