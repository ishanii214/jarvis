"""The panel for Jarvis's voice, and the voices themselves (checks H17 to H20 and H22 to H24 of docs/FEATURE-1-ELEVENLABS.md). How it looks is in test_page.py."""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest

from fake_elevenlabs import DEFAULT_KEY, FakeElevenLabs
from helpers import hold, wait_until
from talking import CALL, IN_ENGLISH, LANGUAGES, VOICE, Talker

SAMPLE = "Hello, I'm Jarvis. What can I do for you?" if LANGUAGES == "en" else "Hello, I'm Jarvis. नमस्ते, बताइए, क्या मदद चाहिए?"
ONE, TWO, THREE = "The first one is short.", "Here comes the second one.", "The third follows that."
IN_2026 = date.today().year == 2026                     # some voices may end with that year, so they stand further down until then
SOON = ", may stop on 31 December" if IN_2026 else ""
VOICES = {"Arthur": (3, "male, en-british"), "Colin": (7, "male, British"), "Dev": (6, "male, american, calm"), "Edgar": (5, f"male, british, calm{SOON}"),
          "Frank": (4, f"male, american{SOON}"), "Grace": (2, "female, british, calm"), "Mum": (1, "")}
BEST = ["Arthur", "Colin", "Dev", "Edgar", "Frank", "Grace", "Mum"] if IN_2026 else ["Arthur", "Edgar", "Colin", "Dev", "Frank", "Grace", "Mum"]
ID = {name: f"voice{number:015}" for name, (number, _) in VOICES.items()}
ROWS = [(name, VOICES[name][1]) for name in BEST]
CHECKING, GETTING, MOMENT = "Checking the key...", "Getting your voices...", "One moment..."
SPEAKS = f"speaks with its built-in voice{IN_ENGLISH}"
NO_VOICE = f"Your ElevenLabs account has no voice that Jarvis can use, so Jarvis {SPEAKS}. Add one from the voice library, then open the voice panel."
SERVER = f"ElevenLabs has a problem on its side, so Jarvis {SPEAKS} for now. It tries again by itself."
NEW_KEY = "sk_" + "9" * 48


def message(j: Talker, do: Callable[[], Any], busy: str = "") -> tuple[str, str]:
    """Does something in the panel and waits for what it says in the end. In between it may only say that it is busy."""
    mark = len(j.events)
    do()
    at = j.events.wait(lambda: next((i for i, e in enumerate(j.events.all[mark:], mark) if e["type"] == "voice_panel" and e["message"] and e["kind"] != "busy"), None), 20,
                       "a message in the panel")
    said = [(e["kind"], e["message"]) for e in j.events.all[mark:at] if e["type"] == "voice_panel" and e["message"]]
    assert set(said) == ({("busy", busy)} if busy else set()), said
    return j.events.all[at]["kind"], j.events.all[at]["message"]


def say(j: Talker, text: str) -> list[str]:
    """What is heard of this reply."""
    before = len(j.output())
    mark = j.send(f"say {text}")
    j.events.until("state", mark, 30, state="speaking")
    j.wait_until_silent()
    return j.heard(before)


# ---------------------------------------------------------------------------------------------------------------------
# H18: a key in the panel
# ---------------------------------------------------------------------------------------------------------------------

KEPT = b"OTHER=1\r\n# mine\r\n"


def with_panel(talker: Callable[..., Talker], old: str) -> Talker:
    """Without a key, or with one and the voice Arthur."""
    j = talker(voice_key=DEFAULT_KEY if old else None, settings=None if old else {})
    j.events.until("mic", 0, 60, state="on")
    j.events.until("voice_used", 0, 60)
    env = j.paths.env_file
    env.write_bytes(KEPT + env.read_bytes())
    j.app.open_voice_panel()
    j.events.until("voice_panel", 0, 5, open=True)
    return j


