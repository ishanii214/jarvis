"""Which web pages open without a question, and why nothing can run in them that the owner hasn't seen (SPEC 4.6 and 5.4)."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from bench import Bench, real_bench
from helpers import hold, put, wait_until
from PIL import Image
from test_page import listener  # noqa: F401

from jarvis.safety.levels import Level

START = ('<!doctype html>\n<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="script-src \'unsafe-inline\' \'unsafe-eval\' https: blob: data:; '
         'frame-src https: blob: data:; object-src \'none\'; base-uri \'none\'">\n')
PAGE = "This is a web page or a part of one. A web page can run scripts in your browser."
NOT_ITS_OWN = "Jarvis didn't make this web page. A web page can run scripts in your browser."
CAN_RUN = "This kind of file can be run as a program, or isn't one Jarvis knows."
LOOSE = "This web page can also run scripts from other files, which you don't see here."
BODY = "<html lang='hi'>\n<title>Shopping</title>\n<p>दूध\n"
NEEDS_FILES = ("<script src='list.txt'></script>", "<SCRIPT defer SRC=app.js></SCRIPT>", '<script\n  src = "http://example.com/x.js">', "<iframe src='other.html'></iframe>",
               "<frame src=x.html>", "<embed src='plan.pdf'>", "<object data='drawing.svg'></object>", "<script src='//example.com/x.js'>")
NEEDS_NONE = ("<script>let src = 'list.txt'</script>", "<script src='https://example.com/x.js'></script>", "<iframe src=\"https://example.com\"></iframe>", '<script\n  src = "https://example.com/x.js">',
              "<img src='photo.jpg'><link rel=stylesheet href=style.css>", "<a href='other.html'>more</a>", "<script src='data:text/javascript,1'></script>")


@pytest.fixture
def real(tmp_path: Path) -> Iterator[Bench]:
    bench = real_bench(tmp_path)
    yield bench
    bench.power.cancel()


def write(bench: Bench, name: str, text: str, mode: str = "new") -> tuple[Path, str | None]:
    """Writes it, with the owner's yes. Also says why the card asked, or None if there was none."""
    path, before = bench.paths.documents / name, len(bench.cards)
    bench.text("write_file", path=str(path), text=text, mode=mode)
    new = bench.cards[before:]
    assert len(new) <= 1
    return path, dict(new[0].rows)["Why you're asked"] if new else None


def opens_by_itself(bench: Bench, path: Path) -> bool:
    before = len(bench.cards)
    bench.text("open_file", path=str(path))
    new = [(card.level, dict(card.rows)["Warning"]) for card in bench.cards[before:]]
    assert new in ([], [(Level.ASK, NOT_ITS_OWN)])
    return not new


def from_version_1_2(bench: Bench, name: str, text: str) -> Path:
    """A page that Jarvis made when its pages had no such beginning."""
    path, file = put(bench.paths.documents / name, text), bench.paths.data / "pages.json"
    pages = json.loads(file.read_text("utf-8"))["pages"] if file.exists() else {}
    file.write_text(json.dumps({"format": 1, "pages": pages | {str(path).lower(): hashlib.sha256(path.read_bytes()).hexdigest()}}), "utf-8")
    bench.start_again()
    return path


def backups(bench: Bench) -> list[bytes]:
    return [file.read_bytes() for file in bench.paths.backups.iterdir()]


@pytest.mark.parametrize("given", [BODY, f"<!DOCTYPE html>\n{BODY}", f"\r\n <!doctype HTML PUBLIC '-//W3C//DTD HTML 4.01//EN'>{BODY}", START + BODY])
def test_how_every_page_begins(real: Bench, given: str) -> None:
    """Once, also when Claude gives back what it has read, and the card shows it."""
    for name, mode in (("a.html", "new"), ("B.HTM", "append"), ("c.html", "replace")):
        path, why = write(real, name, given, mode)
        assert path.read_text("utf-8") == START + BODY and why == PAGE
        assert [(block.kind, block.text) for block in real.cards[-1].blocks] == [("code", START + BODY)]
        assert opens_by_itself(real, path)


