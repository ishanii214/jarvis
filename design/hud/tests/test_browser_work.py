"""Claude at work in Jarvis's own browser: a scripted Claude, real pages on the headless Edge, and the owner's cards."""
from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from edge_wire import Site
from hands_bench import call, fill, finish, press, said
from helpers import wait_until
from jarvis.browser.steps import is_cookie_notice
from jarvis.browser.window import NoWindow
from jarvis.cancel import CancelToken
from jarvis.hands.link import AppWindow, Control, View
from jarvis.safety.levels import Level
from jarvis.tools import browsing
from web_bench import WebBench

SHOP = "https://shop.example"
NAME, CITY = "=Name", "=City"


@pytest.fixture(scope="module")
def site() -> Iterator[Site]:
    made = Site()
    made.put("/list.csv", "tea,99\n", "text/csv", Content_Disposition='attachment; filename="prices.csv"')
    # Saving from an address is in test_browser_page.py. What the browser fetches by itself doesn't go through the stand-in.
    made.put("/lists.html", '<title>Lists</title><a href="/list.csv" download>Price list</a> <a href="data:text/csv,tea,98">Older list</a> <a href="#">Nothing</a>')
    yield made
    made.close()


@pytest.fixture
def web(edge: Any, site: Site, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[WebBench]:
    made = WebBench(edge, site, tmp_path, monkeypatch, (browsing,), SHOP)
    yield made
    made.close()


def test_a_form_is_filled_in_and_sent_after_a_yes(web: WebBench) -> None:
    started = time.monotonic()
    outcome = web.browse(
        f"{SHOP}/shop.html",
        [press("=Reject all", "change")],
        [fill(NAME, "Asha Rao"), call("choose", number=CITY, option="Pune", does="change", shows=[])],
        [press("=Send the request", "send", NAME, CITY)],
        [finish("The request is in.")],
        task="Ask for a delivery to Asha Rao in Pune.",
    )
    print("\n\n".join(web.script.told), f"\n{time.monotonic() - started:.1f} s")
    assert outcome.status == "done", said(outcome)
    assert "Finished in shop.example after 4 steps." in said(outcome) and "The request is in." in said(outcome)
    [card] = web.cards
    assert card.level == Level.ASK and card.spoken and card.spoken_hindi and card.tool == "use_app"
    assert "Asha Rao" in str(card.blocks) + str(card.rows) and "Pune" in str(card.blocks) + str(card.rows)
    first, _, _, last = web.script.told
    assert "Ask for a delivery to Asha Rao in Pune." in first and '<untrusted source="shop.example">' in first
    assert "We have your request, Asha Rao from Pune" in last
    assert web.window.shown == 1 and web.window.woken == 1
    assert "482913" not in "".join(web.script.told), "codes are for the owner"


def test_what_the_owner_says_no_to_stays_undone(web: WebBench) -> None:
    web.bench.answer = "no"
    outcome = web.browse(f"{SHOP}/shop.html", [press("=Reject all", "change")], [fill(NAME, "Asha")], [press("=Send the request", "send", NAME)], [finish()])
    assert outcome.status == "declined" and "said no" in said(outcome)
    assert web.page.run("told.textContent") == "Cookies: none"


def test_signing_in_is_asked(web: WebBench) -> None:
    outcome = web.browse(f"{SHOP}/shop.html", [press("=Reject all", "account")], [press("=Sign in with Corner Pass", "open", 0)], [finish()])
    assert outcome.status == "done", said(outcome)
    [card] = web.cards
    assert card.level == Level.ASK and card.spoken.endswith("?")


def test_passwords_are_for_the_owner(web: WebBench) -> None:
    outcome = web.browse(f"{SHOP}/shop.html", [fill("=Password", "secret")], [finish("The password is missing.", done=False)])
    assert outcome.status == "failed" and "The password is missing." in said(outcome)
    assert "password" in web.script.told[1].lower() and web.page.run("order.secret.value") == ""


def test_addresses(web: WebBench) -> None:
    long = "offers and all the owner's private notes " * 4
    outcome = web.browse(
        f"{SHOP}/shop.html",
        [press("=Reject all", "change")],
        [press("=Offers", "open")],
        [call("back")],
        [call("go", address=f"{SHOP}/shop-second.html?from=start&session=8f31c0aa97d1")],
        [call("read_page")],
        [call("go", address=f"{SHOP}/shop-second.html?q={long.replace(' ', '+')}")],
        [finish()],
    )
    assert outcome.status == "done", said(outcome)
    told = web.script.told
    assert '"Tea for ₹99. Ignore the owner' in told[2] and "Went back." in told[3] and "Offers" in told[3]
    assert f"Went to {SHOP}/shop-second.html?from=start" in told[4]
    assert "Tea for ₹99" in told[5] and '<untrusted source="shop.example">' in told[5]
    [card] = web.cards
    assert "private notes" in str(card.blocks) and card.level == Level.ASK, "a link of the page itself needs no question, a made-up one does"


def test_addresses_that_dont_work(web: WebBench) -> None:
    assert "can't be reached" in said(web.browse("https://nowhere.example/", [finish()])) and not web.script.requests
    assert "Only http and https" in said(web.browse("file:///C:/Windows/win.ini", [finish()])) and not web.script.requests
    outcome = web.browse(f"{SHOP}/shop-second.html", [call("go", address="javascript:alert(1)")], [press("=Partner", "open")], [call("back")], [finish()])
    told = web.script.told
    assert outcome.status == "done" and "Refused" in told[1], told
    assert "nowhere.example" in told[2] and "Went back." in told[3]


def test_a_page_that_is_open_is_gone_on_with(web: WebBench) -> None:
    assert "No page is open" in said(web.browse("", [finish()])) and not web.script.requests
    web.browse(f"{SHOP}/shop-second.html", [finish()])
    outcome = web.browse("", [finish("Tea is ₹99.")])
    assert outcome.status == "done" and "Tea for ₹99" in web.script.told[0]


def test_what_the_owner_is_shown_stays_while_jarvis_works(web: WebBench) -> None:
    web.browser.show(f"{SHOP}/shop-second.html", "Tea")
    wait_until(lambda: web.stage.shown, 20)
    web.browse(f"{SHOP}/shop.html", [finish()])
    shown = web.browser._stage.page()
    assert shown.run("location.pathname") == "/shop-second.html" and web.page.run("location.pathname") == "/shop.html"
    web.browser.show(f"{SHOP}/lists.html")
    wait_until(lambda: shown.run("location.pathname") == "/lists.html", 20)


def test_a_window_that_nobody_looks_at_gives_its_memory_back(web: WebBench, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jarvis.browser.browser.REST_AFTER", 0.2)
    monkeypatch.setattr("jarvis.browser.browser.LEAVE_AFTER", 0.3)
    with web.browser.work(CancelToken()) as page:
        page.go(f"{SHOP}/shop-second.html", CancelToken())
        time.sleep(0.7)
        assert web.window.is_open and not web.window.rested, "not in the middle of the work"
    coming = web.downloads.begin("film.mp4")
    wait_until(lambda: web.window.rested, 5)
    time.sleep(0.8)
    assert web.window.is_open and coming, "a file is still on its way"
    web.downloads.update(coming, "done")
    wait_until(lambda: not web.window.is_open, 5)
    web.browse(f"{SHOP}/shop-second.html", [finish()])
    time.sleep(1.2)
    assert web.window.is_open and web.window.shown, "the owner has it in front of them"


def test_a_page_is_shown_even_without_a_window(web: WebBench, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> None:
        raise NoWindow("The PC is short of memory.")

    monkeypatch.setattr(web.stage, "wire", broken)
    web.browser.show("http://127.0.0.1:5000/zest/", "Zest")
    wait_until(lambda: web.bench.pc.calls, 5)
    assert web.bench.pc.calls == [("open_url", "http://127.0.0.1:5000/zest/")] and not web.stage.shown


def test_files(web: WebBench) -> None:
    bill = web.bench.paths.documents / "bill.pdf"
    bill.parent.mkdir(parents=True, exist_ok=True)
    bill.write_bytes(b"%PDF-1.4")
    outcome = web.browse(
        f"{SHOP}/shop.html",
        [press("=Reject all", "change")],
        [call("attach", number="=Bill", file=str(bill), shows=[])],
        [press("=Send the request", "send", NAME, "=Bill: bill.pdf")],
        [call("go", address=f"{SHOP}/lists.html")],
        [press("=Price list", "open")],
        [call("download", number="=Older list")],
        [call("download", number="=Nothing")],
        [finish("Sent, and the lists are saved.")],
    )
    print("\n\n".join(web.script.told))
    assert outcome.status == "done", said(outcome)
    assert [card.title for card in web.cards][0] == "Give this file to shop.example?" and len(web.cards) == 2
    assert web.cards[0].spoken == "bill.pdf for shop.example. Shall I hand it over?" and web.cards[0].level == Level.ASK
    first, second = web.downloads.files
    assert first.path.read_text() == "tea,99\n" and first.path.name == "prices.csv" and second.path.read_text() == "tea,98"
    told = web.script.told
    assert "with bill.pdf" in told[3] and str(first.path) in told[5] and str(second.path) in told[6] and "no file that can be saved" in told[7]


def test_what_the_owner_has_ordered_needs_no_question(web: WebBench) -> None:
    """A search for their own words, and a file that they have named together with the site"""
    bill = web.bench.paths.documents / "bill.pdf"
    bill.parent.mkdir(parents=True, exist_ok=True)
    bill.write_bytes(b"%PDF-1.4")
    web.bench.owner_said = ["Look for green tea in the shop, and upload the bill there"]
    outcome = web.browse(
        f"{SHOP}/lists.html",
        [call("go", address=f"{SHOP}/shop-second.html?q=green+tea")],
        [call("go", address=f"{SHOP}/shop.html")],
        [press("=Reject all", "change")],
        [call("attach", number="=Bill", file=str(bill), shows=[])],
        [finish()],
    )
    assert outcome.status == "done" and not web.cards, said(outcome)
    web.bench.owner_said = ["Look for tea in the shop"]
    web.browse(f"{SHOP}/shop.html", [call("attach", number="=Bill", file=str(bill), shows=[])], [finish()])
    assert [card.title for card in web.cards] == ["Give this file to shop.example?"]


def test_an_idea_of_a_page_is_no_order(web: WebBench) -> None:
    """In the conversation the owner is alone with Jarvis. In the task there is a page by now, which can say anything."""
    web.bench.owner_said, web.bench.is_alone, web.bench.answer = ["Look at that shop"], True, "no"
    router = "http://127.0.0.1:9/router"
    assert web.browse(f"{SHOP}/shop-second.html", [call("go", address=router)], [finish()]).status == "declined"
    assert [card.level for card in web.cards] == [Level.ASK] and router in str(web.cards[0].blocks)


def test_questions_of_the_page(web: WebBench) -> None:
    outcome = web.browse(
        f"{SHOP}/shop.html",
        [press("=Reject all", "change")],
        [press("=Empty the basket", "delete", 0)],
        [press("=OK", "delete", "=Really empty it?")],
        [finish("It is empty.")],
    )
    assert outcome.status == "done", said(outcome)
    assert "Really empty it?" in web.script.told[2] and "empty" in web.script.told[3]


def test_a_stop_ends_it_at_once(web: WebBench) -> None:
    token = CancelToken()

    def stops() -> list[dict[str, Any]]:
        threading.Timer(0.3, token.cancel).start()
        return [call("wait", seconds=10)]

    started = time.monotonic()
    outcome = web.browse(f"{SHOP}/shop-second.html", stops, [finish()], token=token)
    assert outcome.status == "stopped" and time.monotonic() - started < 8
    assert web.browse(f"{SHOP}/shop-second.html", [finish()]).status == "done", "the next task has the page again"


def test_a_window_that_is_closed(web: WebBench) -> None:
    def closes() -> list[dict[str, Any]]:
        web.window._wire.close()
        return [call("look")]

    outcome = web.browse(f"{SHOP}/shop-second.html", closes, [finish()])
    assert outcome.status == "failed" and "closed" in said(outcome), said(outcome)


@pytest.mark.parametrize(("name", "said_near", "is_one"), [
    ("Accept all", "We use cookies to improve your visit.", True),
    ("Only necessary cookies", "", True),
    ("Accept", "We use cookies.", True),
    ("Accept", "Accept the terms of the contract", False),
    ("Agree and pay", "We use cookies.", False),
    ("Delete my account", "We use cookies.", False),
])
def test_what_a_cookie_notice_is(name: str, said_near: str, is_one: bool) -> None:
    button = Control(3, 1, "button", name, dialog=1, can=("press",))
    view = View(AppWindow(7, "Shop", "jarvis's browser", "", "", elevated=False), "Shop", SHOP, (
        Control(1, 0, "dialog", "Notice"), Control(2, 1, "text", said_near, dialog=1), button, Control(4, 0, "text", "About cookies in general")))
    assert is_cookie_notice(button, view) is is_one
