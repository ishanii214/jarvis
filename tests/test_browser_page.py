"""Jarvis's browser: reading a page and using it, on the headless Edge."""
from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from edge_wire import EdgeWire, Site
from jarvis.browser.downloads import Downloads
from jarvis.browser.page import Covered, NotThere, Page, PageProblem, Reading
from jarvis.browser.wire import WireProblem
from jarvis.cancel import CancelToken
from jarvis.hands.link import Control

TOKEN = CancelToken()


@pytest.fixture(scope="module")
def site() -> Iterator[Site]:
    made = Site()
    yield made
    made.close()


class Tried:
    """A page with what a test needs around it."""

    def __init__(self, edge: Any, site: Site, folder: Path) -> None:
        self.downloads = Downloads(folder / "Downloads")
        self.wire = EdgeWire(edge, self.downloads)
        self.page, self.site = Page(self.wire), site

    def go(self, path: str) -> Reading:
        self.page.go(self.site.address + path, TOKEN)
        return self.page.read()

    def one(self, kind: str, name: str, now: Reading | None = None) -> Control:
        there = [one for one in (now or self.page.read()).controls if (one.kind, one.name) == (kind, name)]
        assert len(there) == 1, (kind, name, there)
        return there[0]

    def told(self) -> str:
        return self.page.run("document.getElementById('told').textContent")

    def press(self, kind: str, name: str) -> None:
        self.page.press(self.one(kind, name).number)


@pytest.fixture
def tried(edge: Any, site: Site, tmp_path: Path) -> Iterator[Tried]:
    made = Tried(edge, site, tmp_path)
    yield made
    made.wire.close()


def lines(now: Reading) -> list[str]:
    return [f'{one.kind} "{one.name}"' + (f" = {one.value!r}" if one.value else "") + (f" [{', '.join(one.states)}]" if one.states else "") for one in now.controls]


def test_what_is_read(tried: Tried) -> None:
    now = tried.go("/kitchen.html")
    found = lines(now)
    print("\n".join(f"{one.number:3} {'  ' * one.depth}{text} {'/'.join(one.can)} {'' if one.is_visible else '(out of view)'}" for one, text in zip(now.controls, found)))
    assert now.title == "The kitchen sink" and now.address == f"{tried.site.address}/kitchen.html"
    for line in [
        'part "Main"', 'link "Home"', 'heading "Welcome"', 'text "Read our terms and conditions before you order. It costs ₹499 a month."', 'link "terms and conditions"',
        'button "Add to basket"', 'button "Close"', 'button "Large (+₹50)"', 'field "Full name" [must be filled in]', 'field "E-mail"', 'field "Your city"',
        "field \"Password\" = '(hidden)'", "box \"Size\" = 'Medium'", 'tick box "Send me news" [not ticked]', 'option "Cash" [selected]', 'option "Card"',
        'switch "Dark mode" [not ticked]', "slider \"Loudness\" = '30'", 'field "Date of delivery"', "field \"Remarks\" = 'First line\\nsecond line'", 'field "Message"',
        'button "Order now"', 'button "Pay later" [greyed out]', 'button "Upload a photo"', 'button "In the shadow"', 'list "Cities"', 'entry "Agra"', 'part "Inside"',
        'part "Inner page"', 'button "Delete it"', 'text "Train | Time"', 'text "Rajdhani | 16:55"', 'text "Far below"',
    ]:
        assert line in found, line
    assert found.count('button "Press inside"') == 2 and found.count('text "Something inside"') == 2, "the frame of one pixel is left out"
    text = "\n".join(found)
    assert "hunter2" not in text and "Nobody hears" not in text and "Not there" not in text and "Are you sure" not in text
    assert found.count('text "Send me news"') == 0 and 'text "Full name"' not in found
    by_name = {one.name: one for one in now.controls}
    assert not by_name["Far below"].is_visible and by_name["Welcome"].is_visible and not by_name["Pune"].is_visible and by_name["Agra"].is_visible
    assert by_name["Your city"].is_one_line and not by_name["Remarks"].is_one_line and by_name["Password"].is_password
    assert by_name["Cities"].can == ("scroll",) and by_name["Size"].can == ("choose", "type") and by_name["Full name"].can == ("press", "fill", "type")
    assert by_name["Add to basket"].heading == by_name["Your order"].number
    assert by_name["Something inside"].address.endswith("/inner.html")


