"""The shared pieces of 1.2: stopping, files, settings, the key, logs, switches, one instance, state and status line.

Checks A8, A9, A11 and F10 as far as these modules decide them."""
from __future__ import annotations

import ctypes
import errno
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import psutil
import pytest

from helpers import PROGRAM, InThread, hold, make_paths, wait_until
from jarvis.cancel import Cancelled, CancelToken, run_blocking
from jarvis.events import Bus
from jarvis.key import KeyProblem, clean_key, find_key, restore_env, save_key
from jarvis.keypanel import KeyPanel
from jarvis.log import redact
from jarvis.paths import SwitchProblem, make_folders, read_environment
from jarvis.presence import Presence
from jarvis.settings import Settings, load_settings, save_switch
from jarvis.single import SingleInstance
from jarvis.status import StatusLine, battery, memory
from jarvis.store import SaveError, read_json, remove_folder, write_json, write_text

KEY = "sk-ant-api03-" + "aB3_-" * 8
DEFAULTS = Settings(model="claude-opus-5-6", effort="medium", wake_threshold=0.3, voice_speaker=95, mic_on=True, voice_on=True)


# ---------------------------------------------------------------------------------------------------------------------
# cancel.py
# ---------------------------------------------------------------------------------------------------------------------

def test_a_token_is_cancelled_once_and_for_all() -> None:
    token = CancelToken()
    seen: list[str] = []
    token.on_cancel(lambda: seen.append("a"))
    token.on_cancel(lambda: 1 / 0)
    token.on_cancel(lambda: seen.append("b"))
    forget = token.on_cancel(lambda: seen.append("forgotten"))
    forget()
    token.on_cancel(lambda: token.cancel())
    token.on_cancel(lambda: seen.append(str(token.is_set)))
    assert token.is_set is False and token.wait(0.01) is False
    token.check()
    InThread(token.cancel).result(2)
    token.cancel()
    assert sorted(seen) == ["True", "a", "b"]
    assert token.is_set is True and token.wait(5) is True
    with pytest.raises(Cancelled):
        token.check()
    token.on_cancel(lambda: seen.append("late"))
    assert seen[-1] == "late"
    forget()


def test_a_waiting_thread_wakes_at_once() -> None:
    token = CancelToken()
    waiting = InThread(lambda: (token.wait(20), time.monotonic()))
    time.sleep(0.05)
    cancelled = time.monotonic()
    token.cancel()
    result, woke = waiting.result(1)
    assert result is True and woke - cancelled < 0.1


def test_run_blocking() -> None:
    def com_is_ready() -> tuple[int, bool, bool, str]:
        again = ctypes.windll.ole32.CoInitialize(None)
        ctypes.windll.ole32.CoUninitialize()
        me = threading.current_thread()
        return again, me.daemon, me is threading.main_thread(), me.name

    again, daemon, main, name = run_blocking(com_is_ready, CancelToken(), "volume")
    assert (again, daemon, main) == (1, True, False)
    assert "volume" in name
    with pytest.raises(ZeroDivisionError):
        run_blocking(lambda: 1 / 0, CancelToken(), "x")


def test_run_blocking_is_left_at_once() -> None:
    token, go_on, finished = CancelToken(), threading.Event(), threading.Event()
    asked = InThread(lambda: run_blocking(lambda: (go_on.wait(10), finished.set()), token, "x"))
    time.sleep(0.05)
    token.cancel()
    with pytest.raises(Cancelled):
        asked.result(0.3)
    assert not finished.is_set()
    go_on.set()
    assert finished.wait(2)
    with pytest.raises(Cancelled):
        run_blocking(lambda: time.sleep(5), token, "x")


# ---------------------------------------------------------------------------------------------------------------------
# events.py
# ---------------------------------------------------------------------------------------------------------------------

def test_the_bus() -> None:
    bus, one, two = Bus(), [], []
    leave = bus.subscribe(lambda e: one.append((e, threading.get_ident())))
    bus.subscribe(lambda e: two.append(e["type"]))
    bus.emit({"type": "a"})
    leave()
    bus.emit({"type": "b"})
    assert one == [({"type": "a"}, threading.get_ident())]
    assert two == ["a", "b"]


# ---------------------------------------------------------------------------------------------------------------------
# store.py: section 9.1
# ---------------------------------------------------------------------------------------------------------------------

def numbers(value: Any) -> list[int]:
    if not isinstance(value, list):
        raise ValueError("not a list")
    return value


def test_a08_reading(tmp_path: Path) -> None:
    file = tmp_path / "x.json"
    loaded = read_json(file, numbers, [7])
    assert (loaded.value, loaded.trouble, loaded.set_aside) == ([7], "", "")
    assert list(tmp_path.iterdir()) == []
    file.write_text("[1, 2]", encoding="utf-8")
    loaded = read_json(file, numbers, [7])
    assert (loaded.value, loaded.trouble, loaded.set_aside) == ([1, 2], "", "")


