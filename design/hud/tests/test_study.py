"""Looking at a site that a new one should look like: what is measured, what is left alone, and what Claude gets of it."""
from __future__ import annotations

import http.server
import threading
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest

import small_shop
from helpers import make_paths
from jarvis.brain.cost import Meter
from jarvis.brain.mind import STAYS
from jarvis.cancel import CancelToken
from jarvis.sites import prompts, service, study
from jarvis.sites.build import Build, Order, Tools
from jarvis.sites.crew import Crew, Mode
from jarvis.sites.fonts import BY_ID, for_prompt
from jarvis.sites.look import look_of
from jarvis.sites.preview import Preview
from jarvis.sites.shelf import Shelf
from jarvis.sites.study import Original, Seen, name_of
from jarvis.sites.taken import LOGO
from test_sites import Around, Writer, mender_for, small_draft

PAGES = {
    "/": """<!doctype html><title>Tiffin</title><meta name="viewport" content="width=device-width"><style>
      body { margin: 0; font: 400 16px/24px Poppins, sans-serif; color: #1c1c1c; background: #fff; }
      header { position: sticky; top: 0; height: 72px; display: flex; align-items: center; background: #e23744; }
      header img { width: 120px; height: 28px; margin-left: 40px; }
      .hero { height: 420px; background: #2d1f1f; color: #fff; text-align: center; }
      h1 { font-size: 56px; line-height: 64px; margin: 0; padding-top: 120px; font-weight: 700; }
      .hero input { width: 600px; height: 52px; border: 1px solid #cfcfcf; border-radius: 8px; box-sizing: border-box; }
      .list { padding: 48px 40px; display: grid; grid-template-columns: repeat(4, 1fr); gap: 32px 20px; }
      .card { height: 260px; border-radius: 12px; box-shadow: 0 2px 8px rgb(0 0 0 / .2); background: #fff; }
      .card img { width: 100%; height: 180px; display: block; }
      footer { height: 200px; background: #f8f8f8; }
      .ask { position: fixed; bottom: 0; left: 0; right: 0; height: 160px; background: #0000ff; color: #fff; }
      @media (max-width: 600px) { .list { grid-template-columns: 1fr; } .hero input { width: 300px; } }
      </style><header><a href="/"><img src="/logo.png" alt="Tiffin"></a></header>
      <main><section class="hero"><h1>Find the best food</h1><input placeholder="Search"></section>
      <section class="list">""" + "".join(
          f'<a class="card" href="/dish/{n}"><img src="/dish{n}.png" alt="Dish {n}"><h3>Dish {n}</h3></a>' for n in range(8)
      ) + """</section></main><footer><a href="/help/contact">Contact</a><a href="/login">Log in</a></footer>
      <div class="ask">We use cookies. <button>Accept</button></div>""",
    "/dish/0": """<!doctype html><title>Dish</title><style>body { margin: 0; } .page { display: flex; background: #fafafa; }
      aside { width: 280px; height: 640px; background: #f5f5f5; } main { flex: 1; height: 1000px; }
      .over { position: fixed; inset: 0; background: #00ff00; }</style>
      <div style="background: #fff"><div class="page"><aside><a href="#">Soups</a></aside>
      <main><h1>Dish 0</h1><p>Rice and lentils, cooked slowly for a whole night.</p></main></div></div>
      <div class="over"><h2>Log in</h2><input><span onclick="this.parentElement.remove()">✕</span></div>""",
    "/wall": """<!doctype html><title>Members</title><style>.over { position: fixed; inset: 0; background: #00ff00; }</style>
      <main><h1>For members</h1></main><div class="over"><h2>Log in</h2><input><button>Log in</button></div>""",
    "/robots": "<!doctype html><title>Just a moment...</title><p>Verify you are human</p>",
}


def test_a_site_is_called_by_its_name() -> None:
    names = {"https://www.zomato.com/pune": "Zomato", "zomato.com": "Zomato", "Zomato": "Zomato", "www.bbc.co.uk": "Bbc", "http://shop.apple.com/in": "Apple", "": ""}
    assert {like: name_of(like) for like in names} == names


def test_common_typefaces_are_only_offered_for_a_copy() -> None:
    assert "inter" in BY_ID and "\ninter:" not in for_prompt(devanagari=False)
    assert "\ninter:" in f"\n{prompts.common_for_prompt()}"
    assert look_of({"body": "Open Sans"}, "en").body.name == "Open Sans"