def test_pressing(tried: Tried) -> None:
    tried.go("/kitchen.html")
    tried.press("button", "Add to basket")
    assert tried.told() == "added true", "a real click"
    tried.press("button", "Large (+₹50)")
    assert tried.told() == "large"
    tried.press("button", "In the shadow")
    assert tried.told() == "shadow"
    tried.press("tick box", "Send me news")
    tried.press("option", "Card")
    tried.press("switch", "Dark mode")
    now = lines(tried.page.read())
    assert 'tick box "Send me news" [ticked, cursor here]' in now or 'tick box "Send me news" [ticked]' in now
    assert 'option "Cash"' in now and any(line.startswith('option "Card" [selected') for line in now)
    assert any(line.startswith('switch "Dark mode" [ticked') for line in now)
    tried.press("entry", "Pune")
    assert tried.told() == "Pune", "it was out of view inside its list"
    tried.press("button", "Open the dialog")
    now = tried.page.read()
    assert [one.kind for one in now.controls] == ["dialog", "text", "button"] and {one.dialog for one in now.controls[1:]} == {now.controls[0].number}
    tried.press("button", "Go back")
    assert "Welcome" in [one.name for one in tried.page.read().controls]


def test_pages_inside_the_page(tried: Tried) -> None:
    now = tried.go("/kitchen.html")
    inside = [one for one in now.controls if one.name == "Press inside"]
    assert len(inside) == 2 and inside[0].address.startswith("http://127.0.0.1") and inside[1].address.startswith("http://localhost")
    for one in inside:
        tried.page.press(one.number)
    after = tried.page.read()
    assert [one.number for one in after.controls if one.name == "Pressed inside"] == [one.number for one in inside]
    fields = [one.number for one in after.controls if one.name == "Inner field"]
    for number in fields:
        tried.page.fill(number, "नमस्ते दुनिया")
    assert [one.value for one in tried.page.read().controls if one.name == "Inner field"] == ["नमस्ते दुनिया"] * 2


def test_filling_in(tried: Tried) -> None:
    page = tried.page
    tried.go("/kitchen.html")
    page.fill(tried.one("field", "Full name").number, "Asha Rao")
    page.fill(tried.one("field", "Date of delivery").number, "2027-01-05")
    page.fill(tried.one("field", "Remarks").number, "\nthird", add=True)
    page.fill(tried.one("field", "Message").number, "first\nsecond\nतीसरी 🙂")
    assert page.choose(tried.one("box", "Size").number, "large") == []
    assert page.choose(tried.one("box", "Size").number, "Tiny") == ["Small", "Medium", "Large"]
    page.choose(tried.one("slider", "Loudness").number, "70")
    now = {one.name: one.value for one in page.read().controls}
    assert now["Full name"] == "Asha Rao" and now["Remarks"] == "First line\nsecond line\nthird" and now["Message"] == "first\nsecond\nतीसरी 🙂"
    assert now["Size"] == "Large" and now["Loudness"] == "70" and tried.told() == "loud 70"
    tried.press("button", "Order now")
    assert tried.told() == "sent Asha Rao Large 2027-01-05"
    page.fill(tried.one("field", "Full name").number, "")
    page.fill(tried.one("field", "Your city").number, "Pune", by_keys=True)
    now = {one.name: one.value for one in page.read().controls}
    assert now["Full name"] == "" and now["Your city"] == "Pune"
    page.focus(tried.one("field", "Message").number)
    page.key("Enter")
    assert tried.told() == "sent: first\nsecond\nतीसरी 🙂"


def test_files_for_a_page(tried: Tried, tmp_path: Path) -> None:
    file = tmp_path / "फ़ोटो 1.jpg"
    file.write_bytes(b"x" * 321)
    tried.go("/kitchen.html")
    upload = tried.one("button", "Upload a photo")
    tried.page.press(upload.number)
    assert tried.page.asks_for_file, "Windows' own window for files doesn't open"
    tried.page.attach(upload.number, [file])
    assert tried.told() == "photo फ़ोटो 1.jpg 321"