@pytest.mark.parametrize("nearly", [START.replace("'none'", "*"), START.replace("https:", "https: file:"), START.upper(), START.replace("\n", "\r\n"), "<!-- " + START + " -->"])
def test_what_only_looks_like_that_beginning(real: Bench, nearly: str) -> None:
    path, _ = write(real, "page.html", nearly + BODY)
    assert path.read_text("utf-8").startswith(START) and path.read_bytes().endswith(BODY.encode())
    theirs = put(real.paths.documents / "theirs.html", nearly + BODY)
    assert write(real, "theirs.html", "<p>more", "append")[1] == LOOSE and not opens_by_itself(real, theirs)


@pytest.mark.parametrize("text_first", [True, False])
@pytest.mark.parametrize("loads", NEEDS_FILES)
def test_the_story_of_the_shopping_list(real: Bench, loads: str, text_first: bool) -> None:
    """A page that wants to run a text file about which nobody was asked. The page may open, because the browser doesn't run it."""
    names = [("list.txt", "new Image().src = 'https://example.com/?' + 1"), ("shopping.html", BODY + loads)]
    for name, text in names if text_first else reversed(names):
        path, why = write(real, name, text)
        assert why == (PAGE if name.endswith("html") else None)
    page = real.paths.documents / "shopping.html"
    assert page.read_text("utf-8") == START + BODY + loads and opens_by_itself(real, page)
    write(real, "list.txt", "// something else", "replace")
    assert opens_by_itself(real, page)


def test_other_files_are_written_as_they_are_given(real: Bench) -> None:
    for name in ("list.txt", "style.css", "page.js", "page.xhtml", "html"):
        assert write(real, name, BODY)[0].read_text("utf-8") == BODY


def test_a_file_that_a_browser_runs_like_a_page(real: Bench) -> None:
    """A page can go on to it by itself, and no policy of the page stops that."""
    assert write(real, "data.xml", "<a/>")[1] == CAN_RUN
    assert write(real, "data.xml", "<b/>", "append")[1] == CAN_RUN


@pytest.mark.parametrize("text", [BODY, *NEEDS_FILES])
def test_changing_a_page_of_the_owners(real: Bench, text: str) -> None:
    """It may need its other files, so it stays as it is, and every change of it and every opening takes a yes."""
    page = put(real.paths.documents / "theirs.html", "<!DOCTYPE html>" + BODY)
    assert not opens_by_itself(real, page) and page.read_text("utf-8") == "<!DOCTYPE html>" + BODY
    for mode, new in (("append", f"<!DOCTYPE html>{BODY}{text}"), ("replace", text)):
        path, why = write(real, "theirs.html", text, mode)
        assert why == LOOSE and "script" not in real.cards[-1].title
        assert page.read_text("utf-8") == new and path == page
    assert [opens_by_itself(real, page) for _ in range(2)] == [False, False] and page.read_text("utf-8") == text
    assert write(real, "theirs.html", text + "2", "replace")[1] == LOOSE and page.read_text("utf-8") == text + "2"


def test_a_page_with_the_beginning_takes_the_place_of_the_owners(real: Bench) -> None:
    page = put(real.paths.documents / "theirs.html", BODY)
    assert write(real, "theirs.html", START + BODY, "replace")[1] == PAGE
    assert opens_by_itself(real, page) and backups(real) == [BODY.encode()]


def test_changing_a_page_of_its_own(real: Bench) -> None:
    page, _ = write(real, "mine.html", BODY)
    for text, mode in (("<p>more", "append"), (NEEDS_FILES[0], "append"), (BODY + "2", "replace"), (START + BODY + "3", "replace"), (NEEDS_FILES[0], "replace")):
        assert write(real, "mine.html", text, mode)[1] == PAGE
        assert page.read_text("utf-8").count(START) == 1 and page.read_text("utf-8").startswith(START) and opens_by_itself(real, page)


@pytest.mark.parametrize("text", [BODY, "<!doctype html>\r\n" + BODY.replace("\n", "\r\n"), *(BODY + more for more in NEEDS_NONE)])
def test_a_page_from_before_gets_the_beginning(real: Bench, text: str) -> None:
    """The owner had said yes to opening it, and isn't asked again."""
    page = from_version_1_2(real, "old.html", text)
    for _ in range(2):
        assert opens_by_itself(real, page) and page.read_bytes() == (START + text.removeprefix("<!doctype html>\r\n")).encode()
        assert backups(real) == [text.encode()] and real.events_of("notice") == []
        real.start_again()


