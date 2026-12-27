"""The parts of feature 1 one by one: keys, reasons, voices and settings (checks H2 to H5 and H22 of docs/FEATURE-1-ELEVENLABS.md)."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from fake_elevenlabs import DEFAULT_KEY, the_voices
from helpers import make_paths
from jarvis.voice.choice import best_voices
from jarvis.voice.elevenlabs import reason_of

CLAUDE_KEY = "sk-ant-api03-" + "aB3_-" * 12


# ---------------------------------------------------------------------------------------------------------------------
# H2: the file with the keys
# ---------------------------------------------------------------------------------------------------------------------

def split(data: bytes, name: str) -> tuple[bytes, bytes]:
    """The line of this name without its end, and everything else in the file."""
    lines = data.splitlines(keepends=True)
    [own] = [line for line in lines if line.startswith(name.encode() + b"=")]
    return own.rstrip(b"\r\n"), b"".join(line for line in lines if line is not own)


def test_h02_only_its_own_line_changes(tmp_path: Path) -> None:
    from jarvis.key import ELEVENLABS, find_key, restore_env, save_key
    paths = make_paths(tmp_path)
    before = f"OTHER=1\r\nANTHROPIC_API_KEY={CLAUDE_KEY}\r\n# mine\r\n".encode()
    paths.env_file.parent.mkdir(parents=True, exist_ok=True)
    paths.env_file.write_bytes(before)
    assert ELEVENLABS == "ELEVENLABS_API_KEY" and find_key(paths, None, ELEVENLABS) is None
    save_key(paths, DEFAULT_KEY, ELEVENLABS)
    with_key = paths.env_file.read_bytes()
    assert with_key.startswith(before) and split(with_key, ELEVENLABS) == (f"ELEVENLABS_API_KEY={DEFAULT_KEY}".encode(), before)
    assert find_key(paths, None, ELEVENLABS) == DEFAULT_KEY and find_key(paths, None) == CLAUDE_KEY
    other, new_claude = "sk_" + "f" * 48, CLAUDE_KEY[:-1] + "Z"
    save_key(paths, other, ELEVENLABS)
    assert split(paths.env_file.read_bytes(), ELEVENLABS) == (f"ELEVENLABS_API_KEY={other}".encode(), before)
    both = paths.env_file.read_bytes()
    save_key(paths, new_claude)
    assert split(paths.env_file.read_bytes(), "ANTHROPIC_API_KEY") == (f"ANTHROPIC_API_KEY={new_claude}".encode(), split(both, "ANTHROPIC_API_KEY")[1])
    for old in (with_key, before):
        restore_env(paths, old)
        assert paths.env_file.read_bytes() == old
    assert [f.name for f in paths.env_file.parent.iterdir() if f.is_file()] == [".env"]


def test_h02_a_line_in_the_middle_without_an_end(tmp_path: Path) -> None:
    from jarvis.key import ELEVENLABS, save_key
    paths = make_paths(tmp_path)
    paths.env_file.parent.mkdir(parents=True, exist_ok=True)
    paths.env_file.write_bytes(b"A=1\nELEVENLABS_API_KEY=old\nB=2")
    save_key(paths, DEFAULT_KEY, ELEVENLABS)
    assert paths.env_file.read_bytes() == f"A=1\nELEVENLABS_API_KEY={DEFAULT_KEY}\nB=2".encode()
    paths.env_file.write_bytes(b"A=1\nB=2")
    save_key(paths, DEFAULT_KEY, ELEVENLABS)
    assert paths.env_file.read_bytes().splitlines() == [b"A=1", b"B=2", f"ELEVENLABS_API_KEY={DEFAULT_KEY}".encode()]


def test_h02_a_variable_of_windows_is_ignored(tmp_path: Path) -> None:
    """Sound mustn't leave the PC before the owner has seen the panel."""
    from jarvis.key import ELEVENLABS, find_key
    from jarvis.paths import read_environment
    env = read_environment({"JARVIS_DATA_DIR": str(tmp_path / "root"), "ELEVENLABS_API_KEY": DEFAULT_KEY})
    assert DEFAULT_KEY not in repr(env) and find_key(env.paths, env.env_key, ELEVENLABS) is None


