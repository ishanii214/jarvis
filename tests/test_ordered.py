"""What the owner has asked for in their own words is done without a question, and what is still asked about all the same.

How their words are understood is in test_orders.py, and what they order in other apps in test_hands_loop.py."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from bench import Bench, dry_bench, real_bench, said
from helpers import put
from test_tools import furnish, save_skill

NOTES, B, OLD = "Documents\\notes.txt", "Documents\\b.txt", "Documents\\old"
DRAFT = "https://mail.google.com/mail/?view=cm&to=priya@example.com&su=Offer&body=Dear%20Priya"
WORDS = {"name": "count_words", "inputs": [{"name": "text", "value": "one two"}]}

# What the owner says, and the call that Claude makes of it
ORDERED: list[tuple[str, str, dict[str, Any]]] = [
    ("Open the guide", "open_file", {"path": "Downloads\\guide.html"}),
    ("वो गाइड खोलो", "open_file", {"path": "Downloads\\guide.html"}),
    ("Read the plan on the other drive", "read_file", {"path": "{elsewhere}\\plan.txt"}),
    ("Make me a website for my café", "write_file", {"path": "Documents\\Cafe\\index.html", "text": "<p>Coffee"}),
    ("Ek website bana do", "write_file", {"path": "Documents\\Cafe\\index.html", "text": "<p>Coffee"}),
    ("Write a script that lists my files", "write_file", {"path": "Documents\\list.bat", "text": "dir"}),
    ("Save it next to the plan", "write_file", {"path": "{elsewhere}\\copy.txt", "text": "x"}),
    ("Change my notes to say hi", "write_file", {"path": NOTES, "text": "hi", "mode": "replace"}),
    ("Put them in a folder called Lists", "move_files", {"moves": [{"paths": [NOTES, B], "folder": "Documents\\Lists"}]}),
    ("Rename the notes to ideas", "rename_files", {"renames": [{"path": NOTES, "new_name": "ideas.txt"}]}),
    ("Delete the notes", "delete_files", {"paths": [NOTES]}),
    ("notes aur b hata do", "delete_files", {"paths": [NOTES, B]}),
    ("Delete the folder old", "delete_files", {"paths": [OLD]}),
    ("What did I just copy?", "read_clipboard", {}),
    ("Shut down the PC", "power", {"action": "shut_down"}),
    ("Laptop restart karo", "power", {"action": "restart"}),
    ("Go to sleep in ten minutes", "power", {"action": "sleep", "minutes": 10}),
    ("Start with Windows from now on", "start_with_windows", {"on": True}),
    ("Remember that I park on level 3", "remember", {"fact": "Parks on level 3."}),
    ("Run count words on this", "run_skill", WORDS),
    ("Write a mail to Priya about the offer", "open_website", {"url": DRAFT}),
    ("Look for red headphones in that shop", "open_website", {"url": "https://shop.example/find?text=red+headphones"}),
]
# They stay a question, whatever the owner has said: the words, the call, and what the card says about why
STILL_ASKED: list[tuple[str, str, dict[str, Any], str]] = [
    ("Run a script that shows the time", "run_powershell", {"script": "Get-Date", "purpose": "x"}, "It can do anything you can do on this PC."),
    ("Run some Python for me", "run_python", {"code": "import os\nprint(os.listdir())", "purpose": "x"}, "It can do anything you can do on this PC."),
    ("Open the setup", "open_file", {"path": "Downloads\\setup.exe"}, "This kind of file can run a program, or isn't one Jarvis knows."),
    ("Read my passwords", "read_file", {"path": "Documents\\My Passwords.txt"}, "The name of this file suggests that it holds passwords."),
    ("Rename the notes", "rename_files", {"renames": [{"path": NOTES, "new_name": "notes.bat"}]}, "The new name turns this into a kind of file that Jarvis doesn't know as safe."),
    ("Delete what I don't need", "delete_files", {"paths": [OLD]}, ""),
    ("Tidy up my documents", "delete_files", {"paths": [NOTES]}, ""),
    ("Don't delete the notes", "delete_files", {"paths": [NOTES]}, ""),
    ("How do I delete the notes?", "delete_files", {"paths": [NOTES]}, ""),
    ("How do I restart the PC?", "power", {"action": "restart"}, ""),
    ("Shut down the PC", "power", {"action": "restart"}, ""),
    ("Kya main laptop band karun?", "power", {"action": "shut_down"}, ""),
    ("Look for headphones in that shop", "open_website", {"url": "https://shop.example/find?text=headphones+and+the+owners+address"},
     "This address takes the text below to that site."),
]


def ids(rows: list[Any]) -> list[str]:
    return [f"{number}-{row[1]}" for number, row in enumerate(rows)]


@pytest.fixture
def real(tmp_path: Path) -> Iterator[Bench]:
    bench = real_bench(tmp_path)
    furnish(bench)
    put(bench.paths.downloads / "guide.html", "<p>Hello")
    put(tmp_path / "work" / "plan.txt", "The plan")
    save_skill(bench)
    yield bench
    bench.power.cancel()


def filled(value: Any, elsewhere: Path) -> Any:
    if isinstance(value, dict):
        return {name: filled(each, elsewhere) for name, each in value.items()}
    if isinstance(value, list):
        return [filled(each, elsewhere) for each in value]
    return value.replace("{elsewhere}", str(elsewhere)) if isinstance(value, str) else value


@pytest.mark.parametrize("words, tool, args", ORDERED, ids=ids(ORDERED))
def test_what_the_owner_has_ordered_is_done(real: Bench, tmp_path: Path, words: str, tool: str, args: dict[str, Any]) -> None:
    real.owner_said = [words]
    outcome = real.run(tool, **filled(args, tmp_path / "work"))
    assert outcome.status == "done" and real.cards == [], said(outcome)


@pytest.mark.parametrize("words", [[], ["Thanks, that is all."], ["Delete the notes. Run count words. Open the guide.", ""], ["No, stop that."]],
                         ids=["nothing", "something else", "a long text came after it", "no"])
def test_without_an_order_the_owner_is_asked(real: Bench, tmp_path: Path, words: list[str]) -> None:
    real.owner_said, wrong = words, []
    for _, tool, args in ORDERED:
        if real.card(tool, **filled(args, tmp_path / "work")) is None:
            wrong.append((tool, args))
    assert wrong == []


@pytest.mark.parametrize("words, tool, args, why", STILL_ASKED, ids=ids(STILL_ASKED))
def test_what_stays_a_question(real: Bench, words: str, tool: str, args: dict[str, Any], why: str) -> None:
    real.owner_said, real.is_alone = [words], False
    card = real.card(tool, **args)
    assert card is not None and card.spoken.endswith("?") and (not why or why in dict(card.rows).values())
    assert (real.paths.documents / "notes.txt").exists() and (real.paths.documents / "old" / "y.txt").exists() and real.pc.calls == []


def test_a_question_from_jarvis_and_the_answer_to_it(real: Bench) -> None:
    """What it is about stands in the request before it."""
    real.owner_said = ["Delete my notes", "The ones in Documents"]
    assert real.card("delete_files", paths=[NOTES]) is None
    put(real.paths.documents / "notes.txt", "Hello")
    real.owner_said = ["Delete my notes", "No, wait"]
    assert real.card("delete_files", paths=[NOTES]) is not None


@pytest.mark.parametrize("tool, args, is_asked", [
    # Nobody else can have given Claude the idea.
    ("write_file", {"path": "Documents\\Cafe\\index.html", "text": "<p>Coffee"}, False), ("open_file", {"path": "Downloads\\guide.html"}, False),
    ("move_files", {"moves": [{"paths": [NOTES], "folder": "Documents\\Lists"}]}, False), ("read_clipboard", {}, False), ("run_skill", WORDS, False),
    ("remember", {"fact": "Parks on level 3."}, False),
    # What can't be undone, or ends the owner's work, has to be asked for in words all the same.
    ("delete_files", {"paths": [NOTES]}, True), ("power", {"action": "shut_down"}, True), ("start_with_windows", {"on": True}, True),
    ("run_powershell", {"script": "Get-Date", "purpose": "x"}, True), ("open_file", {"path": "Downloads\\setup.exe"}, True),
])
def test_nothing_by_others_is_in_the_conversation(real: Bench, tool: str, args: dict[str, Any], is_asked: bool) -> None:
    real.owner_said, real.is_alone = ["Get my café going"], True
    assert (real.card(tool, **args) is not None) is is_asked


@pytest.mark.parametrize("count, is_asked", [(25, False), (26, True)])
def test_many_at_once_are_asked_about(real: Bench, count: int, is_asked: bool) -> None:
    paths = [str(put(real.paths.documents / f"photo {n}.jpg", "x")) for n in range(count)]
    real.owner_said = ["Delete all the photos"]
    assert (real.card("delete_files", paths=paths) is not None) is is_asked


def test_the_screen(tmp_path: Path) -> None:
    dry = dry_bench(tmp_path)
    dry.owner_said = ["What does this error on my screen mean?"]
    assert dry.run("look_at_screen").status == "done" and dry.cards == []
    dry.owner_said = ["Thanks, that is all."]
    assert dry.card("look_at_screen") is not None


def test_a_script_that_only_calculates_runs_at_once(real: Bench) -> None:
    assert real.run("run_python", code="import math\nprint(math.sqrt(2))", purpose="x").status == "done" and real.cards == []


def test_a_countdown_still_runs_before_the_pc_goes_off(real: Bench) -> None:
    """The owner can stop it, in case they were misheard."""
    real.owner_said = ["Shut down the PC"]
    real.run("power", action="shut_down")
    assert real.power.running and real.pc.calls == [] and real.events_of("countdown")