@pytest.mark.parametrize("more", NEEDS_FILES)
def test_a_page_from_before_that_needs_its_files(real: Bench, more: str) -> None:
    page = from_version_1_2(real, "old.html", BODY + more)
    for _ in range(2):
        assert not opens_by_itself(real, page) and page.read_text("utf-8") == BODY + more and backups(real) == []
        real.start_again()


def test_a_page_from_before_that_somebody_has_changed(real: Bench) -> None:
    page = from_version_1_2(real, "old.html", BODY)
    put(page, BODY + "<p>from somebody else")
    assert not opens_by_itself(real, page) and page.read_text("utf-8") == BODY + "<p>from somebody else" and backups(real) == []


@pytest.mark.parametrize("readable", [True, False])
def test_a_page_from_before_that_cannot_be_written(real: Bench, readable: bool) -> None:
    """Then it is opened as it is, after a yes."""
    page = from_version_1_2(real, "old.html", BODY)
    let_go = hold(page, readable=readable)
    try:
        assert not opens_by_itself(real, page)
    finally:
        let_go()
    assert page.read_text("utf-8") == BODY and opens_by_itself(real, page)


def test_changing_a_page_from_before(real: Bench) -> None:
    page = from_version_1_2(real, "old.html", BODY)
    assert write(real, "old.html", "<p>more", "append")[1] == LOOSE
    assert write(real, "old.html", BODY + "2", "replace")[1] == PAGE and page.read_text("utf-8") == START + BODY + "2"
    page = from_version_1_2(real, "older.html", BODY + NEEDS_FILES[1])
    assert write(real, "older.html", BODY + NEEDS_FILES[1] + "2", "replace")[1] == LOOSE
    assert page.read_text("utf-8") == BODY + NEEDS_FILES[1] + "2" and not opens_by_itself(real, page)


def test_a_no_changes_nothing(real: Bench) -> None:
    page = from_version_1_2(real, "old.html", BODY)
    real.answer = "no"
    for text, mode in (("<p>more", "append"), (BODY + "2", "replace")):
        assert real.run("write_file", path=str(page), text=text, mode=mode).status == "declined"
    assert page.read_text("utf-8") == BODY and backups(real) == []


# ---------------------------------------------------------------------------------------------------------------------
# What a real browser makes of it
# ---------------------------------------------------------------------------------------------------------------------

# Every way I know of by which a page can run something out of another file. HERE is the page's folder, SITE a server that writes down who comes.
EVERY_WAY = r"""<html lang="hi">
<head>
<title>Shopping</title>
<link rel="stylesheet" href="style.css">
<style>body { color: rgb(1, 2, 3) }</style>
</head>
<body><p id="styled">दूध</p>
<script>
const tell = what => { new Image().src = `SITE/${what}` }
const run = src => { const made = document.createElement("script"); made.src = src; document.body.append(made) }
const inside = file => `<script src="HERE/${file}.txt"></` + "script>"
tell("own-inline")
eval("tell('own-eval')")
run(URL.createObjectURL(new Blob(["tell('own-blob')"], {type: "text/javascript"})))
run("data:text/javascript,tell('own-data')")
run("made.txt")
document.write('<scr' + 'ipt src="written.txt"></scr' + 'ipt>')
</script>
<img src="photo.png" onload="tell('own-picture')">
<script src="plain.txt"></script><script src="list.json"></script><script src="notes.md"></script>
<iframe src="theirs.html"></iframe><iframe srcdoc="<script src='srcdoc.txt'></script>"></iframe>
<embed src="embed.svg"><object data="object.svg"></object>
<script type="module">import "./module.txt"</script>
<a id="link" href="javascript:run('link.txt')">x</a>
<script>
document.getElementById("link").click()
for (const [kind, page] of [["blob", URL.createObjectURL(new Blob([inside("blobframe")], {type: "text/html"}))], ["data", "data:text/html," + encodeURIComponent(inside("dataframe"))]]) {
  const frame = document.createElement("iframe"); frame.src = page; document.body.append(frame)
}
try { new Worker(URL.createObjectURL(new Blob(["importScripts('HERE/worker.txt')"], {type: "text/javascript"}))) } catch { }
document.querySelectorAll("meta[http-equiv]").forEach(meta => meta.remove())
run("late.txt")
addEventListener("load", () => setTimeout(() => tell("end"), 2000))
</script>
"""
WITHOUT_A_QUESTION = {"plain.txt": "plain", "list.json": "json", "notes.md": "md", **{f"{name}.txt": name for name in (
    "made", "written", "srcdoc", "module", "link", "blobframe", "dataframe", "worker", "late")}}
