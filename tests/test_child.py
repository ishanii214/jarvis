"""Programs that Jarvis runs: section 5.7, checks C17, C18, C19 and C24, and the skills' own process in 6.6.

Everything started here belongs to these tests and is harmless."""
from __future__ import annotations

import inspect
import json
import os
import secrets
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import psutil
import pytest

from helpers import FILLS_THE_MEMORY, PROGRAM, InThread, Watched, contents, make_paths, marked, replace_everywhere, wait_until
from jarvis.cancel import Cancelled, CancelToken
from jarvis.pc.base import ChildResult
from jarvis.pc.child import child_environment, run_child
from jarvis.pc.windows import WindowsPc

ALLOWED = {name.upper() for name in (
    "SystemRoot", "windir", "SystemDrive", "ComSpec", "PATHEXT", "PATH", "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA",
    "LOCALAPPDATA", "ProgramData", "ProgramFiles", "ProgramFiles(x86)", "CommonProgramFiles", "PUBLIC", "USERNAME", "COMPUTERNAME",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS", "PYTHONUTF8", "OPENBLAS_NUM_THREADS")}
# what the starter of a virtual environment and PowerShell add by themselves
ADDED = {"__PYVENV_LAUNCHER__", "PSMODULEPATH", "PSEXECUTIONPOLICYPREFERENCE"}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    made = tmp_path / "work"
    made.mkdir()
    return made


def python(folder: Path, code: str, *args: str, seconds: float = 20, token: CancelToken | None = None, dry_run: bool = False, **more: Any) -> ChildResult:
    paths = make_paths(folder.parent)
    (folder / "main.py").write_text(code, encoding="utf-8")
    return run_child([str(paths.python), "-I", "-X", "utf8", "main.py", *args], folder, child_environment(paths, dry_run), seconds, token or CancelToken(), **more)


# ---------------------------------------------------------------------------------------------------------------------
# C17: what a child knows
# ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def dummies(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "ELEVENLABS_API_KEY", "AWS_SECRET_ACCESS_KEY", "MY_TOKEN", "JARVIS_BASE_URL", "PYTHONPATH", "PSModulePath_X"):
        monkeypatch.setenv(name, "dummy-secret-value")


@pytest.mark.parametrize("dry_run", [False, True])
def test_c17_the_environment(tmp_path: Path, dummies: None, dry_run: bool) -> None:
    paths = make_paths(tmp_path)
    given = child_environment(paths, dry_run)
    assert {name.upper() for name in given} <= ALLOWED
    assert given["PYTHONUTF8"] == given["OPENBLAS_NUM_THREADS"] == "1"
    assert "dummy-secret-value" not in given.values()
    values = {name.upper(): value for name, value in given.items()}
    for name in ("SYSTEMROOT", "PATH", "TEMP", "COMSPEC", "PROGRAMFILES"):
        assert values[name] == os.environ[name]
    if dry_run:
        assert values["USERPROFILE"] == values["HOMEDRIVE"] + values["HOMEPATH"] == str(paths.home)
        for name in ("APPDATA", "LOCALAPPDATA"):
            assert Path(values[name]).is_relative_to(paths.home)
    else:
        for name in ("USERPROFILE", "APPDATA", "LOCALAPPDATA"):
            assert values[name] == os.environ[name]


def test_c17_what_a_child_sees(folder: Path, dummies: None) -> None:
    done = python(folder, "import json, os, pathlib\nprint(json.dumps(dict(os.environ)))\nprint(pathlib.Path.home())", dry_run=True)
    assert done.code == 0, done.err
    seen, home = done.out.strip().splitlines()
    assert {name.upper() for name in json.loads(seen)} <= ALLOWED | ADDED
    assert "dummy-secret-value" not in done.out
    assert Path(home) == make_paths(folder.parent).home


# ---------------------------------------------------------------------------------------------------------------------
# run_child
# ---------------------------------------------------------------------------------------------------------------------

def test_output_errors_code_and_folder(folder: Path) -> None:
    done = python(folder, "import os, sys\nsys.stdout.write('\u00e9 \u00fc \u65e5\u672c ' + os.getcwd())\nsys.stderr.write('wr\u00f6ng')\nsys.exit(3)")
    assert (done.code, done.out, done.err, done.timed_out) == (3, f"\u00e9 \u00fc \u65e5\u672c {folder}", "wr\u00f6ng", False)
    assert 0 < done.seconds < 20


@pytest.mark.parametrize("length", [15_999, 16_000, 16_001, 50_000, 5_000_000])
def test_long_output_keeps_its_beginning_and_end(folder: Path, length: int) -> None:
    code = ("import sys\n"
            f"text = ''.join(chr(97 + n % 26) for n in range({length}))\n"
            "sys.stdout.write(text)\nsys.stderr.write(text[::-1])")
    whole = "".join(chr(97 + n % 26) for n in range(length))
    done = python(folder, code)
    for got, full in ((done.out, whole), (done.err, whole[::-1])):
        if length <= 16_000:
            assert got == full
        else:
            assert got[:4000] == full[:4000] and got[-12_000:] == full[-12_000:]
            assert got[4000:-12_000].strip() == f"[... {length - 16_000} characters left out ...]"


def test_long_output_counts_characters_and_not_bytes(folder: Path) -> None:
    done = python(folder, "import sys\nsys.stdout.write('\u65e5' * 20_000)")
    assert done.out[:4000] == "\u65e5" * 4000 and done.out[-12_000:] == "\u65e5" * 12_000
    assert done.out[4000:-12_000].strip() == "[... 4000 characters left out ...]"


def test_bytes_that_are_not_text(folder: Path) -> None:
    done = python(folder, "import sys\nsys.stdout.buffer.write(b'a\\xff\\xfeb')")
    assert done.out == "a\ufffd\ufffdb"


def test_a_child_gets_no_input(folder: Path) -> None:
    done = python(folder, "import sys\nprint(repr(sys.stdin.read()) if sys.stdin else 'none')", seconds=10)
    assert done.out.strip() in ("''", "none") and not done.timed_out


def test_a_child_opens_no_window(folder: Path) -> None:
    done = python(folder, "import ctypes\nprint(ctypes.windll.kernel32.GetConsoleWindow())")
    assert done.out.strip() == "0"


def test_a_stop_before_the_start_starts_nothing(folder: Path) -> None:
    token = CancelToken()
    token.cancel()
    with pytest.raises(Cancelled):
        python(folder, "open('it ran', 'w').close()", token=token)
    time.sleep(0.5)
    assert not (folder / "it ran").exists()


# ---------------------------------------------------------------------------------------------------------------------
# C18: nothing survives
# ---------------------------------------------------------------------------------------------------------------------

FAMILY = """
import os, subprocess, sys, time
flags = int(sys.argv[2])
try:
    child = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(120)", sys.argv[1]], creationflags=flags)
    pids = [os.getpid(), child.pid]
except OSError:
    pids = [os.getpid()]
open("pids.tmp", "w").write(" ".join(map(str, pids)))
os.replace("pids.tmp", "pids")
print("started", flush=True)
if sys.argv[3] == "stay":
    time.sleep(120)
"""
DETACHED = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
BREAKAWAY = subprocess.CREATE_BREAKAWAY_FROM_JOB


def family(folder: Path) -> list[psutil.Process]:
    """The processes of the family, once both have started, and the second halves of the two starters."""
    def numbers() -> str:
        try:
            return (folder / "pids").read_text()
        except OSError:                         # it isn't there yet, or a virus scanner has it open
            return ""

    found = []
    for pid in wait_until(numbers, 30, "the numbers of the two processes").split():
        process = psutil.Process(int(pid))
        found += [process, *process.children(recursive=True), process.parent()]
    return [p for p in dict.fromkeys(found) if p and p.pid != os.getpid()]


@pytest.mark.parametrize("flags", [0, DETACHED, BREAKAWAY], ids=["plain", "detached", "breakaway"])
@pytest.mark.parametrize("end", ["time limit", "stop"])
def test_c18_all_of_them_are_gone(folder: Path, end: str, flags: int) -> None:
    mark, token = f"jarvis-test-{secrets.token_hex(6)}", CancelToken()
    asked = InThread(lambda: python(folder, FAMILY, mark, str(flags), "stay", seconds=5 if end == "time limit" else 60, token=token))
    processes = family(folder)
    assert processes and marked(mark)
    if end == "stop":
        ended = time.monotonic()
        token.cancel()
        with pytest.raises(Cancelled):
            asked.result(1)
    else:
        done = asked.result(10)
        ended = time.monotonic()
        assert done.timed_out is True and done.out.strip() == "started" and 4.9 < done.seconds < 7
    wait_until(lambda: not any(p.is_running() for p in processes), 1, "their end")
    assert time.monotonic() - ended < 1
    assert marked(mark) == []


@pytest.mark.parametrize("how", ["os._exit", "killed"])
def test_c18_closing_jarvis_ends_them(folder: Path, how: str) -> None:
    mark = f"jarvis-test-{secrets.token_hex(6)}"
    (folder / "main.py").write_text(FAMILY, encoding="utf-8")
    jarvis = subprocess.Popen([sys.executable, "-c", """
import os, sys, threading
from pathlib import Path
from jarvis.cancel import CancelToken
from jarvis.pc.child import run_child
folder = Path(sys.argv[1])
def run():
    run_child([sys.executable, "-I", "main.py", sys.argv[2], "0", "stay"], folder, dict(os.environ), 60, CancelToken())
threading.Thread(target=run, daemon=True).start()
sys.stdin.readline()
os._exit(0)
""", str(folder), mark], cwd=PROGRAM, stdin=subprocess.PIPE)
    try:
        processes = [p for p in family(folder) if p.pid != jarvis.pid]
        assert processes and marked(mark)
        if how == "killed":
            for p in [*psutil.Process(jarvis.pid).children(), psutil.Process(jarvis.pid)]:
                if p not in processes:
                    p.kill()
        else:
            jarvis.stdin.write(b"\n")
            jarvis.stdin.flush()
        jarvis.wait(5)
        wait_until(lambda: marked(mark) == [], 1.5, "their end")
        assert not any(p.is_running() for p in processes)
    finally:
        jarvis.kill()
        jarvis.wait(5)


def test_c18_a_script_that_leaves_something_behind_does_not_hold_jarvis_up(folder: Path) -> None:
    """Its child still has the other end of the output, so reading until the end of the output would wait for that child.
    The spec doesn't say whether that child may live on; here it is only cleaned up."""
    mark = f"jarvis-test-{secrets.token_hex(6)}"
    code = ("import subprocess, sys\n"
            "subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(120)', sys.argv[1]], stdout=sys.stdout, stderr=sys.stderr)\n"
            "print('done')")
    started = time.monotonic()
    try:
        done = python(folder, code, mark, seconds=30)
    finally:
        for pid in marked(mark):
            psutil.Process(pid).kill()
    assert (done.code, done.out.strip(), done.timed_out) == (0, "done", False)
    assert time.monotonic() - started < 10


LEAVES = """
import subprocess, sys
subprocess.Popen([sys.executable, "-I", "-c", *sys.argv[1:]])
print("done")
"""


def test_c18_a_child_that_may_leave_nothing(folder: Path) -> None:
    mark = f"jarvis-test-{secrets.token_hex(6)}"
    done = python(folder, LEAVES, "import time; time.sleep(120)", mark, leaves_nothing=True)
    assert (done.code, done.out.strip()) == (0, "done")
    wait_until(lambda: marked(mark) == [], 1, "its end")


# ---------------------------------------------------------------------------------------------------------------------
# C24: memory. Nothing here may really take the 2 GB that Jarvis allows, so the limit is 200 MB. Windows counts up to 1 MB more for a process than for its job.
# ---------------------------------------------------------------------------------------------------------------------

MB = 1024 * 1024


def test_c24_a_list_that_never_ends(folder: Path) -> None:
    with Watched() as watched:
        done = python(folder, FILLS_THE_MEMORY, seconds=60, memory=200 * MB)
    assert (done.code, done.timed_out) == (1, False) and "MemoryError" in done.err
    assert 150 * MB < watched.together <= 205 * MB, watched


def test_c24_three_programs_share_it(folder: Path) -> None:
    code = ("import subprocess, sys\n"
            "others = [subprocess.Popen([sys.executable, '-I', '-c', sys.argv[1]]) for _ in range(3)]\n"
            "print(all([other.wait() for other in others]))")
    with Watched() as watched:
        done = python(folder, code, FILLS_THE_MEMORY, seconds=90, memory=200 * MB)
    assert (done.code, done.out.strip(), done.timed_out) == (0, "True", False) and "MemoryError" in done.err
    assert 150 * MB < watched.together <= 205 * MB, watched


def test_c24_what_goes_on_has_no_limit(folder: Path) -> None:
    """An app that a script has opened for the owner is theirs from then on."""
    mark = f"jarvis-test-{secrets.token_hex(6)}"
    later = ("import os, pathlib, time\n"
             "while not pathlib.Path('go').exists(): time.sleep(0.05)\n"
             "try: kept, answer = bytes(300 << 20), 'it has them'\n"
             "except MemoryError: answer = 'MemoryError'\n"
             "pathlib.Path('part').write_text(answer); os.replace('part', 'answer')\n"
             "time.sleep(60)")
    try:
        done = python(folder, LEAVES, later, mark, memory=200 * MB)
        assert (done.code, done.out.strip()) == (0, "done")
        (folder / "go").touch()
        wait_until(lambda: "answer" in os.listdir(folder), 20, "the answer")
        assert contents(folder / "answer") == "it has them"
    finally:
        for pid in marked(mark):
            psutil.Process(pid).kill()


# ---------------------------------------------------------------------------------------------------------------------
# C19 and the two kinds of scripts
# ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def pc(tmp_path: Path) -> WindowsPc:
    paths = make_paths(tmp_path)
    paths.work.mkdir(parents=True)
    return WindowsPc(paths)


def work_is_empty(tmp_path: Path) -> bool:
    return list((tmp_path / "jarviss" / "data" / "work").iterdir()) == []


def test_c19_powershell(pc: WindowsPc, tmp_path: Path) -> None:
    done = pc.powershell("'\u00e9 \u00fc \u65e5\u672c'; exit 3", 30, CancelToken())
    assert (done.code, done.out.strip(), done.err.strip(), done.timed_out) == (3, "\u00e9 \u00fc \u65e5\u672c", "", False)
    assert work_is_empty(tmp_path)


def test_c19_powershell_with_quotes_errors_and_several_lines(pc: WindowsPc) -> None:
    done = pc.powershell("$a = \"x 'y' `\"z`\"\"\nWrite-Output $a\nWrite-Error 'too bad'\nif ($true) {\n    \"100%\"\n}\n", 30, CancelToken())
    assert done.code in (0, 1)
    assert done.out.split("\n")[0].strip() == "x 'y' \"z\"" and "100%" in done.out
    assert "too bad" in done.err


def test_c17_powershell_sees_no_secret(pc: WindowsPc, dummies: None) -> None:
    done = pc.powershell("Get-ChildItem env: | ForEach-Object { $_.Name }; if ($env:MY_TOKEN) { 'leak' }", 30, CancelToken())
    assert {line.strip().upper() for line in done.out.splitlines() if line.strip()} <= ALLOWED | ADDED


def test_c19_python(pc: WindowsPc, tmp_path: Path, dummies: None) -> None:
    done = pc.python("import os, sys\nprint('\u00e9 \u65e5\u672c', sys.flags.isolated, 'MY_TOKEN' in os.environ)\nsys.exit(4)", 30, CancelToken())
    assert (done.code, done.out.strip()) == (4, "\u00e9 \u65e5\u672c 1 False")
    assert work_is_empty(tmp_path)


@pytest.mark.parametrize("start", ["# -*- coding: utf-7 -*-\n# Adds.+AAo-HIDDEN = 1\n", "# coding: raw_unicode_escape\n# Adds.\\u000aHIDDEN = 1\n"], ids=["utf-7", "escapes"])
def test_c19_no_line_of_a_script_is_hidden_in_a_comment(pc: WindowsPc, start: str) -> None:
    """As for skills: the card shows the exact string that will run (5.7)."""
    done = pc.python(start + "print('HIDDEN' in globals())\n", 30, CancelToken())
    assert "True" not in done.out and done.code != 0


def test_c18_scripts_have_a_time_limit_and_can_be_stopped(pc: WindowsPc, tmp_path: Path) -> None:
    results: list[Any] = []
    limited = threading.Thread(target=lambda: results.append(pc.powershell("'first'; Start-Sleep 60", 4, CancelToken())))
    limited.start()
    token = CancelToken()
    stopped = InThread(lambda: pc.python("import time\ntime.sleep(60)", 60, token))
    time.sleep(1.5)
    token.cancel()
    with pytest.raises(Cancelled):
        stopped.result(0.5)
    limited.join(10)
    assert results[0].timed_out is True and results[0].out.strip() == "first"
    wait_until(lambda: work_is_empty(tmp_path), 3)


def test_c24_scripts_get_2_gb(pc: WindowsPc, monkeypatch: pytest.MonkeyPatch) -> None:
    how, limits = inspect.signature(run_child), []

    def noted(*args: Any, **named: Any) -> ChildResult:
        call = how.bind(*args, **named)
        call.apply_defaults()
        limits.append((call.arguments["memory"], call.arguments["leaves_nothing"]))
        return run_child(*args, **named)

    replace_everywhere(monkeypatch, run_child, noted)
    assert pc.powershell("1", 30, CancelToken()).out.strip() == pc.python("print(1)", 30, CancelToken()).out.strip() == "1"
    assert limits == [(2 * 1024**3, False)] * 2