@pytest.mark.parametrize("content", [b"{broken", b"", b"\xff\xfe\x00", b'{"a": 1}', b"[1, 2"])
def test_a08_a_damaged_file_is_set_aside(tmp_path: Path, content: bytes) -> None:
    file = tmp_path / "x.json"
    file.write_bytes(content)
    loaded = read_json(file, numbers, [7])
    assert (loaded.value, loaded.trouble) == ([7], "damaged")
    (kept,) = tmp_path.iterdir()
    assert re.fullmatch(r"x\.json\.damaged-\d{8}-\d{6}", kept.name)
    assert loaded.set_aside == kept.name
    assert kept.read_bytes() == content


def test_a08_two_damaged_files_in_one_second_are_both_kept(tmp_path: Path) -> None:
    file = tmp_path / "x.json"
    for content in (b"{one", b"{two", b"{three"):
        file.write_bytes(content)
        read_json(file, numbers, [])
    kept = [p.read_bytes() for p in tmp_path.iterdir()]
    assert sorted(kept) == [b"{one", b"{three", b"{two"]


def test_a08_a_file_that_is_held(tmp_path: Path) -> None:
    file = tmp_path / "x.json"
    file.write_text("[1]")
    let_go = hold(file)
    started = time.monotonic()
    loaded = read_json(file, numbers, [7])
    took = time.monotonic() - started
    let_go()
    assert (loaded.value, loaded.trouble) == ([7], "locked")
    assert 0.7 < took < 2
    assert file.read_text() == "[1]" and len(list(tmp_path.iterdir())) == 1


def test_a08_a_file_that_is_held_for_a_moment(tmp_path: Path) -> None:
    file = tmp_path / "x.json"
    file.write_text("[1]")
    let_go = hold(file)
    threading.Timer(0.3, let_go).start()
    assert read_json(file, numbers, [7]).value == [1]
    let_go = hold(file)
    threading.Timer(0.2, let_go).start()
    write_json(file, [2])
    assert json.loads(file.read_bytes()) == [2]


def test_a_folder_with_a_file_that_is_held_for_a_moment(tmp_path: Path) -> None:
    folder = tmp_path / "site" / "images"
    folder.mkdir(parents=True)
    for name in ("one.jpg", "two.jpg"):
        (folder / name).write_text("x")
    let_go = hold(folder / "one.jpg")
    threading.Timer(0.2, let_go).start()
    remove_folder(tmp_path / "site")
    assert not (tmp_path / "site").exists()
    remove_folder(tmp_path / "site")          # one that isn't there is no problem either


def test_writing(tmp_path: Path) -> None:
    file = tmp_path / "x.json"
    value = {"format": 1, "text": "Zo\u00eb \u65e5\u672c \U0001f600", "list": [1]}
    write_json(file, value)
    assert json.loads(file.read_bytes().decode("utf-8")) == value
    assert '\n  "format": 1' in file.read_text(encoding="utf-8").replace("\r\n", "\n")
    write_text(tmp_path / "y.txt", "a\r\nb\nZo\u00eb")
    assert (tmp_path / "y.txt").read_bytes() == "a\r\nb\nZo\u00eb".encode()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["x.json", "y.txt"]


@pytest.mark.parametrize("why, what_to_do", [("held", "Another program may be using the file, or it is write-protected."), ("full", "Free some space and try again.")])
def test_writing_that_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, why: str, what_to_do: str) -> None:
    file = tmp_path / "x.json"
    file.write_text("[1]")

    def full(*args: Any) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    let_go = hold(file) if why == "held" else lambda: None
    if why == "full":
        monkeypatch.setattr("os.fsync", full)
    try:
        with pytest.raises(SaveError) as failed:
            write_json(file, [2])
    finally:
        let_go()
    said = re.fullmatch(r"(.+) couldn't be saved: (.+?)\. (.+)", str(failed.value))
    assert said and said[3] == what_to_do and not re.search(r"Error|\[|\d", said[2]), str(failed.value)
    assert file.read_text() == "[1]"
    assert [p.name for p in tmp_path.iterdir()] == ["x.json"]


# ---------------------------------------------------------------------------------------------------------------------
# settings.py: section 9.2
# ---------------------------------------------------------------------------------------------------------------------

def test_a09_defaults(tmp_path: Path) -> None:
    assert load_settings(tmp_path / "settings.json") == (DEFAULTS, [])


@pytest.mark.parametrize("name, value", [
    ("model", "claude-sonnet-5-6"), ("model", "claude-haiku-4.5"), *[("effort", e) for e in ("low", "medium", "high", "xhigh", "max")],
    ("wake_threshold", 0.1), ("wake_threshold", 0.5), ("wake_threshold", 0.9), ("voice_speaker", 0), ("voice_speaker", 108), ("mic_on", False), ("voice_on", False)])
def test_a10_allowed_values(tmp_path: Path, name: str, value: Any) -> None:
    file = tmp_path / "settings.json"
    file.write_text(json.dumps({name: value, "something_new": [1]}))
    settings, notices = load_settings(file)
    assert settings == Settings(**({k: getattr(DEFAULTS, k) for k in vars(DEFAULTS)} | {name: value}))
    assert notices == []