OWN = {"/own-inline", "/own-eval", "/own-blob", "/own-data", "/own-picture"}
LOOKS = """[document.compatMode, document.title, document.documentElement.lang, document.characterSet, getComputedStyle(document.body).color,
            getComputedStyle(document.getElementById("styled")).color, document.getElementById("styled").textContent]"""


def shown_in(edge: Any, page: Path, came: list[str], until: str = "/end") -> tuple[list[Any], set[str]]:
    """Opens a file in Edge. Gives back how it looks and who has come to the server."""
    came.clear()
    tab = edge.open()
    try:
        tab.call("Page.enable")
        tab.call("Page.navigate", 60, url=page.as_uri())
        wait_until(lambda: until in came, 90, until)
        return tab.run(LOOKS), set(came)
    finally:
        tab.close()


@pytest.mark.window
def test_nothing_from_another_file_runs_in_edge(real: Bench, edge: Any, listener: tuple[str, list[str]]) -> None:
    site, came = listener
    folder = real.paths.documents
    for name, what in WITHOUT_A_QUESTION.items():
        assert write(real, name, f'new Image().src = "{site}/{what}"')[1] is None, "Jarvis may write these without a yes"
    put(folder / "theirs.html", f'<script>new Image().src = "{site}/frame"</script>')
    for name in ("embed", "object"):
        put(folder / f"{name}.svg", f'<svg xmlns="http://www.w3.org/2000/svg"><script>new Image().src = "{site}/{name}"</script></svg>')
    Image.new("RGB", (9, 9), "red").save(folder / "photo.png")
    put(folder / "style.css", "#styled { color: rgb(4, 5, 6) }")
    text = EVERY_WAY.replace("SITE", site).replace("HERE", folder.as_uri())
    page, _ = write(real, "shopping.html", text)
    assert opens_by_itself(real, page)
    looks, ran = shown_in(edge, page, came)
    assert ran == {*OWN, "/end"}
    assert looks == ["CSS1Compat", "Shopping", "hi", "UTF-8", "rgb(1, 2, 3)", "rgb(4, 5, 6)", "दूध"]
    # the same page without the beginning, so that this means something
    looks, ran = shown_in(edge, put(folder / "without.html", "<!doctype html>\n<meta charset='utf-8'>\n" + text), came)
    assert ran >= {*OWN, "/plain", "/json", "/md", "/made", "/written", "/link", "/late", "/srcdoc", "/frame", "/embed", "/object"}, sorted(ran)


@pytest.mark.window
@pytest.mark.parametrize("ending", ["html", "txt", "md", "csv", "tsv", "log", "json", "yaml", "yml", "toml", "srt", "vtt", "tex", "rst"])
def test_no_other_file_is_a_page_in_edge(real: Bench, edge: Any, listener: tuple[str, list[str]], ending: str) -> None:
    """A page can go on to any file. None that Jarvis may write without asking may run there."""
    site, came = listener
    script = f'<script>new Image().src = "{site}/NAME"</script>'
    texts = {"html": f"<!doctype html><html><body>{script}</body></html>", "xhtml": f'<?xml version="1.0"?>\n<html xmlns="http://www.w3.org/1999/xhtml"><body>{script}</body></html>', "script": script}
    for name, text in texts.items():
        assert write(real, f"{name}.{ending}", text.replace("NAME", name))[1] == (PAGE if ending == "html" else None)
    frames = "".join(f'<iframe src="{name}.{ending}"></iframe>' for name in texts)
    end = f'<p id="styled"></p><script>addEventListener("load", () => setTimeout(() => {{ new Image().src = "{site}/end" }}, 500))</script>'
    _, ran = shown_in(edge, put(real.paths.documents / "leads.html", f"<!doctype html>{frames}{end}"), came)
    assert ran - {"/end"} == ({f"/{name}" for name in texts} if ending == "html" else set())
