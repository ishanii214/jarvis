"""A18, the installed packages in one file for a faster start (2.5). First the file by itself, with two made-up packages in a Python of their own, so that packages can
change without touching Jarvis's. Then the real program with its window hidden, which is the only one that ever makes such a file."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psutil
import pytest

from fake_claude import FakeClaude
from helpers import PROGRAM, command_line, faults, hold, leaks, contents, wait_until
from program import HOME, PACK, PYTHON, Console, Program

pytestmark = pytest.mark.window

SCRIPT = PROGRAM / "jarvis" / "packed.py"
NO_VOICE = "faster_whisper,piper,openwakeword"
NO_EARS = "load-whisper load-vad load-wake"        # what then stands in the log
HEAD = f"""
import importlib.util, json, sys
from importlib.machinery import PathFinder
from pathlib import Path
spec = importlib.util.spec_from_file_location("packed", {str(SCRIPT)!r})
packed = sys.modules["packed"] = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packed)
before = list(sys.meta_path)
"""


def output(python: Path, code: str, *arguments: object) -> str:
    done = subprocess.run([str(python), "-I", "-B", "-X", "utf8", "-c", code, *map(str, arguments)], capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


# ---------------------------------------------------------------------------------------------------------------------
# The file by itself
# ---------------------------------------------------------------------------------------------------------------------

FILES = {
    "apple/__init__.py": '"""About apples."""\nfrom importlib.metadata import version\nfrom apple import core\n__version__ = version("apple")\nVALUE = "as packed"\n\n\n'
                         'def __getattr__(name):\n    if name == "late":\n        from apple.sub import late\n        return late\n    raise AttributeError(name)\n',
    "apple/core.py": 'import apple.sub.deep\nVALUE = "as packed"\n\n\ndef fail():\n    raise ValueError("on purpose")      # ä 日本\n',
    "apple/sub/__init__.py": 'VALUE = "as packed"\n',
    "apple/sub/deep.py": 'from .. import core as above\nVALUE = "as packed"\n',
    "apple/sub/late.py": 'VALUE = "as packed"\n',
    "apple/data.txt": "seeds",
    "pear.py": 'VALUE = "as packed"\n',
    "apple-1.0.dist-info/METADATA": "Metadata-Version: 2.1\nName: apple\nVersion: 1.0\n",
    "pear-2.0.dist-info/METADATA": "Metadata-Version: 2.1\nName: pear\nVersion: 2.0\n",
}
INSTALLED = 1_790_000_000         # when the two packages were installed, in seconds
MODULES = ("apple", "apple.core", "apple.sub", "apple.sub.deep", "apple.sub.late", "pear")


class Small:
    """The two packages, and a pack that holds them."""

    def __init__(self, folder: Path) -> None:
        subprocess.run([str(PYTHON), "-m", "venv", "--without-pip", str(folder / "python")], check=True, timeout=60)
        self.python = folder / "python" / "Scripts" / "python.exe"
        self.packages = folder / "python" / "Lib" / "site-packages"
        self.write_the_files()
        self.pack, lines = folder / "modules.pack", folder / "lines.txt"
        loaded = output(self.python, f"{HEAD}\nimport {', '.join(MODULES)}\nprint('\\n'.join(packed.loaded_modules()))")
        lines.write_text(loaded, encoding="utf-8")
        subprocess.run([str(self.python), "-I", "-X", "utf8", str(SCRIPT), str(self.pack), str(lines)], check=True, timeout=60)
        assert [f.name for f in folder.iterdir() if "modules" in f.name] == ["modules.pack"]
        self.whole = self.pack.read_bytes()

    def write_the_files(self) -> None:
        for name, text in FILES.items():
            (self.packages / name).parent.mkdir(parents=True, exist_ok=True)
            (self.packages / name).write_text(text, encoding="utf-8", newline="\n")
        for folder in self.packages.glob("*.dist-info"):
            os.utime(folder, (INSTALLED, INSTALLED))

    def renew(self) -> None:
        """Puts everything back as it was when the pack was made."""
        for folder in self.packages.glob("*.dist-info"):
            shutil.rmtree(folder)
        self.write_the_files()
        if self.pack.is_dir():
            self.pack.rmdir()
        self.pack.write_bytes(self.whole)

    def change_the_files(self) -> None:
        """From now on it shows whether a module came from the pack or from the disk."""
        for name in FILES:
            if name.endswith(".py"):
                file = self.packages / name
                file.write_text(file.read_text(encoding="utf-8").replace("as packed", "from disk"), encoding="utf-8", newline="\n")
                # Python takes a file for unchanged that has the same size and was written within the same second.
                os.utime(file, (INSTALLED, INSTALLED))

    def values(self, code: str = "") -> list[Any]:
        """Whether the pack is used, and the values of the modules."""
        return json.loads(output(self.python, f"{code}\n{HEAD}\npack = packed.use_pack(Path(sys.argv[1]))\nimport {', '.join(MODULES)}\n"
                                              f"print(json.dumps([pack is not None, sys.meta_path == before, [sys.modules[n].VALUE for n in {MODULES!r}]]))", self.pack))


USED = [True, False, ["as packed"] * len(MODULES)]
AS_USUAL = [False, True, ["from disk"] * len(MODULES)]


@pytest.fixture(scope="module")
def made_once(tmp_path_factory: pytest.TempPathFactory) -> Small:
    return Small(tmp_path_factory.mktemp("small"))


@pytest.fixture
def small(made_once: Small) -> Small:
    made_once.renew()
    return made_once


def test_a18_modules_from_the_pack_look_like_any_others(small: Small) -> None:
    """Their files, packages, versions, sources, traces and data."""
    code = f"""{HEAD}