@pytest.mark.parametrize("name, value", [
    ("model", "gpt-4"), ("model", "claude-"), ("model", "Claude-Opus"), ("model", "claude-opus-5-6; x"), ("model", 5), ("model", None),
    ("effort", "huge"), ("effort", "High"), ("effort", True), ("effort", ["low"]),
    ("wake_threshold", 0.09), ("wake_threshold", 0.91), ("wake_threshold", 0), ("wake_threshold", 1), ("wake_threshold", "0.5"), ("wake_threshold", True),
    ("wake_threshold", None), ("wake_threshold", float("nan")),
    ("voice_speaker", -1), ("voice_speaker", 109), ("voice_speaker", 95.5), ("voice_speaker", "95"), ("voice_speaker", True),
    ("mic_on", 1), ("mic_on", "true"), ("mic_on", None), ("voice_on", 0), ("voice_on", "off")])
def test_a09_a_value_that_is_not_allowed(tmp_path: Path, name: str, value: Any) -> None:
    file = tmp_path / "settings.json"
    given = {"model": "claude-sonnet-5-6", "effort": "high", "wake_threshold": 0.7, "voice_speaker": 23, "mic_on": False, "voice_on": False}
    file.write_text(json.dumps(given | {name: value}))
    before = file.read_bytes()
    settings, notices = load_settings(file)
    assert settings == Settings(**(given | {name: getattr(DEFAULTS, name)}))
    ((notice, text),) = notices
    assert notice == f"setting-{name}"
    assert re.fullmatch(rf"In data\\settings\.json, {name} isn't valid\. Jarvis uses .+ instead\.", text)
    assert file.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir()] == ["settings.json"]