@pytest.mark.parametrize("old", ["", "Arthur"])
@pytest.mark.parametrize("key, plays, expected", [
    ("sk-ant-test-" + "aB3_-" * 12, {}, "That's a Claude key. ElevenLabs has a key of its own. Copy it on the ElevenLabs key page and paste it here."),
    ("nothing", {}, ("That doesn't look like an ElevenLabs key. The key page shows a key only once, so if you can't see yours any more, create a new one there and paste "
                     "it here.")),
    (NEW_KEY, {"voices": ["bad_key"]}, "ElevenLabs didn't accept that key. Copy the whole key and try again, or create a new one."),
    (NEW_KEY, {"voices": ["no_permission"]}, "That key isn't allowed to read your voices. On the key page, allow text to speech, speech to text and reading voices, then paste the "
                                        "key here again."),
])
def test_h18_a_key_that_is_no_good(talker: Callable[..., Talker], eleven: FakeElevenLabs, old: str, key: str, plays: dict[str, list[str]], expected: str) -> None:
    j = with_panel(talker, old)
    if old:
        j.events.wait(lambda: j.panel["kind"] != "busy" and j.panel["voices"], 10, "the rows")
    before, asked = j.paths.env_file.read_bytes(), len(eleven.requests)
    eleven.key = NEW_KEY
    for use, names in plays.items():
        eleven.plan(use, *names)
    assert message(j, lambda: j.app.save_voice_key(key), CHECKING if plays else "") == ("error", expected)
    assert j.paths.env_file.read_bytes() == before and [r["use"] for r in eleven.requests[asked:]] == list(plays)
    assert j.notices == {} and j.name_shown == (f"Voice: {old}" if old else "Voice: built-in")
    eleven.key = DEFAULT_KEY
    j.app.close_voice_panel()
    assert say(j, ONE) == (["E0"] if old else [f"P {ONE}"]), "the key before isn't used any more"