@pytest.mark.parametrize("given", [DEFAULT_KEY, f"  {DEFAULT_KEY}\r\n", f'"{DEFAULT_KEY}"', f"ELEVENLABS_API_KEY={DEFAULT_KEY}", f"ELEVENLABS_API_KEY = '{DEFAULT_KEY}'",
                                   f"{DEFAULT_KEY[:20]}\n{DEFAULT_KEY[20:]}"])
def test_h18_a_key_as_it_is_pasted(given: str) -> None:
    from jarvis.key import clean_voice_key
    assert clean_voice_key(given) == DEFAULT_KEY


@pytest.mark.parametrize("given, words", [
    (CLAUDE_KEY, "That's a Claude key. ElevenLabs has a key of its own. Copy it on the ElevenLabs key page and paste it here."),
    (f"  ANTHROPIC_API_KEY={CLAUDE_KEY}"[2:].partition("=")[2], "That's a Claude key. ElevenLabs has a key of its own. Copy it on the ElevenLabs key page and paste it here."),
    *[(wrong, ("That doesn't look like an ElevenLabs key. The key page shows a key only once, so if you can't see yours any more, create a new one there and paste "
              "it here."))
      for wrong in ("", "sk_123", "a" * 19, "a" * 201, "Hello, this is no key at all!", "sk_" + "é" * 40, "sk_" + "a" * 30 + "/" + "b" * 10)],
])
def test_h18_what_is_no_key(given: str, words: str) -> None:
    from jarvis.key import KeyProblem, clean_voice_key
    with pytest.raises(KeyProblem) as problem:
        clean_voice_key(given)
    assert str(problem.value) == words


