"""The limits of limits.py hold what a test does wrong, so that no run can take the owner's PC with it again."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import psutil
import pytest

import limits
from helpers import PROGRAM, wait_until

GROWS = '''
def grows():
    taken = []
    while len(taken) < 60:
        taken.append(bytearray(20 * 1024 * 1024))
        time.sleep({pause})
'''


def trial(folder: Path, body: str) -> tuple[int, str]:
    """Runs one test in a pytest of its own, with the settings and the conftest of this project, but under limits of 500 and 900 MB. This run is held, too, and
    what the other one takes counts here as well."""
    file = folder / "test_trial.py"
    file.write_text("import subprocess, sys, threading, time\nimport pytest\n" + body, encoding="utf-8")
    ran = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "conftest", "-c", str(PROGRAM / "pytest.ini"), str(file)], cwd=folder, capture_output=True, text=True,
                         env={**os.environ, "PYTHONPATH": str(PROGRAM / "tests"), "PYTHONDONTWRITEBYTECODE": "1", "SMALLER_LIMITS": "500 900"}, timeout=120)
    return ran.returncode, ran.stdout + ran.stderr


def test_every_run_is_held() -> None:
    assert psutil.Process().nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS
    one, together = limits.peaks()
    assert 0 < one < 2560 and one <= together < 4096
    seen = subprocess.run([sys.executable, "-c", "import psutil; print(psutil.Process().nice())"], capture_output=True, text=True).stdout
    assert int(seen) == psutil.BELOW_NORMAL_PRIORITY_CLASS


def test_a_test_that_grows(tmp_path: Path) -> None:
    code, output = trial(tmp_path, GROWS.format(pause=0.3) + "def test_grows(): grows()\n")
    assert code == 3 and "test_grows has brought this run to" in output and "That is too much." in output
    assert "test_trial.py" in output.split("That is too much.")[1], "it doesn't say where"


def test_a_test_that_grows_faster_than_anybody_looks(tmp_path: Path) -> None:
    code, output = trial(tmp_path, GROWS.format(pause=0) + '''
def test_grows():
    with pytest.raises(MemoryError):
        grows()
''')
    assert code in (0, 3) and ("1 passed" in output or "That is too much." in output)


def test_a_test_whose_programs_grow(tmp_path: Path) -> None:
    code, output = trial(tmp_path, '''
def test_starts_three():
    grow = "import time; taken = [bytearray(1024 * 1024) for _ in range(299)]; time.sleep(60)"
    for each in [subprocess.Popen([sys.executable, "-c", grow]) for _ in range(3)]:
        each.wait()
''')
    assert code == 3 and "test_starts_three has brought this run to" in output
    theirs = lambda p: p.info["name"] == "python.exe" and "range(299)" in " ".join(p.info["cmdline"] or [])
    wait_until(lambda: not [p for p in psutil.process_iter(["name", "cmdline"]) if theirs(p)], 5, "the end of what it had started")


@pytest.mark.parametrize("where", ["the test", "what follows it"])
def test_a_test_that_never_ends(tmp_path: Path, where: str) -> None:
    code, output = trial(tmp_path, f'''
def wait_for_ever():
    lock = threading.Lock()
    lock.acquire()
    lock.acquire()

@pytest.fixture
def slow_to_leave():
    yield
    wait_for_ever()

@pytest.mark.minutes(0.05)
def test_waits({"" if where == "the test" else "slow_to_leave"}):
    {"wait_for_ever()" if where == "the test" else "assert False"}
''')
    assert code == 1 and "Timeout (0:00:03)!" in output and "in wait_for_ever" in output, output
