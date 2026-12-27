"""The button "Copy" beside an answer and above a piece of code, in the page of the window."""
from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from devtools import HeadlessEdge, Page
from page_tools import LivePage, new_page, send, settle, show, state, taken
from running import Jarvis
from test_page_use import text_of

pytestmark = pytest.mark.window

ANSWER = """Here is **the plan**, boss. It has a [link](https://example.com/page).

## Monday

1. Get up
   - at *seven*
   - or later
2. Write `x = 1`

> Be kind.
> Always.

| Town | Rain |
|---|---|
| पुणे | 1,200 |

```python
print("<b>hi</b>")

print(2)
```

See https://example.org/bare and https://example.net."""
PLAIN = """Here is the plan, boss. It has a link (https://example.com/page).

Monday

1. Get up
   - at seven
   - or later
2. Write x = 1

> Be kind.
> Always.

Town\tRain
पुणे\t1,200

print("<b>hi</b>")

print(2)

See https://example.org/bare and https://example.net."""
CODE = 'print("<b>hi</b>")\n\nprint(2)'
OPEN, CLOSE = {"type": "reply_open", "time": "14:32"}, {"type": "reply_close", "note": ""}
BESIDE = "#log .jarvis > .label .copy"
WORD = "s => document.querySelector(s).dataset.word"


@pytest.fixture
def page(edge: HeadlessEdge, tmp_path: Path) -> Iterator[Page]:
    made = new_page(edge)
    show(made, tmp_path)
    yield made
    errors = made.errors()
    made.close()
    assert errors == []


def answer(page: Page, text: str = ANSWER) -> None:
    send(page, OPEN, {"type": "reply_text", "text": text}, CLOSE)
    settle(page)


def copied(page: Page, selector: str) -> tuple[str, str]:
    """What a click on this button hands over: the text, and the same with its headings and tables."""
    before = len(taken(page, "copy"))
    page.click(selector)
    number, text, html = taken(page, "copy")[before]
    send(page, {"type": "copied", "id": number, "problem": ""})
    return text, html


def test_an_answer(page: Page) -> None:
    answer(page)
    text, styled = copied(page, BESIDE)
    assert text == PLAIN
    for part in ("<strong>the plan</strong>", '<a href="https://example.com/page">link</a>', "<h3>Monday</h3>", '<ol start="1"><li><p>Get up</p><ul><li>', "<em>seven</em>",
                 "<code>x = 1</code>", "<blockquote>", 'border="1"', "<th>Town</th>", "<td>पुणे</td>", 'print("&lt;b&gt;hi&lt;/b&gt;")'):
        assert part in styled, part
    assert not [part for part in ("<button", "class=", "data-", "Copy", "python") if part in styled]
    assert page.run(WORD, BESIDE) == "Copied" and page.run("s => document.querySelector(s).getAttribute('aria-label')", BESIDE) == "Copied"
    page.wait("s => document.querySelector(s).dataset.word === 'Copy'", BESIDE)
    assert page.run("s => document.querySelector(s).getAttribute('aria-label')", BESIDE) == "Copy this answer"


def test_only_the_code(page: Page) -> None:
    answer(page)
    assert text_of(page, ".code-head") == "python"
    assert copied(page, ".code .copy") == (CODE, "")
    answer(page, "Two.\n\n```\nfirst\n```\n\n- a\n\n  ```sh\n  second\n  ```")
    assert page.run("[...document.querySelectorAll('.code-head')].map(head => head.textContent)") == ["python", "Code", "sh"]
    page.run("document.querySelectorAll('.code .copy')[2].focus()")
    page.key("Enter")
    assert taken(page, "copy")[1][1:] == ["second", ""]


def test_with_its_sources(page: Page) -> None:
    """They come after the last word, and what was only said on the way is no part of the answer."""
    source = {"title": "Train times", "url": "https://trains.example/leeds", "host": "trains.example"}
    send(page, OPEN, {"type": "reply_note", "text": "I'll look it up."}, {"type": "reply_text", "text": "At nine."}, {"type": "reply_break"},
         {"type": "reply_text", "text": "Every hour."}, {"type": "reply_close", "note": "Stopped"}, {"type": "sources", "items": [source]})
    settle(page)
    text, styled = copied(page, BESIDE)
    assert text == "At nine.\n\nEvery hour.\n\nSources\n\n- Train times (https://trains.example/leeds)"
    assert '<li><a href="https://trains.example/leeds">Train times</a></li>' in styled


def test_when_it_is_there(page: Page) -> None:
    count = "document.querySelectorAll('#log .label .copy').length"
    send(page, {"type": "user", "text": "Hello", "spoken": False, "time": "14:31"}, OPEN, {"type": "reply_text", "text": "Hel"})
    settle(page)
    assert page.run(count) == 0, "the answer isn't finished"
    send(page, {"type": "reply_text", "text": "lo."}, CLOSE, OPEN, {"type": "reply_note", "text": "I'll look."}, {"type": "reply_close", "note": "Stopped"})
    settle(page)
    assert page.run(count) == 1, "nor is there anything to copy in one without an answer"
    turns = [{"who": "owner", "text": "Hi", "time": "14:03", "spoken": True, "planned": False}, {"who": "jarvis", "text": "**Hello.**", "time": "14:03"}]
    send(page, {"type": "cleared"}, {"type": "recalled", "id": "a", "when": "Yesterday, 14:03", "turns": turns}, state("idle"))
    settle(page)
    assert page.run(count) == 1 and copied(page, BESIDE)[0] == "Hello."


def test_marked_with_the_mouse(page: Page) -> None:
    """The words on the buttons aren't in the text."""
    answer(page)
    marked = page.run("(() => { getSelection().selectAllChildren(document.getElementById('log')); return String(getSelection()); })()")
    assert "the plan" in marked and "print(2)" in marked and "Copy" not in marked
    assert "Copy" not in text_of(page, "#log")


def test_windows_says_no(page: Page) -> None:
    problem = "Another program is using the clipboard right now."
    answer(page, "One.")
    answer(page, "Two.")
    for _ in range(2):
        page.click(BESIDE)
    first, second = (number for number, *_ in taken(page, "copy"))
    send(page, {"type": "copied", "id": first, "problem": problem}, {"type": "copied", "id": "unknown", "problem": ""})
    assert page.run("[...document.querySelectorAll('#log .label .copy')].map(button => button.dataset.word)") == ["Not copied", "Copy"]
    assert text_of(page, "#line") == problem
    send(page, {"type": "copied", "id": second, "problem": ""})
    assert page.run(WORD, BESIDE) == "Copied"


def test_all_the_way(edge: HeadlessEdge, jarvis: Callable[..., Jarvis], tmp_path: Path) -> None:
    p = LivePage(new_page(edge), jarvis(start=False), tmp_path)
    p.jarvis.ask("play markdown")
    p.page.wait("s => !!document.querySelector(s)", BESIDE)
    p.page.click(BESIDE)
    p.page.wait("s => document.querySelector(s).dataset.word === 'Copied'", BESIDE)
    notes = [json.loads(line) for line in p.jarvis.paths.dry_run_log.read_text(encoding="utf-8").splitlines()]
    texts = [json.dumps(note, ensure_ascii=False) for note in notes if "copy_text" in json.dumps(note)]
    assert len(texts) == 1 and "Here is everything at once" in texts[0] and "<strong>everything</strong>" in texts[0] and "**" not in texts[0]
    errors = p.page.errors()
    p.close()
    p.page.close()
    assert errors == []