pack = packed.use_pack(Path(sys.argv[1]))
import {', '.join(MODULES)}
import importlib.resources, inspect, pkgutil, traceback
facts = {{}}
for name in {MODULES!r}:
    m = sys.modules[name]
    facts[name] = [m.__name__, m.__file__, list(getattr(m, "__path__", [])), m.__package__, m.__doc__, m.__cached__, m.__spec__.name, m.__spec__.origin, m.__spec__.parent,
                   m.__spec__.has_location, list(m.__spec__.submodule_search_locations or []), m.VALUE, inspect.getsource(m), m.__loader__ is m.__spec__.loader]
try:
    apple.core.fail()
except ValueError:
    trace = traceback.format_exc()
print(json.dumps([pack is not None, facts, trace, apple.__version__, importlib.resources.files("apple").joinpath("data.txt").read_text(), pkgutil.get_data("apple", "data.txt").decode(),
                  sorted(m.name for m in pkgutil.walk_packages(apple.__path__, "apple.")), apple.late.VALUE, importlib.reload(pear).VALUE, apple.sub.deep.above is apple.core]))"""
    packed, usual = (json.loads(output(small.python, code, file)) for file in (small.pack, small.pack.with_name("none")))
    assert (packed[0], usual[0]) == (True, False)
    assert packed[1:] == usual[1:]


def test_a18_the_pack_is_asked_right_before_the_disk(small: Small) -> None:
    small.change_the_files()
    assert small.values() == USED
    found = output(small.python, f"{HEAD}\npacked.use_pack(Path(sys.argv[1]))\nat = sys.meta_path.index(PathFinder)\nprint(sys.meta_path[:at - 1] + sys.meta_path[at:] == before)", small.pack)
    assert found == "True"


def test_a18_after_forget_everything_comes_from_the_disk(small: Small) -> None:
    small.change_the_files()
    code = f"{HEAD}\npack = packed.use_pack(Path(sys.argv[1]))\nimport apple\npack.forget()\nimport pear\nprint(apple.VALUE, apple.core.VALUE, apple.late.VALUE, pear.VALUE, sep='|')"
    assert output(small.python, code, small.pack) == "as packed|as packed|from disk|from disk"


def flip(whole: bytes, at: int) -> bytes:
    at %= len(whole)
    return whole[:at] + bytes([whole[at] ^ 1]) + whole[at + 1:]


@pytest.mark.parametrize("harm", [
    lambda whole: b"", lambda whole: whole[:1], lambda whole: whole[:32], lambda whole: whole[:36], lambda whole: whole[:40], lambda whole: whole[: len(whole) // 2],
    lambda whole: whole[:-1], lambda whole: flip(whole, 0), lambda whole: flip(whole, 31), lambda whole: flip(whole, 33), lambda whole: flip(whole, 40),
    lambda whole: flip(whole, len(whole) // 2), lambda whole: flip(whole, -1), lambda whole: whole + b"\0", lambda whole: whole + whole, lambda whole: whole[36:],
    lambda whole: bytes(len(whole)), lambda whole: whole[:36] + bytes(len(whole) - 36), lambda whole: b"This is a text.\r\n" * 99,
], ids=["empty", "1 byte", "32 bytes", "36 bytes", "40 bytes", "half", "last byte missing", "first byte", "byte 31", "byte 33", "byte 40", "middle byte", "last byte", "one byte more", "twice",
        "beginning missing", "zeros", "zeros after the beginning", "a text"])
def test_a18_a_damaged_pack_is_ignored(small: Small, harm: Callable[[bytes], bytes]) -> None:
    small.change_the_files()
    small.pack.write_bytes(harm(small.pack.read_bytes()))
    assert small.values() == AS_USUAL


def test_a18_a_pack_that_cannot_be_opened_is_ignored(small: Small) -> None:
    small.change_the_files()
    let_go = hold(small.pack)
    assert small.values() == AS_USUAL
    let_go()
    assert small.values() == USED
    small.pack.unlink()
    assert small.values() == AS_USUAL
    small.pack.mkdir()
    assert small.values() == AS_USUAL


def test_a18_a_pack_for_other_packages_is_ignored(small: Small) -> None:
    """Every way in which pip leaves the folders after it has installed, updated or removed something."""
    small.change_the_files()
    apple, pear = small.packages / "apple-1.0.dist-info", small.packages / "pear-2.0.dist-info"
    os.utime(apple, (INSTALLED, INSTALLED + 1))
    assert small.values() == AS_USUAL, "the same version, installed again"
    os.utime(apple, (INSTALLED, INSTALLED))
    assert small.values() == USED
    newer = pear.rename(small.packages / "pear-2.1.dist-info")
    assert small.values() == AS_USUAL, "another version"
    newer.rename(pear)
    assert small.values() == USED
    fig = small.packages / "fig-1.0.dist-info"
    fig.mkdir()
    assert small.values() == AS_USUAL, "one more"
    fig.rmdir()
    away = pear.rename(small.packages.parent / pear.name)
    assert small.values() == AS_USUAL, "one less"
    away.rename(pear)
    assert small.values() == USED


def test_a18_a_pack_for_another_python_is_ignored(small: Small) -> None:
    small.change_the_files()
    newer = ("import collections, sys\nsys.version, sys.hexversion = sys.version.replace('3.13.', '3.13.9', 1), sys.hexversion + 0x100\n"
             "sys.version_info = collections.namedtuple('Version', 'major minor micro releaselevel serial')(3, 13, 99, 'final', 0)")
    assert small.values(newer) == AS_USUAL


def test_a18_nothing_of_jarvis_goes_into_the_pack() -> None:
    """An update of Jarvis changes no package, so its old modules would stay in use."""
    code = f"import sys\nsys.path.insert(0, {str(PROGRAM)!r})\nimport json, psutil\nfrom jarvis import errors, packed, paths\nprint('\\n'.join(packed.loaded_modules()))"
    lines = output(PYTHON, code).lower().splitlines()
    assert any("psutil" in line for line in lines) and any("json" in line for line in lines)
    assert [line for line in lines if "jarvis" in line.replace(str(PROGRAM).lower(), "").replace(str(HOME).lower(), "")] == [] and not any("__main__" in line for line in lines)


# ---------------------------------------------------------------------------------------------------------------------
# The real program
# ---------------------------------------------------------------------------------------------------------------------

LOADED = "loaded.json"
CLAUDE = ".venv\\lib\\site-packages\\anthropic\\"


def hello(p: Program, words: str = "Hello there") -> float:
    """One message and its answer. Gives back how long after the start the answer was there."""
    p.ready()
    p.send(f"say {words}")
    p.page.wait("words => document.getElementById('log').innerText.split(words).length === 3", words, seconds=240)     # once from the owner, once from Jarvis
    return time.monotonic() - p.began


def voice_is_settled(p: Program) -> None:
    p.page.wait("!document.getElementById('mic').innerText.toLowerCase().includes('loading')", seconds=240)


def what_is_loaded(base: Path) -> dict[str, Any]:
    file = base / LOADED
    file.unlink(missing_ok=True)
    (base / f"{LOADED}.now").touch()
    wait_until(file.exists, 30, "the list of what is loaded")
    return json.loads(contents(file))


def from_disk(loaded: dict[str, Any], start: str = CLAUDE) -> int:
    return sum(name.startswith(start) for name in loaded["opened"])


def fits(file: Path) -> bool:
    return output(PYTHON, f"{HEAD}\nprint(packed.use_pack(Path(sys.argv[1])) is not None)", file) == "True"


def makers(p: Program) -> list[psutil.Process]:
    """The processes that are making a pack."""
    return [c for c in p.processes() if "packed.py" in command_line(c)]


def written(folder: Path) -> int | None:
    """When the pack in a folder was written. This doesn't open it, because Windows doesn't replace a file that somebody has open."""
    return next((entry.stat().st_mtime_ns for entry in os.scandir(folder) if entry.name == "modules.pack"), None)


def new_pack(p: Program, old: int | None = None) -> set[int]:
    """Waits until the pack is there, or another one than that of a certain time. Gives back the priorities with which it was read together."""
    file, priorities = p.root / "data" / "modules.pack", set()
    until = time.monotonic() + 600
    while written(file.parent) == old:
        for maker in makers(p):
            try:
                priorities.add(int(maker.ionice()))
            except psutil.Error:
                pass
        assert time.monotonic() < until and p.process.poll() is None, p.logs()[-1500:]
        time.sleep(0.05)
    wait_until(lambda: not makers(p), 20, "the end of the process that made the pack")
    assert not file.with_name("modules.pack.new").exists()
    return priorities


def ended_well(p: Program) -> None:
    code, seconds = p.close()
    assert code == 0 and seconds < 5
    assert p.left() == []


class First:
    """What the first start on this PC did, when there was no pack yet."""

    def __init__(self, base: Path) -> None:
        self.base = base
        with FakeClaude() as fake:
            p = Program(base, fake, pack=False, JARVIS_DRY_RUN=None, TRIAL_LOADED=str(base / LOADED))
            try:
                self.answered = hello(p)
                voice_is_settled(p)
                self.priorities = new_pack(p)
                self.loaded = what_is_loaded(base)
                self.notices = p.page.run("document.getElementById('notices').innerText.trim()")
                ended_well(p)
            finally:
                p.end()
            self.logs = p.logs()
            assert leaks(self.logs, fake) == [] and faults(self.logs) == [] and fake.violations == []
        self.file = p.root / "data" / "modules.pack"
        self.pack = self.file.read_bytes()


@pytest.fixture(scope="module")
def first(tmp_path_factory: pytest.TempPathFactory) -> Iterator[First]:
    done = First(tmp_path_factory.mktemp("first"))
    yield done
    PACK.parent.mkdir(exist_ok=True)                                 # for the trial runs of the other checks, see program.lend_pack
    new = PACK.with_name(f"{PACK.name}-{os.getpid()}")
    new.write_bytes(done.pack)
    os.replace(new, PACK)


def test_a18_the_first_start_makes_a_pack(first: First) -> None:
    assert from_disk(first.loaded) > 1000
    assert fits(first.file) and first.notices == ""
    assert psutil.IOPRIO_VERYLOW in first.priorities, "the owner is using the PC at this moment"


def test_numpy_reserves_no_memory_for_threads(first: First) -> None:
    """The third step of the start in 2.5. NumPy looks at this only while it is loaded."""
    assert first.loaded["threads"] == ["1"]


def test_a18_the_next_start_uses_it_and_one_without_makes_another(first: First, fake: FakeClaude) -> None:
    changed = first.file.stat().st_mtime_ns
    p = Program(first.base, fake, JARVIS_DRY_RUN=None, TRIAL_LOADED=str(first.base / LOADED))
    try:
        answered = hello(p)
        voice_is_settled(p)
        loaded = what_is_loaded(first.base)
        print(f"answered {first.answered:.1f} s after the first start and {answered:.1f} s after the second")
        assert from_disk(loaded) < 20 and loaded["threads"] == ["1"]
        usual, packed = first.loaded["modules"], loaded["modules"]
        assert {name: facts for name, facts in packed.items() if name in usual and facts != usual[name]} == {}
        assert [name for name in usual if name not in packed and name.startswith("anthropic")] == []
        own = [facts["file"] for name, facts in packed.items() if name.startswith("jarvis.") and facts["file"]]
        assert len(own) > 30 and from_disk(loaded, "jarvis\\") >= len(own)
        time.sleep(3)
        assert makers(p) == [] and first.file.stat().st_mtime_ns == changed
        ended_well(p)
    finally:
        p.end()
    first.file.unlink()
    p = Program(first.base, fake, pack=False, JARVIS_DRY_RUN=None, TRIAL_WITHOUT=NO_VOICE)
    try:
        hello(p)
        new_pack(p)
        assert fits(first.file)
        ended_well(p)
    finally:
        p.end()


def placed(base: Path, pack: bytes) -> Path:
    file = base / "root" / "data" / "modules.pack"
    file.parent.mkdir(parents=True)
    file.write_bytes(pack)
    return file


@pytest.mark.parametrize("how", ["cut short", "one byte changed", "of other packages"])
def test_a18_a_good_one_takes_the_place_of_a_harmed_one(first: First, made_once: Small, program: Callable[..., Program], tmp_path: Path, how: str) -> None:
    bad = {"cut short": first.pack[:-1000], "one byte changed": flip(first.pack, len(first.pack) // 2), "of other packages": made_once.whole}[how]
    file = placed(tmp_path / "one", bad)
    then = written(file.parent)
    p = program(pack=False, may_fail=NO_EARS, JARVIS_DRY_RUN=None, TRIAL_WITHOUT=NO_VOICE, TRIAL_LOADED=str(tmp_path / "one" / LOADED))
    hello(p)
    assert from_disk(what_is_loaded(tmp_path / "one")) > 1000
    new_pack(p, then)
    assert fits(file)
    assert "pack" not in p.page.run("document.body.innerText").lower()
    ended_well(p)


@pytest.mark.parametrize("bad", [b"", b"damaged"], ids=["none there", "a damaged one"])
def test_a18_a_dry_run_makes_none(program: Callable[..., Program], tmp_path: Path, bad: bytes) -> None:
    folder = tmp_path / "one" / "root" / "data"
    if bad:
        placed(tmp_path / "one", bad)
    p = program(pack=False, may_fail=NO_EARS, TRIAL_WITHOUT=NO_VOICE)
    hello(p)
    voice_is_settled(p)
    until = time.monotonic() + 4
    while time.monotonic() < until:
        assert makers(p) == []
        time.sleep(0.1)
    ended_well(p)
    assert {f.name: f.read_bytes() for f in folder.glob("modules*")} == ({"modules.pack": bad} if bad else {})


def test_a18_closing_the_window_while_the_pack_is_made(program: Callable[..., Program], tmp_path: Path) -> None:
    options: dict[str, Any] = {"pack": False, "may_fail": NO_EARS, "JARVIS_DRY_RUN": None, "TRIAL_WITHOUT": NO_VOICE}
    file = tmp_path / "one" / "root" / "data" / "modules.pack"
    p = program(**options)
    hello(p)
    wait_until(lambda: makers(p), 60, "the process that makes the pack")
    ended_well(p)
    assert not file.exists()
    file.with_name("modules.pack.new").write_bytes(b"what a power cut leaves behind")
    p = program(**options)
    hello(p)
    new_pack(p)
    assert fits(file)
    ended_well(p)


def test_a18_a_pack_that_cannot_be_written(program: Callable[..., Program], tmp_path: Path) -> None:
    """It is only logged. The owner can't do anything about it, and Jarvis works without."""
    (tmp_path / "one" / "root" / "data" / "modules.pack" / "in the way").mkdir(parents=True)
    p = program(pack=False, may_fail=f"{NO_EARS} make-pack", JARVIS_DRY_RUN=None, TRIAL_WITHOUT=NO_VOICE)
    hello(p)
    wait_until(lambda: makers(p), 60, "the process that makes the pack")
    wait_until(lambda: not makers(p), 300, "its end")
    hello(p, "Still here")
    assert "pack" in p.logs()
    assert "pack" not in p.page.run("document.body.innerText").lower()
    ended_well(p)


def test_a18_the_console_makes_none(tmp_path: Path, fake: FakeClaude) -> None:
    """Only a window makes one (2.5)."""
    root = tmp_path / "root"
    root.mkdir()
    (root / ".env").write_text(f"ANTHROPIC_API_KEY={fake.key}\n")
    c = Console(root, fake, pack=False, JARVIS_DRY_RUN=None)
    try:
        at = c.first_prompt()
        c.write("say Hello there")
        c.until("You: ", 120, after=at)
        until = time.monotonic() + 4
        while time.monotonic() < until:
            assert not [p for p in psutil.Process(c.process.pid).children(recursive=True) if "packed.py" in command_line(p)]
            time.sleep(0.1)
        c.write("quit")
        assert c.end() == 0
    finally:
        c.kill()
    assert "Hello there" in c.text and list((root / "data").glob("modules*")) == []
