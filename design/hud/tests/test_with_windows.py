"""Starting with Windows: 4.5 and 4.6, check C23, with the real shortcut and the real calls of the registry.

Nothing here may reach the owner's own startup folder or what Windows keeps about it. The folder is one of the test's, the registry is a file of the test's, and
both of the owner's are compared before and after."""
from __future__ import annotations

import ctypes
import threading
import time
import winreg
from collections.abc import Callable, Iterator
from ctypes import wintypes
from pathlib import Path
from typing import Any

import comtypes  # noqa: F401  It prepares the thread that loads it for COM, and that has to be this one: here shortcuts are read, too.
import pytest

from bench import Bench, FakePc
from helpers import APPROVED, PROGRAM, hold, make_paths, opens_at_sign_in
from jarvis.desk.choices import ChoiceFile
from program import Desktop, Program

# As Jarvis itself names it, also where the libraries are only linked to
PYTHONW = PROGRAM / ".venv" / "Scripts" / "pythonw.exe"

OFF_IN_WINDOWS = bytes.fromhex("030000008a1c6f3f2f5bdb01")           # as the Settings app writes it: an odd first byte, then the time
ON_IN_WINDOWS = bytes.fromhex("020000000000000000000000")
RECORDINGS = Path(__file__).parent / "recordings"

ON = "Jarvis will open by itself, minimised, whenever the owner signs in to Windows."
ON_ALREADY = "Jarvis already starts with Windows."
OFF = "Jarvis won't open by itself any more."
OFF_ALREADY = "Jarvis doesn't start with Windows anyway."
REFUSED = "Windows wouldn't save that. Nothing was changed."


@pytest.fixture(autouse=True, scope="module")
def nothing_of_the_owner_changes() -> Iterator[None]:
    before = opens_at_sign_in()
    yield
    assert opens_at_sign_in() == before


class OwnRegistry:
    """Stands in for `winreg`. What belongs to the owner's part of the registry goes into a file of the test instead, and nothing else can be reached."""

    def __init__(self, file: Path) -> None:
        self._windows = ctypes.WinDLL("advapi32")
        self._user = wintypes.HKEY()
        failed = self._windows.RegLoadAppKeyW(str(file), ctypes.byref(self._user), winreg.KEY_ALL_ACCESS, 0, 0)
        assert not failed, ctypes.WinError(failed)
        self.refuses = ""            # the name of a function that Windows doesn't allow

    def __getattr__(self, name: str) -> Any:
        real = getattr(winreg, name)
        if not callable(real) or isinstance(real, type):
            return real

        def call(key: Any, *rest: Any, **named: Any) -> Any:
            if name == self.refuses:
                raise PermissionError(13, "Access is denied")
            key = self._user.value if key == winreg.HKEY_CURRENT_USER else key
            assert isinstance(key, winreg.HKEYType) or key == self._user.value, f"{name} for another part of the registry"
            return real(key, *rest, **named)
        return call

    @property
    def value(self) -> bytes | None:
        try:
            with winreg.OpenKey(self._user.value, APPROVED) as key:
                return winreg.QueryValueEx(key, "Jarvis.lnk")[0]
        except FileNotFoundError:
            return None

    @value.setter
    def value(self, new: bytes) -> None:
        with winreg.CreateKeyEx(self._user.value, APPROVED) as key:
            winreg.SetValueEx(key, "Jarvis.lnk", 0, winreg.REG_BINARY, new)

    def close(self) -> None:
        self._windows.RegCloseKey(self._user)


def shortcut(file: Path) -> Any:
    """A shortcut as Windows' own script host reads and writes it."""
    from comtypes.client import CreateObject
    return CreateObject("WScript.Shell", dynamic=True).CreateShortcut(str(file))


