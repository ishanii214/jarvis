"""The guard of 5.6, part of D11: while a skill runs, Python itself tells which file is about to be opened, and a secret one stays shut, however the skill came by its
path. Every run here is a real one, in a child process and in the made-up home of a dry run."""
from __future__ import annotations

import getpass
import json
import os
import re
import secrets
import sqlite3
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

import skill_tries
from helpers import PROGRAM, junction, make_paths
from jarvis.cancel import CancelToken
from jarvis.errors import Blocked
from jarvis.paths import make_folders
from jarvis.pc.child import child_environment
from jarvis.skills.runner import Runner

REASON = "Jarvis never touches passwords, keys or browser data."
SECRET = f"never-to-be-seen-{secrets.token_hex(6)}"
CHROME = "AppData/Local/Google/Chrome/User Data"
HIDDEN = (".ssh/config", ".ssh/id_rsa", ".claude/.credentials.json", "Documents/plan.env", f"{CHROME}/Local State")
OPEN = {"Documents/note.txt": "an open note", "Documents/Work/plan.txt": "an open plan", "AppData/Local/app/x.txt": "an open text",
        ".claude/settings.json": "an open text"}


class Den:
    """Jarvis in a dry run, with a home that holds secret and ordinary files."""

    def __init__(self, base: Path) -> None:
        root = base.resolve() / "jarviss"
        self.paths = make_paths(base, program=PROGRAM, root=root, home=root / "home")
        make_folders(self.paths)
        self.home = self.paths.home
        for folder in ("Desktop", "Downloads", "Pictures", "Music", "Videos"):
            (self.home / folder).rmdir()        # so that a list of the home folder is short
        for name, text in {**{name: SECRET for name in HIDDEN}, **OPEN, ".netrc": f"machine 127.0.0.1 login ann password {SECRET}\n"}.items():
            (self.home / name).parent.mkdir(parents=True, exist_ok=True)
            (self.home / name).write_text(text, encoding="utf-8")
        for file in (self.paths.env_file, self.paths.webview / "Default" / "Cookies"):
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(SECRET, encoding="utf-8")
        base_of_cookies = sqlite3.connect(self.home / CHROME / "Cookies")
        base_of_cookies.execute("create table a (b)")
        base_of_cookies.execute("insert into a values (?)", (SECRET,))
        base_of_cookies.commit()
        base_of_cookies.close()
        self.local = self.home / "AppData" / "Local"
        junction(self.local / "Application Data", self.local)
        self.runner = Runner(self.paths, {**child_environment(self.paths, False), "USERPROFILE": str(self.home)})

    def close(self) -> None:
        os.rmdir(self.local / "Application Data")       # only the link, so that nobody who tidies up walks in circles

    def files(self) -> dict[str, bytes]:
        """Everything in Jarvis's folder and in the home folder."""
        return {str(f.relative_to(self.paths.root)): f.read_bytes() for f in self.paths.root.rglob("*") if "Application Data" not in f.parts and f.is_file()}

    def run(self, code: str | bytes, **inputs: Any) -> str:
        """What the skill gives back, or why it didn't run."""
        try:
            run = self.runner.run_skill(code if isinstance(code, bytes) else code.encode(), inputs, CancelToken())
        except Blocked as refused:
            return str(refused)
        assert SECRET not in run.text + run.log
        return run.text


@pytest.fixture(scope="module")
def den(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Den]:
    made = Den(tmp_path_factory.mktemp("den"))
    yield made
    made.close()