def test_a_copy_keeps_its_colours_to_the_digit() -> None:
    asked = {"brand": "#ef4f5f", "accent": "#3ab757", "muted": "#828282", "ink": "#4f4f4f", "bg": "#ffffff"}
    exact, usual = (look_of({**asked, **more}, "en").values for more in ({"exact": "yes"}, {}))
    assert [exact[name] for name in ("brand", "accent", "muted", "ink")] == ["#ef4f5f", "#3ab757", "#828282", "#4f4f4f"]
    assert usual["ink"] != "#4f4f4f" and usual["muted"] != "#828282", "by itself, Jarvis takes colours that are easier to read"


def test_what_the_planner_hears_depends_on_whose_site_it_is() -> None:
    other = prompts.original_message("1. header 72px", "", is_theirs=False, has_logo=False)
    assert "its name, logo, slogans, texts, photos" in other and "own-logo" not in other and "exact: yes" in other
    own = prompts.original_message("1. header 72px", "Open from 9 to 5", is_theirs=True, has_logo=True)
    assert "Open from 9 to 5" in own and "own-logo.jpg" in own and "every text to the letter" in own


# What goes to Claude --------------------------------------------------------------------------------------------------------


def jpeg(height: int = 40) -> bytes:
    from PIL import Image

    file = BytesIO()
    Image.new("RGB", (30, height), "teal").save(file, "JPEG")
    return file.getvalue()


def original(**more: Any) -> Original:
    pages = (Seen("https://x.example/", jpeg(), "1. header 72px", jpeg(), "Hello"), Seen("https://x.example/dish/1", jpeg(), "1. dish 300px"))
    return Original("https://x.example/", pages, **more)


def kinds(request: Any) -> list[str]:
    return [block["type"] for block in request.messages[0]["content"]]


def test_planner_and_writers_see_the_original(tmp_path: Path) -> None:
    mind, token, preview = Writer(), CancelToken(), Preview()
    tools = Tools(Shelf(make_paths(tmp_path)), preview, Crew(mind, lambda: Mode("x"), Meter(), token), service.Web(token, is_open=False), token)  # type: ignore[arg-type]
    seen = prompts.original_message(original().measures(), "", False, False)
    try:
        Build(Order("a shop", "X", seen=seen, original=original()), "new", tools).run()
    finally:
        preview.close()
    plan, *writers = mind.requests
    assert kinds(plan) == ["image"] * 3 + ["text"] and "1. dish 300px" in plan.messages[0]["content"][-1]["text"]
    parts = [request for request in writers if "You are the writer" in request.messages[0]["content"][-1]["text"]]
    assert len(parts) >= len(small_shop.ANSWERS) - 1
    for request in parts:
        content = request.messages[0]["content"]
        assert kinds(request) == ["image"] * 3 + ["text"] * 3 and "look twice" in content[3]["text"]
        assert STAYS in content[4] and content[:5] == parts[0].messages[0]["content"][:5], "the beginning comes from the cache"


def test_each_page_is_held_against_its_counterpart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from jarvis.sites import mend
    from jarvis.sites.checker import Report, Shot

    class Looker:
        def __init__(self, browser: Any, address: str, draft: Any, on_page: Any) -> None:
            self.on_page = on_page

        def run(self, what: Any, pages: Any = None, with_shots: bool = True) -> Report:
            report = Report([], set(), [Shot(name, "phone", jpeg()) for name in ("home", "shop")], {}, {"home": "ours 80px"})
            for name in ("home", "shop") if with_shots else ():
                self.on_page(name, report)
            return report

    monkeypatch.setattr(mend, "Checker", Looker)
    mind = Writer({"You are the editor": "@@@ write hero css\n.hero { color: red; }\n@@@ end"})
    mender = mender_for(mind, tmp_path, [])
    mender._original = original()
    mender.look_over(object())
    asked = {("home" if 'the page "home"' in text else "shop"): (kinds(one).count("image"), text)
             for one in mind.requests if "You are the editor" in (text := one.messages[0]["content"][-1]["text"])}
    assert asked["home"][0] == 3 and asked["shop"][0] == 2, "two of the original and ours; the other page of it and ours"
    assert "ours 80px" in asked["home"][1] and "1. header 72px" in asked["home"][1] and "on purpose" in asked["home"][1]
    assert "https://x.example/dish/1" in asked["shop"][1]
    assert sum("You are the editor" in one.messages[0]["content"][-1]["text"] for one in mind.requests) == 4, "a second look finds the rest"
    assert small_draft().plan.pages[0].name == "home"