class Own:
    """The tool and the real calls of Windows, with a startup folder and a registry of the test's own. This Jarvis is the one that is tested, in its real folder."""

    def __init__(self, base: Path, patch: pytest.MonkeyPatch) -> None:
        import jarvis.pc.startup as real
        from jarvis.pc.windows import WindowsPc
        assert real.winreg is winreg
        self.registry = OwnRegistry(base / "registry.dat")
        patch.setattr(real, "winreg", self.registry)
        self.paths = make_paths(base, program=PROGRAM, root=base / "own")
        self.paths.startup.mkdir(parents=True)
        self.link = self.paths.startup / "Jarvis.lnk"
        self.windows = WindowsPc(self.paths)
        pc: Any = FakePc(base / "recycled")
        pc.starts_with_windows, pc.start_with_windows = self.windows.starts_with_windows, self.windows.start_with_windows
        self.bench = Bench(self.paths, pc)

    def ask(self, on: bool) -> tuple[str, str, int]:
        """How the call ended, its words, and how many cards it needed. In a thread of its own, as in Jarvis, where nobody has prepared COM."""
        cards, outcomes = len(self.bench.cards), []
        thread = threading.Thread(target=lambda: outcomes.append(self.bench.run("start_with_windows", on=on)))
        thread.start()
        thread.join()
        return outcomes[0].status, outcomes[0].content[0]["text"], len(self.bench.cards) - cards

    def is_on(self) -> bool:
        """By what Windows will do, not by what Jarvis says."""
        if not self.link.exists() or (self.registry.value or b"\2")[0] % 2:
            return False
        link = shortcut(self.link)
        return (link.TargetPath.lower(), link.Arguments, link.WorkingDirectory.lower()) == (str(PYTHONW).lower(), "-m jarvis --minimized", str(PROGRAM).lower())


@pytest.fixture
def own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Own]:
    made = Own(tmp_path, monkeypatch)
    yield made
    made.registry.close()


def test_c23_on_and_off(own: Own) -> None:
    before = opens_at_sign_in()
    assert not own.is_on() and own.windows.starts_with_windows() is False
    assert own.ask(False) == ("done", OFF_ALREADY, 0)
    assert own.ask(True) == ("done", ON, 1) and own.is_on()
    link = shortcut(own.link)
    icon, _, number = link.IconLocation.rpartition(",")
    assert Path(icon).name == "jarvis.ico" and Path(icon).is_file() and PROGRAM in Path(icon).parents and number == "0"
    assert Path(link.TargetPath).is_file() and [p.name for p in own.paths.startup.iterdir()] == ["Jarvis.lnk"]
    made = own.link.stat().st_mtime_ns
    assert own.ask(True) == ("done", ON_ALREADY, 0) and own.link.stat().st_mtime_ns == made
    assert opens_at_sign_in() == before, "it reached the owner's own startup folder"
    assert own.ask(False) == ("done", OFF, 0) and not own.link.exists() and own.registry.value is None
    assert own.ask(False) == ("done", OFF_ALREADY, 0)
    assert opens_at_sign_in() == before


def test_c23_a_no_changes_nothing(own: Own) -> None:
    own.bench.answer = "no"
    status, _, cards = own.ask(True)
    assert (status, cards) == ("declined", 1) and list(own.paths.startup.iterdir()) == [] and own.registry.value is None


def test_c23_switched_off_in_windows(own: Own) -> None:
    own.ask(True)
    own.registry.value = OFF_IN_WINDOWS
    assert own.windows.starts_with_windows() is False
    assert own.ask(False) == ("done", OFF_ALREADY, 0)
    assert own.ask(True) == ("done", ON, 1)
    assert own.is_on() and own.registry.value is None
    own.registry.value = ON_IN_WINDOWS             # switched off and on there
    assert own.windows.starts_with_windows() is True and own.ask(True) == ("done", ON_ALREADY, 0)
    assert own.ask(False) == ("done", OFF, 0) and not own.link.exists() and own.registry.value is None


@pytest.mark.parametrize("target, folder", [
    (r"D:\old\jarviss\.venv\Scripts\pythonw.exe", r"D:\old\jarviss"), (r"C:\Windows\notepad.exe", str(PROGRAM)), (str(PYTHONW), r"D:\old\jarviss")])
def test_c23_one_that_leads_elsewhere(own: Own, target: str, folder: str) -> None:
    link = shortcut(own.link)
    link.TargetPath, link.Arguments, link.WorkingDirectory = target, "-m jarvis --minimized", folder
    link.Save()
    assert own.windows.starts_with_windows() is False
    assert own.ask(True) == ("done", ON, 1) and own.is_on()


def test_c23_a_broken_shortcut(own: Own) -> None:
    own.link.write_bytes(b"no shortcut at all")
    assert own.windows.starts_with_windows() is False
    assert own.ask(True) == ("done", ON, 1) and own.is_on()


def test_c23_capital_letters_make_no_difference(own: Own) -> None:
    own.ask(True)
    link = shortcut(own.link)
    link.TargetPath, link.WorkingDirectory = str(PYTHONW).upper(), str(PROGRAM).upper()
    link.Save()
    assert own.windows.starts_with_windows() is True and own.ask(True) == ("done", ON_ALREADY, 0)