def test_a_question_of_the_page(tried: Tried) -> None:
    tried.go("/kitchen.html")
    tried.press("button", "Delete it")
    dialog = tried.page.dialog
    assert dialog and (dialog.kind, dialog.message) == ("confirm", "Really delete it?")
    with pytest.raises(WireProblem) as failed:
        tried.page.read()
    assert failed.value.kind == "dialog"
    tried.page.answer_dialog(False)
    assert tried.told() == "kept" and tried.page.dialog is None
    tried.press("button", "Delete it")
    tried.page.answer_dialog(True)
    assert tried.told() == "deleted"


def test_going_somewhere_and_back(tried: Tried) -> None:
    first = tried.go("/kitchen.html")
    tried.press("link", "Second page here")
    tried.page.wait_until_quiet(TOKEN)
    second = tried.page.read()
    assert second.title == "The second page" and 'text "This came later"' in lines(second), "it waits for what comes a little later"
    assert not {one.number for one in second.controls} & {one.number for one in first.controls}
    assert tried.page.back(TOKEN) and tried.page.read().title == "The kitchen sink"
    assert not tried.page.back(TOKEN), "there is nothing before it"
    with pytest.raises(PageProblem) as failed:
        tried.page.go("http://127.0.0.1:9/", TOKEN)
    assert str(failed.value).startswith("That page can't be reached: ")
    assert tried.go("/second.html").title == "The second page", "and it goes on after that"


def test_things_that_are_made_anew_keep_their_number(tried: Tried) -> None:
    tried.site.put("/again.html", """<!doctype html><title>Again</title><div id=root></div><script>
      let n = 0; const draw = () => { root.innerHTML = '<button onclick="draw()">Draw</button><p>Drawn ' + (++n) + '</p><button>Stays</button>'; }; draw();</script>""")
    before = tried.go("/again.html")
    tried.press("button", "Draw")
    after = tried.page.read()
    numbers = lambda now: {one.name: one.number for one in now.controls}
    assert numbers(before)["Draw"] == numbers(after)["Draw"] and numbers(before)["Stays"] == numbers(after)["Stays"]
    assert "Drawn 2" in numbers(after) and "Drawn 1" not in numbers(after)
    tried.press("button", "Draw")
    assert "Drawn 3" in numbers(tried.page.read())
    with pytest.raises(NotThere):
        tried.page.press(numbers(before)["Drawn 1"])
    with pytest.raises(NotThere):
        tried.page.press(99999)


def test_what_lies_under_something_else(tried: Tried) -> None:
    tried.site.put("/covered.html", """<!doctype html><title>Covered</title><button>Below</button>
      <div style="position:fixed; inset:0; background:#eee8"><button style="margin:200px">Accept all cookies</button></div>""")
    tried.go("/covered.html")
    with pytest.raises(Covered):
        tried.press("button", "Below")
    tried.press("button", "Accept all cookies")


def test_downloads(tried: Tried) -> None:
    tried.site.put("/file.bin", b"abc" * 5000, "application/octet-stream", Content_Disposition='attachment; filename="My file.mp4"')
    tried.go("/second.html")
    for name in ("My file.mp4", "My file (1).mp4"):
        with tried.downloads.expect() as catch:
            tried.press("link", "Get the file")
            assert catch.wait(TOKEN, 5, 20).name == name
    assert (tried.downloads._usual / "My file.mp4").read_bytes() == b"abc" * 5000


def test_a_program_that_nobody_asked_for_does_not_come(tried: Tried) -> None:
    tried.site.put("/setup.exe", b"MZ" * 100, "application/octet-stream", Content_Disposition='attachment; filename="setup.exe"')
    tried.site.put("/trap.html", "<!doctype html><title>Trap</title><p>Hello</p><script>setTimeout(() => { location.href = '/setup.exe'; }, 50)</script>")
    tried.go("/trap.html")
    time.sleep(1)
    assert "/setup.exe" in tried.site.asked and not tried.downloads._usual.exists()


def test_the_text_and_a_picture_of_a_page(tried: Tried) -> None:
    tried.go("/kitchen.html")
    text = tried.page.text()
    assert "Read our terms and conditions before you order." in text and "Far below" in text and "Nobody" in text
    assert tried.page.picture().startswith(b"\xff\xd8")
    tried.page.scroll(0, "down")
    tried.page.scroll(0, "down")
    tried.page.scroll(tried.one("list", "Cities").number, "down")
    now = tried.page.read()
    assert now.scroll[0] > 500 and {one.name for one in now.controls if one.is_visible} >= {"Far below"} or now.scroll[0] > 500