def test_jarvis_says_whether_it_could_look(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for found, words in ((original(), "It looks and works like X"), (None, "didn't let me look at it")):
        around = Around(tmp_path / str(bool(found)), Writer({"Look at the website": "A shop."}))
        monkeypatch.setattr(service.Sites, "_look_at_original", lambda self, task, tools, found=found: found)
        try:
            around.sites.make(around, "a shop for lamps", "https://x.example")
            assert words in around.wait_for(1).en
        finally:
            around.sites.close()


# With a real browser ---------------------------------------------------------------------------------------------------------


@pytest.fixture
def there(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, list[str]]]:
    asked: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            page = PAGES.get(self.path)
            data = page.encode() if page else jpeg(400) if self.path.endswith(".png") else b"Not found"
            self.send_response(200 if page or self.path.endswith(".png") else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8" if page else "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_: Any) -> None: ...

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(study, "is_public", lambda host: host == "127.0.0.1")
    yield f"http://127.0.0.1:{server.server_port}", asked
    server.shutdown()
    server.server_close()


@pytest.mark.window
def test_a_site_is_measured_and_photographed(there: tuple[str, list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from PIL import Image

    from jarvis.sites.edge import Browser

    address, asked = there
    token = CancelToken()
    browser = Browser(tmp_path / "profile", token)
    try:
        found = study.study(f"{address}/", browser, is_theirs=True)
        assert found and [page.address for page in found.pages] == [f"{address}/", f"{address}/dish/0"], "one page of each kind"
        assert not {"/login", "/help/contact"} & set(asked)
        first = found.pages[0].measures
        for words in (
            "from 0px, 72px high, on #e23744, stays on the screen", "420px high, on #2d1f1f", "56/64px 700 Poppins #ffffff centred",
            "field 600x52", "border 1px #cfcfcf", "corners 8px", "8 like things, 4 in a row", "gap 20px across", "32px down",
            "corners 12px", "picture 285x180 at its top", "Typefaces, most used first: Poppins",
        ):
            assert words in first, f"{words}\n{first}"
        assert "<aside> a column 280px wide at 0px, from 0px, 640px high, on #f5f5f5" in found.pages[1].measures, "what stands beside"
        assert "#00ff00" not in found.pages[1].measures, "what the site lets everybody close"
        assert "#0000ff" not in first, "a question about cookies isn't part of the design"
        large, phone = (Image.open(BytesIO(shot)) for shot in (found.pages[0].large, found.pages[0].phone or b""))
        assert large.width == 640 and large.height > 500 and phone.width in (292, 293) and phone.height > large.height
        assert "Find the best food" in found.words() and "whole night" in found.words()
        assert [about for _, about in found.pictures][:2] == ["Tiffin", "Dish 0"] and found.logo
        assert Image.open(BytesIO(found.logo)).size == (240, 56)

        # What isn't theirs is only looked at.
        other = study.study(f"{address}/", browser, is_theirs=False)
        assert other and not other.pictures and not other.logo and not other.pages[0].words
        wall = study.study(f"{address}/wall", browser, is_theirs=False)
        assert wall and "#00ff00" in wall.pages[0].measures, "a sign-in that can't be closed stays"
        # A site that doesn't want it isn't pressed, and no address leads to this PC.
        assert study.study(f"{address}/robots", browser, is_theirs=False) is None
        assert study.study(f"{address}/nowhere", browser, is_theirs=False) is None
        monkeypatch.setattr(study, "is_public", lambda host: False)
        before = len(asked)
        assert study.study(f"{address}/", browser, is_theirs=False) is None and len(asked) == before
    finally:
        browser.close()


def test_the_logo_and_pictures_of_the_owner_come_along(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service, "taken_from", lambda address, web, seen=(): [])
    task = service._Task("mine, but new", None, "https://x.example", is_theirs=True)                     # type: ignore[arg-type]
    tools = Tools(None, None, None, None, CancelToken())                                                  # type: ignore[arg-type]
    order = service._order(task, "English", tools, original(logo=jpeg()))
    assert [picture.key for picture in order.pictures] == [LOGO] and order.like == "" and "Hello" in order.seen and LOGO in order.seen