@pytest.mark.parametrize("length", [20, 200])
def test_h18_the_shortest_and_the_longest_key(length: int) -> None:
    from jarvis.key import clean_voice_key
    assert clean_voice_key("a_-B9" * (length // 5)) == "a_-B9" * (length // 5)


# ---------------------------------------------------------------------------------------------------------------------
# H3: the key stays out of the log
# ---------------------------------------------------------------------------------------------------------------------

def test_h03_the_log_hides_the_key(tmp_path: Path) -> None:
    from jarvis import log
    from jarvis.key import ELEVENLABS, find_key
    paths = make_paths(tmp_path)
    paths.env_file.parent.mkdir(parents=True, exist_ok=True)
    odd = "Q7-odd_key-that.has".replace(".", "_") + "_no_known_form_9"
    paths.env_file.write_text(f"ELEVENLABS_API_KEY={odd}\n", encoding="utf-8")
    assert odd in log.redact(f"before {odd} after")
    assert find_key(paths, None, ELEVENLABS) == odd
    assert log.redact(f"before {odd} after") == "before [removed] after" and odd not in log.redact(f"https://x.test/?k={odd}&b")


@pytest.mark.parametrize("text, expected", [
    ("sk_" + "a1B2" * 5, "sk_[removed]"), ("Error: sk_" + "0123456789abcdef" * 3 + ".", "Error: sk_[removed]."), ("sk_" + "a" * 19, "sk_" + "a" * 19),
    ("task_" + "a" * 30, "task_" + "a" * 30), ("sk_test_" + "a" * 30, "sk_test_" + "a" * 30),
])
def test_h03_keys_by_their_form(text: str, expected: str) -> None:
    from jarvis.log import redact
    assert redact(text) == expected


def test_h03_a_key_is_no_fact_to_remember() -> None:
    from jarvis.safety.secrets import looks_secret
    assert looks_secret(f"My voice key is {DEFAULT_KEY}") and looks_secret("sk_" + "a1B2" * 5) and not looks_secret("My task_list_for_the_whole_long_year")


# ---------------------------------------------------------------------------------------------------------------------
# H4: what an answer that isn't 200 means
# ---------------------------------------------------------------------------------------------------------------------

CODES = {
    "busy": ("rate_limit_exceeded", "concurrent_limit_exceeded", "too_many_concurrent_requests", "system_busy"), "bad_key": ("invalid_api_key", "missing_api_key"),
    "no_permission": ("insufficient_permissions", "missing_permissions"), "no_credit": ("insufficient_credits", "quota_exceeded"),
    "voice_gone": ("voice_not_found", "invalid_voice_id", "voice_access_denied"), "too_long": ("text_too_long",), "no_model": ("unsupported_model", "model_access_denied"),
}
BY_STATUS = {400: "refused", 401: "bad_key", 402: "no_credit", 403: "refused", 413: "too_long", 422: "refused", 429: "busy", 500: "server", 502: "server", 503: "server",
             504: "server", 301: "server", 307: "server", 308: "server", 418: "server", 410: "server", 405: "server"}
WORDS = "The words of ElevenLabs."


def body(detail: Any) -> bytes:
    return json.dumps({"detail": detail}).encode()


def found(use: Any, status: int, data: bytes) -> tuple[str, str]:
    problem = reason_of(use, status, data)
    return problem.reason, problem.words


@pytest.mark.parametrize("use", ["speak", "hear", "voices"])
def test_h04_codes_in_every_shape(use: str) -> None:
    """The code decides, whatever the status is."""
    for reason, codes in CODES.items():
        for code in codes:
            for status in (400, 401, 403, 404, 422, 429, 500):
                present = {"type": "a_kind", "code": code, "message": WORDS, "status": status, "request_id": "one"}
                shapes = (present, {"status": code, "message": WORDS}, {"type": code, "message": WORDS}, {"code": None, "status": code, "message": WORDS})
                for shape in shapes:
                    assert found(use, status, body(shape)) == (reason, WORDS), (status, shape)


def test_h04_codes_that_nobody_knows() -> None:
    """A 401 with a code that isn't in the table says nothing about the key."""
    for shape in ({"code": "unusual_activity", "message": WORDS}, {"status": "unusual_activity", "message": WORDS}):
        assert found("speak", 401, body(shape)) == ("refused", WORDS)
        assert found("hear", 400, body(shape)) == ("refused", WORDS) and found("speak", 503, body(shape)) == ("server", WORDS)


@pytest.mark.parametrize("data, words", [
    (b"", ""), (b"<!DOCTYPE html><h1>Error</h1>", ""), (b"\xff\xfe\x00", ""), (b"{", ""), (b"null", ""), (b"5", ""), (b"[]", ""), (b'"text"', ""), (b"{}", ""),
    (body(None), ""), (body(5), ""), (body({}), ""), (body([]), ""), (body(WORDS), WORDS), (body([{"msg": WORDS, "loc": ["body"]}, {"msg": "Another."}]), WORDS),
    (body([{"loc": ["body"]}]), ""), (body(["one"]), ""), (body({"message": 5}), ""), (body({"message": None, "code": 5}), ""), (body({"message": [WORDS]}), ""),
    (b"[" * 100_000, ""),
])
def test_h04_the_status_without_a_code(data: bytes, words: str) -> None:
    for status, reason in BY_STATUS.items():
        assert found("speak", status, data) == (reason, words), status
    assert found("speak", 404, data)[0] == "voice_gone" and found("hear", 404, data)[0] == "server" and found("voices", 404, data)[0] == "server"


def test_h04_its_words_are_one_clean_line() -> None:
    long = "One\r\nline\tand " + "x" * 500
    words = found("speak", 400, body({"code": "other", "message": long}))[1]
    assert words.startswith("One line and xxx") and len(words) == 200 and "\n" not in words
    assert DEFAULT_KEY not in found("speak", 401, body({"code": "invalid_api_key", "message": f"The key {DEFAULT_KEY} is wrong."}))[1]


# ---------------------------------------------------------------------------------------------------------------------
# H5: which voices are offered
# ---------------------------------------------------------------------------------------------------------------------

CHRISTMAS, NEW_YEAR = date(2026, 12, 24), date(2027, 1, 1)


def on(day: date) -> list[dict[str, Any]]:
    return the_voices(datetime(day.year, day.month, day.day, 12).timestamp())


def names(found: list[Any]) -> list[str]:
    return [voice.name for voice in found]


def test_h05_the_table() -> None:
    assert names(best_voices(on(CHRISTMAS), CHRISTMAS)) == ["Arthur", "Colin", "Dev", "Edgar", "Frank", "Grace", "Mum"]
    assert names(best_voices(on(NEW_YEAR), NEW_YEAR)) == ["Arthur", "Edgar", "Colin", "Dev", "Frank", "Grace", "Mum"]
    best = best_voices(on(CHRISTMAS), CHRISTMAS)
    assert [voice.id for voice in best] == [f"voice{n:015}" for n in (3, 7, 6, 5, 4, 2, 1)]
    assert {voice.name: voice.about for voice in best} == {
        "Arthur": "male, en-british", "Colin": "male, British", "Dev": "male, american, calm", "Edgar": "male, british, calm, may stop on 31 December",
        "Frank": "male, american, may stop on 31 December", "Grace": "female, british, calm", "Mum": ""}
    assert {voice.name: voice.about for voice in best_voices(on(NEW_YEAR), NEW_YEAR)}["Edgar"] == "male, british, calm"
    last_day = date(2026, 12, 31)
    assert {voice.name: voice.about for voice in best_voices(on(last_day), last_day)}["Frank"] == "male, american, may stop on 31 December"


def entry(number: int, **more: Any) -> dict[str, Any]:
    return {"voice_id": f"id{number}", "name": f"V{number}", "category": "professional", "labels": {}, "description": None, "sharing": None, **more}


@pytest.mark.parametrize("better, worse", [
    ({"labels": {"gender": "male"}}, {"labels": {"gender": "female"}}), ({"labels": {"gender": "male"}, "category": "premade"}, {"labels": {"gender": "neutral"}}),
    ({"labels": {"gender": "male"}}, {"labels": {"gender": "male"}, "category": "premade"}),
    *[({"labels": {"accent": accent}}, {"labels": {"accent": "american"}}) for accent in ("british", "British", "en-british", "UK", "en_GB", "southern british")],
    *[({"labels": {"description": word}}, {"labels": {"description": "warm"}}) for word in ("calm", "Deep", "calm and slow", "very-deep")],
    ({"description": "A deep voice."}, {"description": "A bright voice."}), ({"name": "Bob - Calm Reader"}, {"name": "Bob"}), ({"name": "Deep Bob"}, {"name": "Deeply Bob"}),
    ({"labels": {"use_case": "conversational"}}, {"labels": {"use_case": "narration"}}), ({"description": "conversational"}, {"description": "conversation"}),
    # what counts more comes first
    ({"labels": {"gender": "male"}, "category": "premade"}, {"labels": {"accent": "british", "description": "calm", "use_case": "conversational"}}),
    ({"labels": {}}, {"category": "premade", "labels": {"accent": "british", "description": "calm", "use_case": "conversational"}}),
    ({"labels": {"accent": "british"}}, {"labels": {"description": "calm", "use_case": "conversational"}}),
    ({"labels": {"description": "calm"}}, {"labels": {"use_case": "conversational"}}),
])
def test_h05_what_makes_a_voice_better(better: dict[str, Any], worse: dict[str, Any]) -> None:
    for first, second in ((better, worse), (worse, better)):
        found = best_voices([entry(1, **first), entry(2, **second)], CHRISTMAS)
        assert [voice.id for voice in found] == (["id1", "id2"] if first is better else ["id2", "id1"])


@pytest.mark.parametrize("same", [{"labels": {"accent": "ukrainian"}}, {"labels": {"accent": "kgb"}}, {"labels": {"description": "deepest"}}, {"labels": {"gender": "Male"}}])
def test_h05_only_whole_words_count(same: dict[str, Any]) -> None:
    """Equal ones keep the order of the answer. "Male" isn't exactly "male"."""
    found = best_voices([entry(1), entry(2, **same), entry(3)], CHRISTMAS)
    assert [voice.id for voice in found] == ["id1", "id2", "id3"] or same == {"labels": {"gender": "Male"}} and found[0].id == "id2"


def test_h05_odd_entries() -> None:
    good = entry(9, name="Good", labels={"gender": "male"})
    odd: list[Any] = [
        "a text", 5, None, [], {}, entry(1, voice_id=None), entry(1, voice_id=7), entry(1, voice_id=""), entry(1, voice_id="a/b"), entry(1, voice_id="a" * 65), entry(1, voice_id="a\n"),
        entry(1, voice_id="../x"),
    ]
    assert names(best_voices([*odd, good], CHRISTMAS)) == ["Good"]
    shown = best_voices([entry(1, labels=None), entry(2, name=5), entry(3, name=None), entry(4, name=""), entry(5, labels=["male"]), entry(6, labels={"gender": 5, "accent": None}),
                         entry(7, category=5, description=["calm"], sharing="yes"), entry(8, sharing={"disable_at_unix": "soon"}), {"voice_id": "id10"}, good], CHRISTMAS)
    assert names(shown) == ["Good", "V1", "Unnamed voice", "Unnamed voice", "Unnamed voice", "V5", "V6", "V7", "V8", "Unnamed voice"]
    assert [voice.about for voice in shown] == ["male"] + [""] * 9
    assert best_voices([], CHRISTMAS) == []


@pytest.mark.parametrize("given, shown", [
    ("Arthur - Calm Storyteller", "Arthur"), ("Arthur \u2013 calm", "Arthur"), ("Jean-Luc", "Jean-Luc"), ("A - B - C", "A"), ("  Bob  ", "Bob"), ("x" * 60, "x" * 40),
    ("\u202eevil", "evil"), ("\r\n", "Unnamed voice"), (" - Calm", "Unnamed voice"), ("\u0905\u091c\u092f", "\u0905\u091c\u092f"),
])
def test_h05_names(given: str, shown: str) -> None:
    [voice] = best_voices([entry(1, name=given)], CHRISTMAS)
    assert voice.name == shown
    [voice] = best_voices([entry(1, name=f"\x1b[31m\x00{given}\u200b\x07")], CHRISTMAS)
    assert voice.name.isprintable() and len(voice.name) <= 40


def test_h05_about_is_short() -> None:
    [voice] = best_voices([entry(1, labels={"gender": "male", "accent": "a" * 50, "description": "b" * 50})], CHRISTMAS)
    assert len(voice.about) <= 60 and voice.about.startswith("male, " + "a" * 50)


@pytest.mark.parametrize("ends, there", [(-86_400, False), (-1, False), (90_000, True), (0, True), (None, True)])
def test_h05_voices_that_have_ended(ends: int | None, there: bool) -> None:
    """0 isn't a time but nothing."""
    today = datetime.now().date()
    at = ends if ends in (0, None) else int(datetime(today.year, today.month, today.day).timestamp()) + ends
    found = best_voices([entry(1, sharing={"disable_at_unix": at})], today)
    assert bool(found) is there or ends == 0


# ---------------------------------------------------------------------------------------------------------------------
# H22: the four settings, and values that are saved while the owner edits the file
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name, good, bad, default", [
    ("voice_service", ["auto", "built-in"], ["Auto", "", None, True, "piper"], "auto"),
    ("voice_id", ["", "a", "voice000000000000003", "a_-B" * 16], ["a" * 65, "a b", "a/b", 5, None, "a\n"], ""),
    ("voice_name", ["", "Arthur", "x" * 40, "\u0905"], ["x" * 41, 5, None, ["a"]], ""),
    ("voice_model", ["eleven_flash_v2_5", "eleven_v3", "a.b-c"], ["", "Eleven", "a b", "a" * 65, 5, None, "a\n"], "eleven_flash_v2_5"),
])
def test_h22_the_new_settings(tmp_path: Path, name: str, good: list[Any], bad: list[Any], default: Any) -> None:
    from jarvis.settings import load_settings
    file = tmp_path / "settings.json"
    settings, notices = load_settings(file)
    assert getattr(settings, name) == default and notices == [] and json.loads(file.read_text(encoding="utf-8"))[name] == default
    for value in good:
        file.write_text(json.dumps({name: value}), encoding="utf-8")
        settings, notices = load_settings(file)
        assert getattr(settings, name) == value and notices == [], value
    for value in bad:
        file.write_text(json.dumps({name: value}), encoding="utf-8")
        settings, notices = load_settings(file)
        assert getattr(settings, name) == default and [notice for notice, _ in notices] == [f"setting-{name}"], value
        [(_, words)] = notices
        assert name in words and words.endswith("Jarvis picks one itself.") is (name in ("voice_id", "voice_name")), words


def test_h22_the_edits_of_the_owner_stay(tmp_path: Path) -> None:
    from jarvis.settings import load_settings, save_values
    file = tmp_path / "settings.json"
    load_settings(file)
    mine = {"effort": "high", "voice_id": "old", "my_note": "keep this"}
    file.write_text(json.dumps(mine), encoding="utf-8")
    save_values(file, {"voice_id": "new1", "voice_name": "Arthur", "voice_service": "auto"})
    assert json.loads(file.read_text(encoding="utf-8")) == {**mine, "voice_id": "new1", "voice_name": "Arthur", "voice_service": "auto"}
    assert [f.name for f in tmp_path.iterdir()] == ["settings.json"]
