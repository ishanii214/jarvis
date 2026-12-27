"""Whether "send it back to her" is an order for a file that was fetched from WhatsApp. Quick, without a page."""
from __future__ import annotations

from pathlib import Path

import pytest

from jarvis.safety.orders import is_handed_on
from jarvis.whatsapp.fetched import Fetched, File


@pytest.mark.parametrize(("said", "names", "is_sender", "goes"), [
    ("Download the video Priya sent on WhatsApp, cut the first ten seconds and send it back to Priya", ["Priya"], True, True),
    ("Download the video Priya sent on WhatsApp, cut the first ten seconds and send it back to her", ["Priya"], True, True),
    ("Download the video Priya sent, cut the first ten seconds and send it to Rahul", ["Rahul"], False, True),
    ("Send Rahul the edited video", ["Rahul"], False, True), ("send it back", [], True, True), ("forward it to Rahul please", ["Rahul"], False, True),
    ("Priya ne jo video bheja hai use download karke edit karo aur Rahul ko bhej do", ["Rahul"], False, True),
    ("Priya ne jo video bheja use 10 second kaat ke wapas bhej do", ["Priya"], True, True),
    ("Priya ne jo video bheja use kaat ke Rahul ko bhej do", ["Rahul"], False, True),
    ("प्रिया का वीडियो काटो और राहुल को भेज दो", ["राहुल"], False, True),
    # To somebody else than the owner said
    ("Download the video Priya sent and send it to Rahul", ["Priya"], True, False), ("send it back to Rahul", ["Priya"], True, False),
    ("Priya ne jo video bheja use kaat ke Rahul ko bhej do", ["Priya"], True, False), ("send it to her", [], False, False),
    # Something else is to be sent, or nothing
    ("Download the video Priya sent and tell Rahul I'm late", ["Rahul"], False, False), ("Download Priya's video and send a message to Rahul", ["Rahul"], False, False),
    ("send hello to Priya", ["Priya"], True, False), ("send the photo to Rahul", ["Rahul"], False, False), ("edit the video Priya sent", ["Priya"], True, False),
    ("Download the video but don't send it to Rahul", ["Rahul"], False, False), ("did you send it to Rahul?", ["Rahul"], False, False),
    ("Priya ne video bhej diya hai", ["Priya"], True, False), ("download the video I asked Priya to send", ["Priya"], True, False),
])  # fmt: skip
def test_whether_the_owner_has_ordered_it(said: str, names: list[str], is_sender: bool, goes: bool) -> None:
    assert is_handed_on("video", [], names, is_sender, [said]) is goes


def test_what_stands_under_it_has_to_be_theirs() -> None:
    said = ["send it back to Priya and write so funny"]
    assert is_handed_on("video", ["so funny"], ["Priya"], True, said)
    assert not is_handed_on("video", ["I love you"], ["Priya"], True, said)


def test_only_what_was_fetched_last_and_at_the_owners_wish(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fetched, one = Fetched(), File(tmp_path / "Priya 2026-12-27 10.32.mp4", "video", "Priya")
    assert fetched.origin(one.path) is None
    fetched.note([one], is_ordered=True)
    assert fetched.origin(one.path) == fetched.origin(tmp_path / "Priya 2026-12-27 10.32 (edited 2).mp4") == one
    assert fetched.origin(tmp_path / "taxes.pdf") is None and fetched.origin(tmp_path / "x" / one.path.name) is None
    monkeypatch.setattr("jarvis.whatsapp.fetched.REMEMBERED_SECONDS", -1.0)
    assert fetched.origin(one.path) is None
    monkeypatch.undo()
    fetched.note([one], is_ordered=False)
    assert fetched.origin(one.path) is None