def test_h18_a_file_that_is_in_use(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = with_panel(talker, "")
    before, let_go = j.paths.env_file.read_bytes(), hold(j.paths.env_file, readable=True)
    try:
        j.app.save_voice_key(NEW_KEY)
        j.events.until("voice_panel", 0, 15, kind="error")
    finally:
        let_go()
    assert j.panel["message"].startswith("The key couldn't be saved: ") and eleven.requests == [] and j.paths.env_file.read_bytes() == before


def test_h18_a_new_key_keeps_the_voice_in_use(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """As long as the account has it, and although another one would come first."""
    j = with_panel(talker, "Arthur")
    j.events.wait(lambda: j.panel["kind"] != "busy" and j.panel["voices"], 10, "the rows")
    assert message(j, lambda: j.app.choose_voice(ID["Grace"])) == ("ok", "Jarvis now speaks as Grace.")
    eleven.key = NEW_KEY
    assert message(j, lambda: j.app.save_voice_key(NEW_KEY), CHECKING) == ("ok", "The key works. Jarvis now speaks as Grace.")
    assert j.name_shown == "Voice: Grace" and j.saved(voice_id=ID["Grace"])


@pytest.mark.parametrize("old", ["", "Arthur"])
@pytest.mark.parametrize("plays, kind, expected", [
    ({"voices": ["broken"] * 2}, "error", f"The key is saved, but Jarvis couldn't check it. {SERVER}"),
    ({"voices": ["none"]}, "error", "The key works, but your account has no voice that Jarvis can use. Add one from the voice library, then open this panel again."),
    ({"speak": ["voice_gone"] * 3}, "error", f"The key works, but Jarvis can't speak with it. {NO_VOICE}"),
    ({"speak": ["no_credit"]}, "error", "The key works, but Jarvis can't speak with it. Your ElevenLabs account has no credit left, or its plan doesn't include this, so Jarvis "
                                        f"speaks and listens without it{IN_ENGLISH}. Check your plan on the ElevenLabs site. Jarvis tries again every hour."),
    ({}, "ok", "The key works. Jarvis now speaks as Arthur."),
    ({"speak": ["voice_gone", "voice_gone"]}, "ok", f"The key works. Jarvis now speaks as {BEST[2]}."),
    ({"hear": ["no_permission"]}, "ok", "The key works. Jarvis now speaks as Arthur. Listening stays on this PC, because ElevenLabs doesn't allow it with this key."),
    ({"hear": ["broken"] * 2}, "ok", "The key works. Jarvis now speaks as Arthur."),
])
def test_h18_a_key_that_is_saved(talker: Callable[..., Talker], eleven: FakeElevenLabs, old: str, plays: dict[str, list[str]], kind: str, expected: str) -> None:
    j = with_panel(talker, old)
    if old:
        j.events.wait(lambda: j.panel["kind"] != "busy" and j.panel["voices"], 10, "the rows")
    before = j.paths.env_file.read_bytes()
    eleven.key = NEW_KEY
    for use, names in plays.items():
        eleven.plan(use, *names)
    assert message(j, lambda: j.app.save_voice_key(f"  {NEW_KEY}\r\n"), CHECKING) == (kind, expected)
    after, line = j.paths.env_file.read_bytes(), f"ELEVENLABS_API_KEY={NEW_KEY}".encode()
    if old:
        plain = lambda data: data.replace(b"\r\n", b"\n")                 # the end of its own line doesn't matter
        assert plain(after) == plain(before.replace(DEFAULT_KEY.encode(), NEW_KEY.encode())) and after.startswith(KEPT)
    else:
        assert after.startswith(before) and after[len(before):].strip() == line
    assert j.notices == {} and j.saved().get("voice_service", "auto") == "auto" and j.panel["has_key"] is True
    if kind == "ok":
        name = expected.split(" speaks as ")[1].split(".")[0]
        number = BEST.index(name)
        assert [r["body"]["text"] for r in eleven.of("speak")] == [SAMPLE] * (number + 1)
        wait_until(lambda: j.heard() == [f"E{number}"], 10, "the sample")
        assert (j.saved(voice_id=ID[name])["voice_name"], j.name_shown) == (name, f"Voice: {name}")
        assert j.panel["chosen"] == j.saved()["voice_id"] and [(row["name"], row["about"]) for row in j.panel["voices"]] == ROWS
        # Half a second of silence, as 16-bit samples
        assert eleven.of("hear")[0]["file"] == bytes(16_000)
    j.app.close_voice_panel()
    words = say(j, ONE)
    speaks = kind == "ok" or bool(old) and "speak" not in plays             # nothing speaks against the voice from before, so it goes on with the new key
    assert words == ([f"E{len(eleven.of('speak')) - 1}"] if speaks else [f"P {ONE}"])


# ---------------------------------------------------------------------------------------------------------------------
# H18: the rest of the panel
# ---------------------------------------------------------------------------------------------------------------------

def opened(talker: Callable[..., Talker], **options: Any) -> Talker:
    j = talker(**options).ready()
    open_panel(j)
    return j


def open_panel(j: Talker) -> None:
    mark = len(j.events)
    j.app.open_voice_panel()
    j.events.wait(lambda: any(e["type"] == "voice_panel" and e["open"] and e["voices"] and e["kind"] != "busy" for e in j.events.all[mark:]), 10, "the rows")


def test_h18_open_with_a_key(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = opened(talker)
    shown = [e for e in j.events.all if e["type"] == "voice_panel" and e["open"]]
    assert (shown[0]["kind"], shown[0]["message"], shown[0]["has_key"], shown[0]["voices"]) == ("busy", GETTING, True, [])
    assert [(row["name"], row["about"]) for row in j.panel["voices"]] == ROWS and j.panel["chosen"] == VOICE and j.panel["message"] == ""
    assert [r["use"] for r in eleven.requests] == ["voices"]
    assert set(j.panel) == {"type", "open", "has_key", "message", "kind", "voices", "chosen", "hindi", "language", "languages"} and set(j.panel["voices"][0]) == {"id", "name", "about"}


def test_h18_the_list_cannot_be_had(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    eleven.plan("voices", "broken", "broken")
    assert message(j, j.app.open_voice_panel, GETTING) == ("error", SERVER)
    assert j.panel["voices"] == [] and j.panel["open"] is True


def test_h18_more_than_eight(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """The voice in use has the last place if it isn't among the best."""
    better = [{"voice_id": f"best{n}", "name": f"Best {n}", "category": "professional", "labels": {"gender": "male", "accent": "british", "description": "calm", "use_case":
                                                                                                   "conversational"}} for n in range(9)]
    eleven.voices = [*better, *eleven.voices]
    j = opened(talker)
    assert [row["name"] for row in j.panel["voices"]] == [f"Best {n}" for n in range(7)] + ["Arthur"] and j.panel["chosen"] == VOICE


def test_h18_listen(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = opened(talker)
    mark = len(j.events)
    j.app.hear_voice(ID["Edgar"])
    j.events.until("voice_panel", mark, 5, kind="busy", message=MOMENT)
    wait_until(lambda: j.heard() == ["E0"], 10, "the sample")
    [asked] = eleven.of("speak")
    assert asked["path"].startswith(f"/v1/text-to-speech/{ID['Edgar']}") and asked["body"]["text"] == SAMPLE and "previous_text" not in asked["body"]
    assert j.panel["kind"] != "busy" and j.panel["chosen"] == VOICE and j.name_shown == "Voice: Arthur"
    wait_until(lambda: j.state == "idle", 10, "silence")
    j.app.hear_voice(ID["Edgar"])
    wait_until(lambda: j.heard() == ["E0", "E0"], 10, "the sample once more")
    assert len(eleven.of("speak")) == 1, "it was paid for twice"
    # Once the panel has been closed, it is forgotten.
    j.app.close_voice_panel()
    open_panel(j)
    j.app.hear_voice(ID["Edgar"])
    wait_until(lambda: len(eleven.of("speak")) == 2, 10, "a new request")


def test_h18_listen_to_a_voice_that_is_gone(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = opened(talker)
    eleven.plan("speak", "voice_gone")
    expected = "ElevenLabs doesn't let Jarvis use this voice. Choose another one. ElevenLabs says: A voice with that ID wasn't found."
    assert message(j, lambda: j.app.hear_voice(ID["Frank"]), MOMENT) == ("error", expected)
    eleven.plan("speak", "unknown", "unknown")
    expected = "ElevenLabs doesn't let Jarvis use this voice. Choose another one. ElevenLabs says: Please contact us."
    assert message(j, lambda: j.app.hear_voice(ID["Grace"]), MOMENT) == ("error", expected)
    assert j.notices == {} and j.name_shown == "Voice: Arthur" and j.saved()["voice_id"] == VOICE and j.heard() == []


def test_h18_with_the_voice_switched_off(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = opened(talker)
    j.app.set_voice(False)
    assert message(j, lambda: j.app.hear_voice(ID["Edgar"])) == ("info", "The voice is switched off. Close this panel and press the Voice button first.")
    assert eleven.of("speak") == []


def test_h18_choose(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = opened(talker)
    assert message(j, lambda: j.app.choose_voice(ID["Grace"])) == ("ok", "Jarvis now speaks as Grace.")
    assert j.panel["chosen"] == ID["Grace"] and j.name_shown == "Voice: Grace"
    assert j.saved(voice_id=ID["Grace"], voice_name="Grace", voice_service="auto")
    assert message(j, j.app.use_built_in_voice) == ("info", "Jarvis now speaks with its built-in voice and listens on this PC. Nothing goes to ElevenLabs."
                                                       + ("" if LANGUAGES == "en" else " Both work in English only."))
    assert j.panel["chosen"] == "" and j.name_shown == "Voice: built-in" and j.saved(voice_service="built-in")
    assert eleven.key.encode() in j.paths.env_file.read_bytes(), "the key stays"
    assert message(j, lambda: j.app.choose_voice(ID["Dev"])) == ("ok", "Jarvis now speaks as Dev.") and j.saved(voice_service="auto")
    assert eleven.of("speak") == []


def test_h18_done_ends_the_sample(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = opened(talker)
    j.app.hear_voice(ID["Edgar"])
    wait_until(lambda: len(j.output()) > 5000, 10, "the sample begins")
    j.app.close_voice_panel()
    wait_until(lambda: j.state == "idle", 1, "silence")
    assert j.heard() == ["E0..."] and j.panel["open"] is False
    eleven.plan("speak", "late")
    open_panel(j)
    j.app.hear_voice(ID["Grace"])
    wait_until(lambda: len(eleven.of("speak")) == 2, 5)
    j.app.close_voice_panel()
    eleven.wait(lambda: eleven.hung_up == 1, 2)


# ---------------------------------------------------------------------------------------------------------------------
# H19: when it opens and closes
# ---------------------------------------------------------------------------------------------------------------------

def first_run(talker: Callable[..., Talker], voice_key: str | None) -> Talker:
    j = talker(key=None, voice_key=voice_key, settings={})
    j.events.until("key_panel", 0, 30, open=True)
    j.app.save_key(j.fake.key)
    j.events.until("key_panel", 0, 30, open=False)
    return j


def test_h19_the_first_run(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = first_run(talker, None)
    j.events.until("voice_panel", 0, 5, open=True)
    assert (j.panel["has_key"], j.panel["message"], j.panel["voices"], j.panel["chosen"]) == (False, "", [], "") and eleven.requests == []
    j.app.close_voice_panel()
    j.events.wait(lambda: not j.panel["open"], 5)
    assert say(j, ONE) == [f"P {ONE}"] and eleven.requests == []
    # A card can be answered although the panel was open when it came.
    j.app.open_voice_panel()
    j.events.wait(lambda: j.panel["open"], 5)
    mark = j.send("call read_clipboard {}")
    card = j.events.all[j.events.until("card", mark, 10)]
    j.events.wait(lambda: not j.panel["open"], 2, "the panel closes for the card")
    wait_until(lambda: j.app.answer_card(card["id"], "yes", "click"), 5, "a yes counts, which it does after 0.7 s")
    j.events.until("card_close", mark, 5, id=card["id"])
    j.events.wait(lambda: "dry run clipboard" in "".join(event["text"] for event in j.events.all[mark:] if event["type"] == "reply_text"), 10, "what stands there")


def test_h19_with_a_key_there(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = first_run(talker, "")
    j.events.until("voice_used", 0, 60, text="Voice: Arthur")               # it picks one by itself
    assert not j.panel["open"] and j.saved(voice_id=ID["Arthur"]) and j.notices == {}
    assert [r["use"] for r in eleven.requests] == ["voices", "speak"] and j.output().size == 0


def test_h19_after_skipping_it_stays_away(talker: Callable[..., Talker]) -> None:
    """It only opens by itself when the Claude key has just been saved."""
    j = talker(voice_key=None, settings={})
    j.events.until("mic", 0, 60, state="on")
    j.events.quiet(0.5)
    assert j.events.find("voice_panel", open=True) is None


# ---------------------------------------------------------------------------------------------------------------------
# H17: the voice is gone
# ---------------------------------------------------------------------------------------------------------------------

def news(new: str) -> dict[str, str]:
    return {"elevenlabs-news": f"ElevenLabs no longer lets Jarvis use the voice Arthur, so Jarvis has picked {new}."}


def texts(j: Talker) -> dict[str, str]:
    return {number: notice["text"] for number, notice in j.notices.items()}


@pytest.mark.parametrize("plays, place", [
    (["voice_gone"], 1), (["unknown", "unknown"], 1), (["voice_gone", "voice_gone"], 2), (["voice_gone", "unknown", "voice_gone"], 2), (["voice_gone"] * 3, 3),
])
def test_h17_another_voice(talker: Callable[..., Talker], eleven: FakeElevenLabs, plays: list[str], place: int) -> None:
    """The first plays are for the second sentence of a reply, the others for the samples of the next voices."""
    j = talker().ready()
    eleven.plan("speak", "fine", *plays)
    assert say(j, f"{ONE} {TWO} {THREE}") == ["E0", f"P {TWO}", f"P {THREE}"]
    name = BEST[place]
    j.events.until("voice_used", 0, 15, text=f"Voice: {name}")
    assert j.saved(voice_id=ID[name])["voice_name"] == name
    j.events.until("notice", 0, 5, id="elevenlabs-news")
    assert texts(j) == news(name) and j.notices["elevenlabs-news"]["action"] == "voice_panel"
    shown = [e["text"] for e in j.events.all if e["type"] == "notice"]
    assert not any(other in text for text in shown for other in BEST[1:4] if other != name)
    asked = len(eleven.of("speak"))
    assert say(j, ONE) == [f"E{asked}"] and eleven.of("speak")[-1]["path"].startswith(f"/v1/text-to-speech/{ID[name]}")


@pytest.mark.parametrize("plays, expected", [
    (["voice_gone"] * 4, NO_VOICE),
    (["voice_gone"] * 3 + ["unknown"] * 2, f"ElevenLabs turned Jarvis's request down, so Jarvis {SPEAKS} until the next start. ElevenLabs says: Please contact us."),
])
def test_h17_none_is_left(talker: Callable[..., Talker], eleven: FakeElevenLabs, plays: list[str], expected: str) -> None:
    j = talker().ready()
    eleven.plan("speak", *plays)
    assert say(j, f"{ONE} {TWO}") == [f"P {ONE}", f"P {TWO}"]
    j.events.until("notice", 0, 15, id="elevenlabs-speak")
    assert texts(j) == {"elevenlabs-speak": expected} and j.name_shown == "Voice: built-in"
    asked = len(eleven.requests)
    assert say(j, THREE) == [f"P {THREE}"] and len(eleven.requests) == asked, "it rests until the next start"


def test_h17_the_list_cannot_be_had(talker: Callable[..., Talker], eleven: FakeElevenLabs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("jarvis.voice.outage.FIRST_REST", 15.0)
    j = talker().ready()
    eleven.plan("speak", "voice_gone")
    eleven.plan("voices", "broken", "broken")
    assert say(j, f"{ONE} {TWO}") == [f"P {ONE}", f"P {TWO}"]
    began = j.events.times[j.events.until("notice", 0, 15, id="elevenlabs-speak")]
    assert texts(j) == {"elevenlabs-speak": SERVER}
    eleven.plan("voices")                       # from now on the list comes again, whether Jarvis has asked for it once or twice
    asked = len(eleven.requests)
    say(j, ONE)
    assert len(eleven.requests) == asked and time.monotonic() < began + 14
    time.sleep(began + 15.5 - time.monotonic())
    assert say(j, TWO) == [f"P {TWO}"]          # the first sentence after the rest starts the search again
    j.events.until("voice_used", 0, 15, text=f"Voice: {BEST[1]}")
    assert texts(j) == news(BEST[1])
    assert say(j, ONE)[0].startswith("E")


def test_h17_no_voice_yet(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    """With a key and without a voice, it picks one at the start, without a word."""
    j = talker(settings={}).ready()
    assert [r["use"] for r in eleven.requests] == ["voices", "speak"] and eleven.of("speak")[0]["body"]["text"] == SAMPLE
    assert j.saved(voice_id=ID["Arthur"])["voice_name"] == "Arthur" and j.notices == {} and j.output().size == 0


# ---------------------------------------------------------------------------------------------------------------------
# H22: what doesn't fit is ignored
# ---------------------------------------------------------------------------------------------------------------------

def test_h22_an_id_that_isnt_there(talker: Callable[..., Talker], eleven: FakeElevenLabs) -> None:
    j = talker().ready()
    j.app.choose_voice(ID["Dev"])           # no rows are shown
    j.app.hear_voice(ID["Dev"])
    open_panel(j)
    mark = len(j.events)
    for wrong in ("voice000000000000008", "", "../voice", "x" * 64):
        j.app.choose_voice(wrong)
        j.app.hear_voice(wrong)
    time.sleep(1)
    # What the desk shows of the PC goes on meanwhile.
    assert {e["type"] for e in j.events.all[mark:]} <= {"gauges", "reminders", "usb", "bin", "disks", "playing"} and j.saved()["voice_id"] == VOICE and eleven.of("speak") == [] and len(eleven.requests) == 1


def test_h22_the_file_is_edited_meanwhile(talker: Callable[..., Talker]) -> None:
    j = opened(talker)
    mine = {**j.saved(), "effort": "high", "my_note": "keep this"}
    j.paths.settings_file.write_text(json.dumps(mine), encoding="utf-8")
    j.app.choose_voice(ID["Edgar"])
    wait_until(lambda: j.saved()["voice_id"] == ID["Edgar"], 5)
    assert j.saved() == {**mine, "voice_id": ID["Edgar"], "voice_name": "Edgar", "voice_service": "auto"}


# ---------------------------------------------------------------------------------------------------------------------
# H23 and H24: the end of Jarvis, and missing models
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("use", ["speak", "hear"])
def test_h23_the_end_during_a_request(talker: Callable[..., Talker], eleven: FakeElevenLabs, use: str) -> None:
    j = talker().ready()
    eleven.plan(use, "late")
    if use == "speak":
        j.send(f"say {ONE}")
    else:
        j.hear(20, CALL, j.speech(12), 20)
    eleven.wait(lambda: len(eleven.of(use)) == 1, 20)
    time.sleep(0.3)
    began = time.monotonic()
    j.close()
    assert time.monotonic() - began < 5 and "stop" in j.log


@pytest.mark.parametrize("missing", ["voice", "whisper"])
def test_h24_without_a_model(talker: Callable[..., Talker], eleven: FakeElevenLabs, monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    j = talker(start=False)
    monkeypatch.setattr(f"jarvis.voice.models.load_{missing}", lambda *_: 1 / 0)
    j.may_fail |= {f"load-{missing}"}
    j.begin()
    j.ready()
    j.hear(20, CALL, j.speech(12), 20)
    assert j.events.all[j.events.until("user", 0, 20, spoken=True)]["text"] == "What time is it?"
    j.events.until("state", 0, 20, state="speaking")
    j.wait_until_silent()
    assert j.heard()[0] == "E0" and j.notices == {}
    j.app.stop_everything()
    # Now ElevenLabs fails, and nobody is there to take over.
    use = "speak" if missing == "voice" else "hear"
    eleven.plan(use, "bad_key")
    if use == "speak":
        j.send(f"say {ONE}")
    else:
        j.events.wait(lambda: j.state == "idle", 10)
        j.hear(20, CALL, j.speech(12), 20)
    j.events.wait(lambda: len(j.notices) == 2, 20, "both notices")
    assert set(j.notices) == {"elevenlabs", "voice" if missing == "voice" else "listen"}