def test_a09_two_wrong_values_give_two_notices(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text('{"effort": "huge", "mic_on": 3, "voice_speaker": 23}')
    settings, notices = load_settings(file)
    assert settings.voice_speaker == 23
    assert sorted(n for n, _ in notices) == ["setting-effort", "setting-mic_on"]


@pytest.mark.parametrize("content", ["{broken", "[]", '"x"', "null"])
def test_a08_damaged_settings(tmp_path: Path, content: str) -> None:
    file = tmp_path / "settings.json"
    file.write_text(content)
    settings, notices = load_settings(file)
    assert settings == DEFAULTS
    ((notice, text),) = notices
    (kept,) = [p.name for p in tmp_path.iterdir() if "damaged" in p.name]
    assert notice.startswith("file-settings")
    assert text == f"The file with your settings was damaged. Jarvis has set it aside as {kept} and started with the standard settings."


def test_a08_held_settings(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text('{"effort": "high"}')
    let_go = hold(file)
    settings, notices = load_settings(file)
    let_go()
    assert settings == DEFAULTS
    ((notice, text),) = notices
    assert notice.startswith("file-settings")
    assert text == ("The file with your settings is in use by another program. Close that program and start Jarvis again. Until then, changes "
                    "aren't saved.")


def test_the_buttons_change_only_their_own_value(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text('{"model": "claude-sonnet-5-6", "mic_on": true, "effort": "huge", "mine": [1, 2]}')
    save_switch(file, "mic_on", False)
    assert json.loads(file.read_text()) == {"model": "claude-sonnet-5-6", "mic_on": False, "effort": "huge", "mine": [1, 2]}
    save_switch(file, "voice_on", False)
    assert json.loads(file.read_text()) == {"model": "claude-sonnet-5-6", "mic_on": False, "effort": "huge", "mine": [1, 2], "voice_on": False}


def test_the_buttons_never_destroy_a_file_that_is_being_edited(tmp_path: Path) -> None:
    file = tmp_path / "settings.json"
    file.write_text('{"model": "claude-sonnet-5-6", ')
    try:
        save_switch(file, "mic_on", False)
    except SaveError:
        pass
    assert any(p.read_text() == '{"model": "claude-sonnet-5-6", ' for p in tmp_path.iterdir())


# ---------------------------------------------------------------------------------------------------------------------
# key.py: sections 8.8 and 9.5
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("pasted", [
    KEY, f"  {KEY}\r\n", f'"{KEY}"', f"'{KEY}'", f"ANTHROPIC_API_KEY={KEY}", f'ANTHROPIC_API_KEY="{KEY}"\n', f"{KEY[:30]}\n{KEY[30:]}",
    f"{KEY[:30]} {KEY[30:]}", f" ANTHROPIC_API_KEY = {KEY} "])
def test_a04_a_key_is_cleaned(pasted: str) -> None:
    assert clean_key(pasted) == KEY


@pytest.mark.parametrize("pasted", ["", "hello", "sk-ant-", "sk-ant-" + "a" * 19, "sk-proj-" + "a" * 40, KEY + "\u00e9", KEY + ";", "x" + KEY,
                                    "OTHER=" + KEY, "sk-ant-" + "a" * 20 + "\x00"])
def test_a04_what_is_not_a_key(pasted: str) -> None:
    with pytest.raises(KeyProblem) as failed:
        clean_key(pasted)
    assert str(failed.value) == ("That isn't a whole Claude key. It starts with sk-ant- and is about 100 characters long. The key page shows a key only once, so if you "
                                 "can't see yours any more, create a new one there and paste it here.")


@pytest.mark.parametrize("before, others", [
    (None, []),
    (b"", []),
    (b"OTHER=1", [b"OTHER=1"]),
    (b"OTHER=1\n", [b"OTHER=1"]),
    (b"A=1\r\nANTHROPIC_API_KEY=old\r\nB=2\r\n", [b"A=1", b"B=2"]),
    (b"# my keys\n\nANTHROPIC_API_KEY=\"old\"  # note\nB=2", [b"# my keys", b"", b"B=2"]),
    (b"# ANTHROPIC_API_KEY=old\nMY_ANTHROPIC_API_KEY=x\nANTHROPIC_API_KEY_2=y\n", [b"# ANTHROPIC_API_KEY=old", b"MY_ANTHROPIC_API_KEY=x",
                                                                                b"ANTHROPIC_API_KEY_2=y"]),
    (b"export ANTHROPIC_API_KEY=old\nB=2\n", [b"B=2"]),
    (b"ANTHROPIC_API_KEY=old\nB=2\nANTHROPIC_API_KEY=older\n", [b"B=2"]),
    ("NAME=Zo\u00eb\n".encode(), ["NAME=Zo\u00eb".encode()]),
])
def test_a04_saving_a_key(tmp_path: Path, before: bytes | None, others: list[bytes]) -> None:
    paths = make_paths(tmp_path)
    if before is not None:
        paths.env_file.write_bytes(before)
    save_key(paths, KEY)
    assert find_key(paths, None) == KEY
    assert find_key(paths, "sk-ant-from-windows-aaaaaaaaaaaaaaaaaaa") == KEY
    lines = paths.env_file.read_bytes().replace(b"\r\n", b"\n").split(b"\n")
    for line in others:
        assert line in lines
    assert sum(b"ANTHROPIC_API_KEY=" + KEY.encode() in line for line in lines) == 1
    assert b"old" not in b"".join(line for line in lines if line not in others)
    restore_env(paths, before)
    if before is None:
        assert not paths.env_file.exists()
    else:
        assert paths.env_file.read_bytes() == before


def test_a04_a_file_that_cannot_be_written(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    paths.env_file.write_bytes(b"OTHER=1\n")
    let_go = hold(paths.env_file)
    try:
        with pytest.raises(SaveError):
            save_key(paths, KEY)
    finally:
        let_go()
    assert paths.env_file.read_bytes() == b"OTHER=1\n"


def test_a04_the_panel_can_be_used_again_after_any_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """While it says "Checking the key...", it takes no key."""
    env = read_environment({"JARVIS_DATA_DIR": str(tmp_path / "root"), "JARVIS_BASE_URL": "http://127.0.0.1:9"})
    make_folders(env.paths)
    env.paths.env_file.write_bytes(b"OTHER=1\n")
    said: list[tuple[str, str]] = []
    panel = KeyPanel(env, lambda: "claude-opus-5-6", lambda event: said.append((event["kind"], event["message"])), lambda key: None)
    let_go = hold(env.paths.env_file)
    try:
        panel.save(KEY)
        wait_until(lambda: said[-1][0] == "error", 5)
    finally:
        let_go()
    assert said == [("busy", "Checking the key..."), ("error", "The key couldn't be saved: Windows doesn't allow it. Another program may be using the file, "
                                                               "or it is write-protected.")]
    monkeypatch.setattr("jarvis.keypanel.save_key", lambda paths, key: 1 / 0)
    panel.save(KEY)
    wait_until(lambda: len(said) == 4, 5)
    assert said[2][0] == "busy" and said[3] == ("error", "Something went wrong inside Jarvis. Ask again. If it keeps happening, the details are in the "
                                                         "folder data\\logs.")


def test_a06_a_key_file_that_is_held_for_a_moment(tmp_path: Path) -> None:
    """Otherwise Jarvis would ask for a new key, although the owner's is there."""
    paths = make_paths(tmp_path)
    paths.env_file.write_text(f"ANTHROPIC_API_KEY={KEY}\n")
    threading.Timer(0.3, hold(paths.env_file)).start()
    assert find_key(paths, None) == KEY
    threading.Timer(0.3, hold(paths.env_file)).start()
    save_key(paths, KEY + "x")
    assert find_key(paths, None) == KEY + "x"


def test_a06_where_the_key_comes_from(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = make_paths(tmp_path)
    monkeypatch.delenv("OTHER", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert find_key(paths, None) is None
    assert find_key(paths, KEY) == KEY
    paths.env_file.write_text("ANTHROPIC_API_KEY=\nOTHER=1\n")
    assert find_key(paths, None) is None
    assert find_key(paths, KEY) == KEY
    paths.env_file.write_text(f"ANTHROPIC_API_KEY='{KEY}x'\nOTHER=1\n")
    assert find_key(paths, KEY) == KEY + "x"
    assert "OTHER" not in os.environ and "ANTHROPIC_API_KEY" not in os.environ


# ---------------------------------------------------------------------------------------------------------------------
# paths.py and the switches of 11.1
# ---------------------------------------------------------------------------------------------------------------------

def test_no_switch_at_all() -> None:
    """Only reads: the owner's folders come from Windows and nothing is made."""
    env = read_environment({})
    paths = env.paths
    assert (env.base_url, env.dry_run, env.hidden, env.audio_in, env.audio_out) == ("https://api.anthropic.com", False, False, None, None)
    assert (paths.program, paths.root, paths.models) == (PROGRAM, PROGRAM, PROGRAM / "models")
    assert paths.python == PROGRAM / ".venv" / "Scripts" / "python.exe"
    assert paths.home == Path(os.environ["USERPROFILE"])
    assert paths.startup == Path(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs", "Startup")
    for name in ("desktop", "documents", "downloads", "pictures", "music", "videos"):
        assert getattr(paths, name).is_absolute()


def test_a_folder_that_the_owner_has_deleted(monkeypatch: pytest.MonkeyPatch) -> None:
    """Somebody without any music may have no such folder. Windows still knows its place, and Jarvis has to start all the same."""
    import jarvis.paths
    monkeypatch.setitem(jarvis.paths.ALL_FOLDERS, "music", "DE92C1C7-837F-4F69-A3BB-86E631204A23")        # one for playlists, which hardly any PC has
    music = read_environment({}).paths.music
    if music.exists():
        pytest.skip("this PC has that folder")
    assert music.is_absolute() and music.name == "Playlists"


def test_every_switch(tmp_path: Path) -> None:
    root = tmp_path / "root"
    sound = tmp_path / "in.wav"
    env = read_environment({"JARVIS_DATA_DIR": str(root), "JARVIS_BASE_URL": "http://127.0.0.1:5000", "JARVIS_DRY_RUN": "1", "JARVIS_HIDDEN": "1",
                            "JARVIS_AUDIO_IN": str(sound), "JARVIS_AUDIO_OUT": str(tmp_path / "out.wav")})
    assert (env.base_url, env.dry_run, env.hidden, env.audio_in, env.audio_out) == (
        "http://127.0.0.1:5000", True, True, sound, tmp_path / "out.wav")
    data = root / "data"
    folders = dict(vars(env.paths))
    assert folders.pop("startup").is_relative_to(root / "home"), "a trial run must never reach the owner's own"
    assert folders == {
        "program": PROGRAM, "models": PROGRAM / "models", "python": PROGRAM / ".venv" / "Scripts" / "python.exe", "root": root,
        "env_file": root / ".env", "skills": root / "skills", "data": data, "settings_file": data / "settings.json",
        "memory_file": data / "memory.json", "reminders_file": data / "reminders.json", "plans_file": data / "plans.json",
        "backups": data / "backups", "logs": data / "logs",
        "pack": data / "modules.pack", "webview": data / "webview", "work": data / "work", "dry_run_log": data / "dry_run.jsonl", "home": root / "home",
        **{name: root / "home" / name.capitalize() for name in ("desktop", "documents", "downloads", "pictures", "music", "videos")}}
    make_folders(env.paths)
    for folder in ("skills", "data/backups", "data/logs", "data/webview", "data/work", "home/Desktop", "home/Documents", "home/Downloads",
                   "home/Pictures", "home/Music", "home/Videos"):
        assert (root / folder).is_dir(), folder


def test_a06_a_real_key_never_reaches_a_test_server() -> None:
    assert read_environment({"ANTHROPIC_API_KEY": KEY}).env_key == KEY
    assert read_environment({"ANTHROPIC_API_KEY": KEY, "JARVIS_BASE_URL": "http://127.0.0.1:1"}).env_key is None


@pytest.mark.parametrize("variable, value", [
    ("JARVIS_DATA_DIR", "relative\\folder"), ("JARVIS_DATA_DIR", "C:folder"), ("JARVIS_DATA_DIR", "\\folder"),
    ("JARVIS_BASE_URL", "nonsense"), ("JARVIS_BASE_URL", "ftp://127.0.0.1"), ("JARVIS_BASE_URL", "http://"), ("JARVIS_BASE_URL", "127.0.0.1:5000")])
def test_a_wrong_switch(variable: str, value: str) -> None:
    with pytest.raises(SwitchProblem) as failed:
        read_environment({variable: value})
    assert re.fullmatch(rf"The setting {variable} isn't usable: .+", str(failed.value))


@pytest.mark.parametrize("variable, field", [("JARVIS_DRY_RUN", "dry_run"), ("JARVIS_HIDDEN", "hidden")])
@pytest.mark.parametrize("value", ["true", "yes", "on", "2", " 1"])
def test_a_switch_is_never_ignored_in_silence(variable: str, field: str, value: str) -> None:
    """Who writes JARVIS_DRY_RUN=yes believes that nothing real happens."""
    try:
        assert getattr(read_environment({variable: value}), field) is True
    except SwitchProblem as e:
        assert variable in str(e)


# ---------------------------------------------------------------------------------------------------------------------
# log.py: section 9.7. In a process of its own, because it sets up the logging of the whole process.
# ---------------------------------------------------------------------------------------------------------------------

def in_a_new_process(code: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", code, *args], cwd=PROGRAM / "tests", env=os.environ | {"PYTHONPATH": str(PROGRAM)},
                          capture_output=True, text=True, encoding="utf-8", timeout=60)


def test_a16_redact() -> None:
    assert redact(f"key {KEY} end") == "key sk-ant-[removed] end"
    assert redact(f"'{KEY}',\"{KEY}\"") == "'sk-ant-[removed]',\"sk-ant-[removed]\""
    assert redact("nothing to hide") == "nothing to hide"


def test_a16_the_log(tmp_path: Path) -> None:
    done = in_a_new_process("""
import logging, sys
from pathlib import Path
from helpers import make_paths
from jarvis.log import event, start_logging
paths = make_paths(Path(sys.argv[1]))
paths.logs.mkdir(parents=True, exist_ok=True)
start_logging(paths, False)
event("start", version="1", hidden=True)
event("tool", tool="open_app", status="done", seconds=0.5, count=None)
event("error", where=sys.argv[2])
event("state", state="idle\\nstop forged=1")
logging.getLogger("anthropic").info("a request")
logging.getLogger("anthropic._base_client").debug("a body")
logging.getLogger("httpx2").info("an address")
logging.getLogger("some.library").warning("a key %s", sys.argv[2])
logging.shutdown()
""", str(tmp_path), KEY)
    assert done.returncode == 0, done.stderr
    assert done.stdout == "" and KEY not in done.stderr
    log = (tmp_path / "jarviss" / "data" / "logs" / "jarvis.log").read_text(encoding="utf-8")
    lines = log.splitlines()
    assert re.search(r"\d\d:\d\d:\d\d.*\bstart\b.*version=1.*hidden=true", lines[0], re.I)
    assert re.search(r"\btool\b.*tool=open_app.*status=done.*seconds=0\.5", lines[1])
    assert "sk-ant-[removed]" in lines[2] and KEY not in log
    assert sum("forged" in line for line in lines) == 1 and re.search(r"\bstate\b.*forged", log)
    for never in ("a request", "a body", "an address"):
        assert never not in log


def test_the_log_stays_small(tmp_path: Path) -> None:
    done = in_a_new_process("""
import logging, sys
from pathlib import Path
from helpers import make_paths
from jarvis.log import event, start_logging
paths = make_paths(Path(sys.argv[1]))
paths.logs.mkdir(parents=True, exist_ok=True)
start_logging(paths, False)
for n in range(8000):
    event("state", n=n, text="x" * 1000)
logging.shutdown()
""", str(tmp_path))
    assert done.returncode == 0, done.stderr
    files = {p.name: p.stat().st_size for p in (tmp_path / "jarviss" / "data" / "logs").glob("jarvis.log*")}
    assert set(files) == {"jarvis.log", *(f"jarvis.log.{n}" for n in range(1, 6))}
    assert all(size <= 1024 * 1024 for size in files.values())


# ---------------------------------------------------------------------------------------------------------------------
# single.py: section 2.5
# ---------------------------------------------------------------------------------------------------------------------

def event_exists(name: str) -> bool:
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenEventW.restype = ctypes.c_void_p
    handle = kernel.OpenEventW(0x00100000, False, name)
    if handle:
        kernel.CloseHandle(ctypes.c_void_p(handle))
    return bool(handle)


def test_a11_the_second_start(tmp_path: Path) -> None:
    digest = hashlib.sha256(str(tmp_path.resolve()).lower().encode()).hexdigest()[:16]
    first, second, elsewhere = SingleInstance(tmp_path), SingleInstance(tmp_path), SingleInstance(tmp_path / "other")
    shown: list[float] = []
    try:
        assert first.acquire() == "first"
        assert event_exists(f"Local\\Jarvis-{digest}-show") and event_exists(f"Local\\Jarvis-{digest}-shown")
        assert elsewhere.acquire() == "first"
        first.on_second_launch(lambda: shown.append(time.monotonic()))
        for n in (1, 2, 3):
            started = time.monotonic()
            assert second.acquire() == "shown"
            assert time.monotonic() - started < 2
            wait_until(lambda: len(shown) == n, 2)
            second.release()
    finally:
        for each in (first, second, elsewhere):
            each.release()
    assert not event_exists(f"Local\\Jarvis-{digest}-show")
    again = SingleInstance(tmp_path)
    assert again.acquire() == "first"
    again.release()


def test_a11_one_that_does_not_answer(tmp_path: Path) -> None:
    first, second = SingleInstance(tmp_path), SingleInstance(tmp_path)
    try:
        assert first.acquire() == "first"
        started = time.monotonic()
        assert second.acquire() == "stuck"
        assert 4.5 < time.monotonic() - started < 12
    finally:
        first.release()
        second.release()


def test_a11_one_that_was_just_closing(tmp_path: Path) -> None:
    first, second = SingleInstance(tmp_path), SingleInstance(tmp_path)
    try:
        assert first.acquire() == "first"
        threading.Timer(1, first.release).start()
        assert second.acquire() == "first"
    finally:
        first.release()
        second.release()


def test_a11_one_whose_window_is_not_there_yet(tmp_path: Path) -> None:
    """A cold start needs longer for its window than the second one waits, and the owner double-clicks again."""
    first, second = SingleInstance(tmp_path), SingleInstance(tmp_path)
    shown: list[str] = []
    try:
        assert first.acquire() == "first"
        first.on_second_launch(lambda: True)
        assert first.was_asked is False
        assert second.acquire() == "shown" and first.was_asked is True
        first.on_second_launch(lambda: shown.append("window"))
        assert second.acquire() == "shown" and shown == ["window"]
    finally:
        first.release()
        second.release()


def test_a11_two_starts_while_the_first_is_closing(tmp_path: Path) -> None:
    """One of them takes its place, and shows itself to the other. Neither ends without a Jarvis, and neither calls it stuck."""
    old, *new = (SingleInstance(tmp_path) for _ in range(3))
    places: list[str] = []

    def start(one: SingleInstance) -> None:
        place = one.acquire()
        if place == "first":
            one.on_second_launch(lambda: True)
        places.append(place)

    try:
        assert old.acquire() == "first"
        old.on_second_launch(lambda: False)
        threading.Timer(1.5, old.release).start()
        both = [InThread(lambda one=one: start(one)) for one in new]
        for each in both:
            each.result(10)
        assert sorted(places) == ["first", "shown"]
    finally:
        for one in (old, *new):
            one.release()


def test_a11_an_answer_that_came_too_late_is_for_nobody_else(tmp_path: Path) -> None:
    first, second = SingleInstance(tmp_path), SingleInstance(tmp_path)
    calls: list[int] = []

    def slowly() -> bool:
        calls.append(1)
        time.sleep(0.15)
        return len(calls) < 3

    try:
        assert first.acquire() == "first"
        first.on_second_launch(slowly)
        assert second.acquire() == "shown"
        time.sleep(0.6)
        assert len(calls) == 2, "the second question was answered when nobody waited any more"
        assert second.acquire() == "stuck"
    finally:
        first.release()
        second.release()


# ---------------------------------------------------------------------------------------------------------------------
# presence.py: section 8.4, the part of F10 that Python decides
# ---------------------------------------------------------------------------------------------------------------------

IDLE = {"has_key": True, "loaded": True, "busy": False, "speaking": False, "card": "", "listening": "", "mic": "on"}


class Screen:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.presence = Presence(self.events.append)

    def shows(self, **flags: object) -> tuple[str, str, str]:
        self.presence.set(**flags)
        last = self.events[-1]
        assert last["type"] == "state" and set(last) == {"type", "state", "word", "hint"}
        return last["state"], last["word"], last["hint"]


@pytest.mark.parametrize("flags, expected", [
    ({"loaded": False, "mic": "loading"}, ("starting", "STARTING", "Getting ready. You can type already.")),
    ({"has_key": False}, ("no_key", "NO KEY", "Jarvis needs your Claude key first.")),
    ({"has_key": False, "loaded": False, "mic": "loading"}, ("no_key", "NO KEY", "Jarvis needs your Claude key first.")),
    ({}, ("idle", "STANDING BY", 'Say "Hey Jarvis", click the ring, or type below.')),
    ({"mic": "loading"}, ("idle", "STANDING BY", "Voice is still loading. You can type already.")),
    ({"mic": "off"}, ("idle", "STANDING BY", "The mic is off. Click the ring to talk, or type below.")),
    ({"mic": "unavailable"}, ("idle", "STANDING BY", "Type below. The mic isn't available.")),
    ({"listening": "wake"}, ("listening", "LISTENING", "Go ahead.")),
    ({"listening": "follow_up"}, ("listening", "LISTENING", "Anything else? No need to say my name.")),
    ({"listening": "hearing"}, ("listening", "LISTENING", "Working out what you said.")),
    ({"listening": "answer", "counting": True}, ("listening", "LISTENING", 'Say "stop", or press "Stop it".')),
    # A click has answered the card, and the window for a spoken answer closes a moment later.
    ({"busy": True, "listening": "answer"}, ("thinking", "THINKING", "Working on it.")),
    ({"busy": True}, ("thinking", "THINKING", "Working on it.")),
    ({"busy": True, "speaking": True}, ("speaking", "SPEAKING", 'To interrupt, click the ring or say "Hey Jarvis".')),
    ({"speaking": True, "mic": "off"}, ("speaking", "SPEAKING", "To interrupt, click the ring.")),
    ({"busy": True, "card": True}, ("approval", "NEEDS YOUR OK", "Read the card, then choose.")),
    ({"busy": True, "card": True, "mic": "off"}, ("approval", "NEEDS YOUR OK", "Read the card, then choose.")),
    ({"busy": True, "card": True, "listening": "hearing"}, ("approval", "NEEDS YOUR OK", "Working out what you said.")),
    ({"busy": True, "card": True, "listening": "answer"}, ("approval", "NEEDS YOUR OK", "Say yes or no, or choose on the card.")),
])
def test_f10_state_word_and_hint(flags: dict[str, Any], expected: tuple[str, str, str]) -> None:
    assert Screen().shows(**(IDLE | flags)) == expected


def test_f10_the_hints_of_a_card_one_after_the_other() -> None:
    """Once the window for a yes has closed, the owner has to be told how to get another one."""
    read, say, hearing = "Read the card, then choose.", "Say yes or no, or choose on the card.", "Working out what you said."
    again = 'Say "Hey Jarvis", then yes or no. Or choose on the card.'
    screen = Screen()
    screen.shows(**IDLE)
    for _ in range(2):              # the next card begins anew
        for flags, hint in (({"busy": True, "card": "ask"}, read), ({"speaking": True}, read), ({"speaking": False}, read), ({"listening": "answer"}, say),
                            ({"listening": "hearing"}, hearing), ({"listening": "answer"}, say), ({"listening": ""}, again), ({"listening": "answer"}, say),
                            ({"listening": ""}, again), ({"mic": "off"}, read)):
            assert screen.shows(**flags) == ("approval", "NEEDS YOUR OK", hint), flags
        screen.shows(card="", mic="on")


def test_f10_the_first_that_applies() -> None:
    screen = Screen()
    everything = {"has_key": False, "loaded": False, "busy": True, "speaking": True, "card": "ask", "listening": "wake", "mic": "on"}
    assert screen.shows(**everything)[0] == "no_key"
    assert screen.shows(has_key=True)[0] == "approval"
    assert screen.shows(card="")[0] == "listening"
    assert screen.shows(listening="")[0] == "speaking"
    assert screen.shows(speaking=False)[0] == "thinking"
    screen.presence.problem()
    assert screen.events[-1]["state"] == "thinking"
    assert screen.shows(busy=False) == ("error", "PROBLEM", "See the message in the conversation.")


def test_f10_a_problem_is_shown_for_8_seconds() -> None:
    loading, ready = Screen(), Screen()
    loading.shows(**(IDLE | {"loaded": False}))
    ready.shows(**IDLE)
    started = time.monotonic()
    for screen in (loading, ready):
        screen.presence.problem()
        assert screen.events[-1]["state"] == "error"
    wait_until(lambda: loading.events[-1]["state"] == "starting" and ready.events[-1]["state"] == "idle", 10)
    assert 7.8 < time.monotonic() - started < 9.5


# ---------------------------------------------------------------------------------------------------------------------
# status.py: section 8.5
# ---------------------------------------------------------------------------------------------------------------------

def test_the_numbers() -> None:
    used, total = memory()
    assert total == pytest.approx(psutil.virtual_memory().total / 2**30, abs=0.1)
    assert 0 < used < total
    power, real = battery(), psutil.sensors_battery()
    assert (power is None) == (real is None)
    if power and real:
        assert abs(power[0] - real.percent) <= 1 and power[1] == real.power_plugged


@pytest.mark.parametrize("cost, text", [(0.0, "$0.00"), (0.0034, "under $0.01"), (0.0099, "under $0.01"), (0.01, "$0.01"), (0.044, "$0.04"),
                                        (1.239, "$1.24"), (12.0, "$12.00")])
def test_the_status_line(cost: float, text: str) -> None:
    events: list[dict[str, Any]] = []
    line = StatusLine(events.append, lambda: cost)
    line.start()
    try:
        wait_until(lambda: events, 4)
    finally:
        line.stop()
    first = events[0]
    assert set(first) == {"type", "time", "battery", "cpu", "memory", "cost"}
    assert first["type"] == "status" and first["cost"] == text
    assert re.fullmatch(r"\d\d:\d\d", first["time"])
    assert re.fullmatch(r"\d{1,3}%(, charging)?|none", first["battery"])
    assert re.fullmatch(r"\d{1,3}%", first["cpu"])
    assert re.fullmatch(r"\d+\.\d of \d+\.\d GB", first["memory"])


def test_the_status_line_moves_every_2_seconds() -> None:
    times: list[float] = []
    line = StatusLine(lambda e: times.append(time.monotonic()), lambda: 0.0)
    line.start()
    wait_until(lambda: len(times) >= 3, 8)
    line.stop()
    seen = len(times)
    assert all(1.7 < b - a < 2.6 for a, b in zip(times, times[1:]))
    time.sleep(2.3)
    assert len(times) == seen