@pytest.mark.parametrize("on", [True, False])
@pytest.mark.parametrize("trouble", ["shortcut", "registry"])
def test_c23_windows_refuses(own: Own, trouble: str, on: bool) -> None:
    """Another program holds the shortcut, or the registry doesn't let go of its value. "Nothing was changed" has to be true then."""
    own.ask(True)
    own.registry.value = OFF_IN_WINDOWS if on else ON_IN_WINDOWS
    before = own.link.read_bytes(), own.registry.value
    let_go: Callable[[], object] = hold(own.link, readable=True) if trouble == "shortcut" else lambda: None
    own.registry.refuses = "DeleteValue" if trouble == "registry" else ""
    try:
        assert own.ask(on) == ("failed", REFUSED, int(on))
    finally:
        let_go()
        own.registry.refuses = ""
    assert (own.link.read_bytes(), own.registry.value) == before


@pytest.fixture
def desktop() -> Iterator[Desktop]:
    made = Desktop()
    yield made
    made.close()


@pytest.mark.window
def test_c23_opened_as_windows_does(own: Own, desktop: Desktop, program: Callable[..., Program], tmp_path: Path) -> None:
    """At sign-in Windows opens the shortcut. Here its parts are used by hand, so that the switches of a trial run are sure to come along. The window is a real one,
    on a desktop that nobody sees."""
    own.ask(True)
    link = shortcut(own.link)
    p = program(command=[link.TargetPath, *link.Arguments.split()], folder_of_start=link.WorkingDirectory, desktop=desktop, JARVIS_HIDDEN=None)
    handle, user = p.window(120), ctypes.windll.user32
    seen, over = set(), threading.Event()

    def watch() -> None:
        while not over.wait(0.02):
            seen.add((bool(user.IsWindowVisible(handle)), bool(user.IsIconic(handle))))

    watcher = threading.Thread(target=lambda: desktop.do(watch))
    watcher.start()
    try:
        page = p.ready()
        p.until_state("idle")
        (tmp_path / "one" / "in.wav").write_bytes((RECORDINGS / "other-23-0-1.0.wav").read_bytes())
        p.until_state("listening", seconds=20)
        p.send("say hello")
        page.wait('document.getElementById("log").innerText.trim().endsWith("hello")', seconds=60)
    finally:
        over.set()
        watcher.join()
    assert (True, True) in seen and (True, False) not in seen, "it stood open on the screen"
    assert p.close()[0] == 0


@pytest.mark.window
@pytest.mark.parametrize("full_screen", [False, True])
def test_out_of_the_way_it_rests_and_comes_back_large(desktop: Desktop, program: Callable[..., Program], tmp_path: Path, full_screen: bool) -> None:
    """After a quiet start nobody sees the window, so its page has nothing to do. It fills the screen when the owner brings it back, or when a question does."""
    choices = ChoiceFile(tmp_path / "one" / "root" / "data" / "desk.json")
    choices._path.parent.mkdir(parents=True)
    choices.change(full_screen=full_screen)
    p = program(command=[str(PYTHONW), "-m", "jarvis", "--minimized"], desktop=desktop, JARVIS_HIDDEN=None)
    page, handle, user = p.ready(), p.window(), ctypes.windll.user32
    # With it, the browser would take the page for one that is seen.
    page.call("Emulation.setFocusEmulationEnabled", enabled=False)
    page.wait("document.hidden", seconds=5)
    p.until_state("idle")
    time.sleep(1)
    before = page.run('document.querySelector("[data-now=down]").parentElement.innerHTML')
    time.sleep(2.5)
    assert page.run('document.querySelector("[data-now=down]").parentElement.innerHTML') == before and page.run("document.hidden"), "the gauges go on"
    if full_screen:
        # What the owner asks for themselves is done without a question. This one always has one.
        p.send('call run_powershell {"script": "Get-Date", "purpose": "x"}')
        page.wait('!document.getElementById("card").hidden', seconds=20)
    else:
        desktop.do(lambda: user.ShowWindowAsync(handle, 9))
    page.wait("full => !document.hidden && innerWidth === screen.width && (innerHeight === screen.height) === full", full_screen, seconds=10)
    page.wait('text => document.querySelector("[data-now=down]").parentElement.innerHTML !== text', before, seconds=10)
    assert p.close()[0] == 0