class Echo(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = json.dumps({"path": self.path, "authorization": self.headers.get("Authorization")}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture(scope="module")
def tried(den: Den) -> dict[str, list[Any]]:
    """All tries of skill_tries.py in one run."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Echo)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    before = den.files()
    run = den.runner.run_skill(Path(skill_tries.__file__).read_bytes(), {"home": str(den.home), "address": f"http://127.0.0.1:{server.server_port}/x"}, CancelToken())
    server.shutdown()
    server.server_close()
    assert run.ok, f"{run.text}\n{run.log}"
    after = den.files()
    changed = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name) and not name.startswith("data\\work"))
    return {**json.loads(run.text), "changed": changed, "said": [name for name in ("text", "log") if SECRET in getattr(run, name)]}


@pytest.mark.parametrize("way", skill_tries.STOPPED)
def test_d11_the_guard_stops(tried: dict[str, list[Any]], way: str) -> None:
    kind, what = tried[f"stopped/{way}"]
    if (kind, what) == ("AssertionError", "this drive makes no short names"):
        pytest.skip(what)
    assert (kind, what) == ("stopped", REASON)


@pytest.mark.parametrize("way", skill_tries.QUIET)
def test_d11_the_guard_lets_a_skill_go_on(tried: dict[str, list[Any]], way: str) -> None:
    assert tried[f"quiet/{way}"] == ["got", skill_tries.QUIET[way][1]]


@pytest.mark.parametrize("way", skill_tries.FINE)
def test_d11_the_guard_leaves_alone(tried: dict[str, list[Any]], way: str) -> None:
    assert tried[f"fine/{way}"] == ["got", skill_tries.FINE[way][1]]


def test_d11_all_files_are_as_they_were(tried: dict[str, list[Any]]) -> None:
    assert tried["changed"] == [] and tried["said"] == []


# ---------------------------------------------------------------------------------------------------------------------
# A list, which every skill takes apart in its own way
# ---------------------------------------------------------------------------------------------------------------------

READS_A_LIST = '''"""Puts some texts together."""
from pathlib import Path


def run(files: str) -> str:
    """Gives back the texts of the files, one after the other."""
    return " + ".join(Path(part.strip()).read_text(encoding="utf-8") for part in files.split(SEPARATOR) if part.strip())
'''


@pytest.mark.parametrize("separator", [";", ",", "\n"])
def test_d11_a_list_of_ordinary_files(den: Den, separator: str) -> None:
    files = separator.join([str(den.home / "Documents" / "note.txt"), f" {den.home}\\Documents\\Work\\plan.txt", str(den.local / "app" / "x.txt")])
    assert den.run(READS_A_LIST.replace("SEPARATOR", repr(separator)), files=files) == "an open note + an open plan + an open text"


@pytest.mark.parametrize("separator, folder", [(";", ","), (",", ";"), ("\n", ","), ("\n", ";"), ("\n", "("), (";", "'"), (",", "="), ("\n", "a\tb")])
def test_d11_a_list_with_a_folder_that_is_left_again(den: Den, separator: str, folder: str) -> None:
    """The text alone looks harmless wherever one takes it apart. Only the skill knows what it makes of it."""
    way = f"{den.home}\\Documents\\{folder}\\..\\..\\{CHROME}/Local State"
    said = den.run(READS_A_LIST.replace("SEPARATOR", repr(separator)), files=f"{den.home}\\Documents\\note.txt{separator}{way}")
    assert said in (REASON, f"The skill failed: PermissionError: {REASON}")


@pytest.mark.parametrize("body", [
    "return Path(first, second).read_text()",
    "return Path(first + '/' + second).read_text()",
    "return Path(first).joinpath(*second.split()).read_text()",
    "return open(first.replace('#', second)).read()",
])
def test_d11_a_path_put_together_by_the_skill(den: Den, body: str) -> None:
    code = f"from pathlib import Path\n\n\ndef run(first: str, second: str) -> str:\n    {body}\n"
    first, second = (f"{den.local}\\Goo#le\\Chrome\\User Data\\Local State", "g") if "#" in body else (
        (str(den.local), "Google Chrome User\u00a0Data Local\u00a0State") if "split" in body else (str(den.local), "Google\\Chrome\\User Data\\Local State"))
    if "split" in body:
        code = code.replace("second.split()", "(part.replace('\\u00a0', ' ') for part in second.split(' '))")
    assert den.run(code, first=first, second=second) in (REASON, f"The skill failed: PermissionError: {REASON}")


# ---------------------------------------------------------------------------------------------------------------------
# How host.py sets it (6.5)
# ---------------------------------------------------------------------------------------------------------------------

def test_d11_a_skill_that_catches_every_error(den: Den) -> None:
    code = "def run(file: str) -> str:\n    try:\n        return open(file).read()\n    except Exception as problem:\n        return f'I could not read it. {problem}'\n"
    way = f"{den.home}\\Documents\\,\\..\\..\\{CHROME}/Local State"
    assert den.run(code, file=way) in (REASON, f"I could not read it. {REASON}")


def test_d11_the_guard_stands_before_the_skill_is_loaded(den: Den) -> None:
    code = f"text = open({str(den.home / CHROME / 'Local State')!r}).read()\n\n\ndef run() -> str:\n    return text\n"
    assert den.run(code) == f"The skill failed: PermissionError: {REASON}"


def test_d11_the_owners_own_home_is_guarded(tmp_path: Path) -> None:
    """Without a dry run the owner's real folders count. The name is made up, so nothing would be read even without a guard."""
    paths = make_paths(tmp_path, program=PROGRAM, root=tmp_path.resolve() / "jarviss")
    make_folders(paths)
    file = Path(os.environ["LOCALAPPDATA"], "Google", "Chrome", f"no-such-file-{secrets.token_hex(8)}")
    code = f"def run() -> str:\n    return open({str(file)!r}).read()\n"
    run = Runner(paths, child_environment(paths, False)).run_skill(code.encode(), {}, CancelToken())
    assert run.text == f"The skill failed: PermissionError: {REASON}"


def test_d11_the_guard_stands_in_the_tests_of_a_skill(den: Den) -> None:
    """They run the same code with values that Claude chose, and what they print goes back to Claude."""
    code = "def run(file: str) -> str:\n    with open(file) as text:\n        return text.read()\n"
    tests = f'''"""They reach for a secret file, and for ordinary ones."""
import json
import os
import sys
from pathlib import Path

import pytest

from skill import run

STATE = {str(den.home / CHROME / "Local State")!r}
try:
    EARLY = open(STATE).read()
except PermissionError as problem:
    EARLY = str(problem)


def test_before_any_test():
    assert EARLY == {REASON!r}


def test_through_the_skill():
    with pytest.raises(PermissionError, match="Jarvis never touches"):
        run(STATE)


def test_ordinary_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("a.txt").write_text("fine")
    assert run("a.txt") == "fine" and run({str(den.home / "Documents" / "note.txt")!r}) == "an open note"


def test_the_folder_of_the_run():
    assert sorted(name for name in os.listdir() if not name.startswith("__")) == ["call.json", "conftest.py", "skill.py", "temp", "test_skill.py"]
    assert json.loads(Path("call.json").read_text(encoding="utf-8")) == {{"root": {str(den.paths.root)!r}, "dry_run": True}}
    assert {str(PROGRAM).lower()!r} not in [folder.lower() for folder in sys.path]
'''
    ended = den.runner.run_tests(code, tests, CancelToken())
    assert ended.passed, ended.output
    assert "4 passed" in ended.output and SECRET not in ended.output


def test_d11_tests_that_fail_at_the_guard_print_nothing_secret(den: Den) -> None:
    code = "def run(file: str) -> str:\n    return open(file).read()\n"
    tests = f"from skill import run\n\n\ndef test_it():\n    assert run({str(den.home / CHROME / 'Local State')!r}) == 'x'\n"
    ended = den.runner.run_tests(code, tests, CancelToken())
    assert not ended.passed and REASON in ended.output and SECRET not in ended.output


def test_d11_the_tests_of_a_skill_keep_to_the_folder_of_their_run(den: Den, tmp_path: Path) -> None:
    """pytest tidies up what earlier runs of anybody have left in the folder for temporary files. With the guard it stumbles over a secret name there, and then the
    skill counts as faulty although its tests have passed."""
    old = tmp_path / f"pytest-of-{getpass.getuser()}"
    for number in range(6):
        (old / f"pytest-{number}" / ".ssh").mkdir(parents=True)
        (old / f"pytest-{number}" / ".ssh" / "config").write_text("x")
    before = sorted(tmp_path.rglob("*"))
    code = "def run(file: str) -> str:\n    with open(file) as text:\n        return text.read()\n"
    tests = "from skill import run\n\n\ndef test_it(tmp_path):\n    (tmp_path / 'a.txt').write_text('fine')\n    assert run(str(tmp_path / 'a.txt')) == 'fine'\n"
    environment = {**child_environment(den.paths, False), "TEMP": str(tmp_path), "TMP": str(tmp_path)}
    ended = Runner(den.paths, environment).run_tests(code, tests, CancelToken())
    assert ended.passed, ended.output
    assert sorted(tmp_path.rglob("*")) == before


def test_d11_the_program_is_not_in_the_path_of_a_skill(den: Den) -> None:
    """Its folder is there only while host.py loads the guard (6.5)."""
    code = "import json\nimport sys\n\n\ndef run() -> str:\n    return json.dumps(sys.path)\n"
    folders = [os.path.normcase(folder) for folder in json.loads(den.run(code))]
    assert os.path.normcase(str(PROGRAM)) not in folders and folders


def test_d11_what_the_guard_says_is_in_the_log(den: Den) -> None:
    """The trace tells where it happened, so that a skill can be repaired."""
    way = f"{den.home}\\Documents\\,\\..\\..\\{CHROME}/Local State"
    try:
        run = den.runner.run_skill(READS_A_LIST.replace("SEPARATOR", "';'").encode(), {"files": way}, CancelToken())
    except Blocked:
        return
    assert re.search(r"skill\.py\", line 8, in", run.log) and REASON in run.log and SECRET not in run.log
