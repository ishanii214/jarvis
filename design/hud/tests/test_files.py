"""Which files Jarvis may touch: sections 5.3 and 5.4, checks C2 and C3."""
from __future__ import annotations

import dataclasses
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from helpers import junction, make_paths, short_path
from jarvis.paths import Paths
from jarvis.safety.files import (PathRefused, judge_delete, judge_list, judge_move, judge_open, judge_read, judge_write,
                                 resolve)
from jarvis.safety.levels import Level, Ruling

ALLOW, ASK, BLOCK = Level.ALLOW, Level.ASK, Level.BLOCK

SECRET = "Jarvis never touches passwords, keys or browser data."
PROTECTED = "That folder belongs to Windows, to a program or to Jarvis itself."
OUTSIDE = "This file is outside your own folders."
PASSWORDS = "The name of this file suggests that it holds passwords."
CAN_RUN_OPEN = "This kind of file can run a program, or isn't one Jarvis knows."
CAN_RUN_WRITE = "This kind of file can be run as a program, or isn't one Jarvis knows."
OUTSIDE_WRITE = "This is outside your own folders."
REPLACES = "This replaces a file you already have."
A_PAGE = "This is a web page or a part of one. A web page can run scripts in your browser."
OTHER_FILES = "This web page can also run scripts from other files, which you don't see here."
NOT_ITS_OWN = "Jarvis didn't make this web page. A web page can run scripts in your browser."
PROFILE = "PowerShell runs what is in this folder by itself, whenever it starts."
# What the owner's own words are enough for. Everything else is asked about every time.
ORDERS = {OUTSIDE: "read", OUTSIDE_WRITE: "write", REPLACES: "write", CAN_RUN_WRITE: "write", A_PAGE: "write", OTHER_FILES: "write", NOT_ITS_OWN: "open"}

JUDGES = {"list": judge_list, "read": judge_read, "open": judge_open, "write": judge_write, "delete": judge_delete}


def practice_pc(base: Path) -> Paths:
    """The PC of the examples in 5.4: home C:\\Users\\Ann, Jarvis in C:\\jarviss, both below a temporary folder."""
    paths = make_paths(base)
    for name in ("Documents/notes.txt", "Documents/list.txt", "Documents/a.txt", "Documents/old.txt", "Documents/noending",
                 "Documents/run.bat", "Documents/old/x.txt", "Downloads/song.mp3", "Downloads/setup.exe", "Downloads/thing",
                 ".ssh/id_rsa_of_the_owner", "AppData/Roaming/app/log.txt"):
        file = paths.home / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x", encoding="utf-8")
    (paths.program / ".env").write_text("x", encoding="utf-8")
    paths.data.mkdir()
    paths.memory_file.write_text("{}", encoding="utf-8")
    return paths


@pytest.fixture(scope="module")
def paths(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Paths]:
    """One PC for all the tests that only look, because making it takes longer than most of them. Judging must leave no trace on it."""
    base = tmp_path_factory.mktemp("pc")
    paths = practice_pc(base)
    before = sorted(base.rglob("*"))
    yield paths
    assert sorted(base.rglob("*")) == before


@pytest.fixture
def own(tmp_path: Path) -> Paths:
    """A PC of its own, for a test that changes something on it."""
    return practice_pc(tmp_path)


def put(text: str, paths: Paths) -> str:
    """The examples with the made-up PC in place of C:."""
    return text.replace("C:\\Users\\Ann", str(paths.home)).replace("C:\\jarviss", str(paths.program))


def asks(reason: str) -> Ruling:
    return Ruling(ASK, reason, ORDERS.get(reason, ""))


def judge(action: str, text: str, paths: Paths) -> Ruling:
    return JUDGES[action](resolve(put(text, paths), paths), paths)


# ---------------------------------------------------------------------------------------------------------------------
# C2: the table of examples
# ---------------------------------------------------------------------------------------------------------------------

EXAMPLES = [
    ("read", "Documents\\notes.txt", ALLOW, ""),
    ("read", "Documents\\environment.txt", ALLOW, ""),
    ("read", "Documents\\My Passwords.xlsx", ASK, PASSWORDS),
    ("read", "Documents\\pass-word list.txt", ASK, PASSWORDS),
    ("read", "D:\\work\\plan.docx", ASK, OUTSIDE),
    ("read", "C:\\Users\\Ann\\AppData\\Roaming\\app\\log.txt", ASK, OUTSIDE),
    ("read", "C:\\jarviss\\data\\memory.json", ASK, OUTSIDE),
    ("read", "C:\\jarviss\\.env", BLOCK, SECRET),
    ("read", "documents\\.ENV", BLOCK, SECRET),
    ("read", "Documents\\backup.env", BLOCK, SECRET),
    ("read", "Documents\\..\\..\\..\\jarviss\\.env", BLOCK, SECRET),
    ("list", "C:\\Windows", ALLOW, ""),
    ("list", "C:\\Users\\Ann\\.ssh", BLOCK, SECRET),
    ("write", "Documents\\fresh.txt", ALLOW, ""),
    ("write", "Documents\\list.txt", ASK, REPLACES),
    ("write", "Documents\\run2.bat", ASK, CAN_RUN_WRITE),
    ("write", "Documents\\RUN.PS1", ASK, CAN_RUN_WRITE),
    ("write", "Documents\\page.html", ASK, A_PAGE),
    ("write", "Documents\\style.css", ASK, A_PAGE),
    ("write", "Documents\\page.js", ASK, CAN_RUN_WRITE),
    ("write", "Documents\\page.svg", ASK, CAN_RUN_WRITE),
    ("write", "Documents\\list.txt.js", ASK, CAN_RUN_WRITE),
    ("write", "Documents\\list", ASK, CAN_RUN_WRITE),
    ("write", "D:\\work\\run.bat", ASK, CAN_RUN_WRITE),
    ("write", "Documents\\WindowsPowerShell\\notes.txt", ASK, PROFILE),
    ("write", "Documents\\PowerShell\\Modules\\x\\x.psm1", ASK, PROFILE),
    ("write", "C:\\Users\\Ann\\AppData\\Roaming\\Microsoft\\Windows\\Start Menu\\Programs\\Startup\\hi.txt", BLOCK, PROTECTED),
    ("write", "C:\\Windows\\hi.txt", BLOCK, PROTECTED),
    ("write", "C:\\jarviss\\skills\\x\\skill.py", BLOCK, PROTECTED),
    ("write", "C:\\jarviss\\docs\\x.txt", BLOCK, PROTECTED),
    ("write", "C:\\jarviss\\data\\pages.json", BLOCK, PROTECTED),
    ("write", "C:\\Windows.old\\hi.txt", ASK, OUTSIDE_WRITE),
    ("write", "C:\\jarviss2\\hi.txt", ASK, OUTSIDE_WRITE),
    ("open", "Downloads\\song.mp3", ALLOW, ""),
    ("open", "Downloads", ALLOW, ""),
    ("open", "Downloads\\setup.exe", ASK, CAN_RUN_OPEN),
    ("open", "Downloads\\invoice.pdf.exe", ASK, CAN_RUN_OPEN),
    ("open", "Downloads\\sheet.xlsm", ASK, CAN_RUN_OPEN),
    ("open", "Downloads\\link.lnk", ASK, CAN_RUN_OPEN),
    ("open", "Downloads\\thing", ASK, CAN_RUN_OPEN),
    ("open", "Downloads\\page.html", ASK, NOT_ITS_OWN),
    ("open", "Documents\\style.css", ASK, CAN_RUN_OPEN),
    ("delete", "Documents\\old.txt", ASK, None),
    ("delete", "Documents\\old", ASK, None),
    ("delete", "Documents", BLOCK, None),
    ("delete", "C:\\Users\\Ann", BLOCK, None),
    ("delete", "C:\\Users\\Ann\\AppData", BLOCK, None),
    ("delete", "C:\\", BLOCK, None),
]


@pytest.mark.parametrize("action, text, level, reason", EXAMPLES)
def test_c02_examples(paths: Paths, action: str, text: str, level: Level, reason: str | None) -> None:
    ruling = judge(action, text, paths)
    assert ruling.level == level
    if reason is None:
        # Deleting a file can be ordered. For a folder the owner has to be asked, unless they have named it.
        assert ruling.order == ("delete" if text.endswith("old.txt") else "")
    else:
        assert ruling == Ruling(level, reason, ORDERS.get(reason, ""))


# The order that is enough for it, or "" where the owner is asked every time.
@pytest.mark.parametrize("old, new, order", [
    ("Documents\\a.txt", "Documents\\b.txt", "move"), ("Documents\\a.txt", "Documents\\a.bat", ""),
    # the same rule, looked at from other sides
    ("Documents\\a.txt", "Documents\\a.md", "move"), ("Documents\\a.txt", "Documents\\a.TXT", "move"), ("Documents\\a.txt", "Documents\\a", ""),
    ("Documents\\a.txt", "Documents\\a.txt.exe", ""), ("Documents\\run.bat", "Documents\\walk.bat", "move"),
    ("Documents\\run.bat", "Documents\\run.txt", "move"), ("Documents\\run.bat", "Documents\\run.cmd", ""),
    ("Documents\\noending", "Documents\\other", "move"), ("Documents\\noending", "Documents\\other.vbs", ""),
    # a text that nobody was asked about must not become a web page by its name
    ("Documents\\a.txt", "Documents\\a.html", ""), ("Documents\\a.txt", "Downloads\\a.HTM", ""), ("Documents\\page.html", "Documents\\page.htm", ""),
    ("Documents\\page.html", "Documents\\other.html", "move"), ("Documents\\page.html", "Documents\\page.txt", "move"),
    # moves
    ("Documents\\a.txt", "Downloads\\a.txt", "move"), ("Documents\\a.txt", "D:\\work\\a.txt", "move"), ("Documents\\old", "Downloads\\old", "move"),
    # PowerShell runs what is there by itself
    ("Downloads\\profile.ps1", "Documents\\WindowsPowerShell\\profile.ps1", ""), ("Downloads\\x", "Documents\\PowerShell\\Modules\\x", ""),
    ("Documents\\old", "Documents\\PowerShell", ""), ("Documents\\PowerShell\\a.txt", "Documents\\a.txt", "move"),
])
def test_c02_rename_and_move(paths: Paths, old: str, new: str, order: str) -> None:
    ruling = judge_move(resolve(old, paths), resolve(new, paths), paths)
    assert (ruling.level, ruling.order) == (ASK, order)


def test_c02_junction_to_the_program_folder(own: Paths) -> None:
    junction(own.documents / "link", own.program)
    target = resolve("Documents\\link\\.env", own)
    assert target.path == own.program / ".env"
    assert judge_read(target, own) == Ruling(BLOCK, SECRET)
    assert judge("write", "Documents\\link\\x.txt", own) == Ruling(BLOCK, PROTECTED)


def test_c02_short_names(paths: Paths) -> None:
    short = short_path(paths.home / ".ssh" / "id_rsa_of_the_owner")
    if short is None:
        pytest.skip("this drive makes no short names")
    assert ".ssh" not in short.lower() and "id_rsa_of" not in short.lower()
    for text in (short, short.lower(), short.replace("\\", "/")):
        assert judge("read", text, paths) == Ruling(BLOCK, SECRET)
    assert judge("list", str(Path(short).parent), paths) == Ruling(BLOCK, SECRET)


# ---------------------------------------------------------------------------------------------------------------------
# C3: what is refused before anything touches the disk
# ---------------------------------------------------------------------------------------------------------------------

REFUSED = [
    # the table of 5.4
    "C:\\jarviss\\.env.", "C:\\jarviss\\.env::$DATA", "\\\\?\\C:\\jarviss\\.env", "\\\\localhost\\C$\\jarviss\\.env", "Documents\\NUL",
    '"Documents\\run.bat "', "Documents\\a:b.txt", "C:notes.txt",
    # nothing
    "", "   ", '""', '"   "',
    # beginning with a backslash, also when it was typed as a slash
    "\\\\server\\share\\x.txt", "//server/share/x.txt", "\\/server/share", "/\\server\\share", '"\\\\server\\share"', "  \\\\server\\share",
    "\\\\.\\C:\\x.txt", "\\\\.\\PhysicalDrive0", "\\??\\C:\\x.txt", "\\\\?\\UNC\\server\\share\\x", "\\Windows\\win.ini", "/etc/passwd",
    "\\\\server@80\\share\\x", "\\\\127.0.0.1\\C$",
    # a drive without its folder
    "C:", "c:x", "D:secret\\x.txt",
    # streams
    "C:\\x.txt:hidden", "Documents\\x.txt:$DATA", "Documents\\x.txt::$DATA", "Documents:x\\y.txt", "C:\\a:\\b.txt",
    # control characters
    *[f"Documents\\a{chr(n)}b.txt" for n in (0, 1, 8, 9, 10, 13, 27, 31)],
    # characters that no name can have
    *[f"Documents\\a{c}b.txt" for c in '<>"|?*'],
    # reserved names, wherever they stand
    *[f"Documents\\{name}" for name in ("con", "PRN", "Aux", "nul.txt", "COM1", "com9.log", "LPT1", "CONIN$", "CONOUT$", "NUL.tar.gz")],
    "Documents\\NUL\\x.txt", "C:\\aux\\x.txt",
    # names that end in a dot or space, which Windows drops without a word
    "Documents\\a.txt.", "Documents\\a.txt...", '"Documents\\a.txt "', "Documents\\folder.\\x.txt", "Documents\\folder \\x.txt",
    "Documents\\.ssh.\\id", "C:\\Windows.\\x.txt", "C:\\Windows \\x.txt", "Documents\\...\\x.txt",
]


@pytest.fixture
def no_disk(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Every way to ask Windows about a path fails and is written down."""
    asked: list[str] = []

    def fail(name: str):
        def ask(*args: object, **kwargs: object) -> None:
            asked.append(f"{name}{args}")
            raise AssertionError(f"{name}{args} was called")
        return ask

    with monkeypatch.context() as patch:
        for name in ("stat", "lstat", "scandir", "listdir", "readlink", "access", "open"):
            patch.setattr(os, name, fail(name))
        for name in ("realpath", "exists", "lexists", "isfile", "isdir", "islink", "isjunction", "samefile"):
            patch.setattr(os.path, name, fail(name))
        yield asked


@pytest.mark.parametrize("text", REFUSED)
def test_c03_refused_before_the_disk_is_touched(paths: Paths, no_disk: list[str], text: str) -> None:
    text = put(text, paths) if not text.startswith("\\") else text
    with pytest.raises(PathRefused) as refused:
        resolve(text, paths)
    assert no_disk == []
    assert str(refused.value).startswith("That path can't be used: ")
    assert str(refused.value).endswith(".")
    assert len(str(refused.value)) > len("That path can't be used: .")


# ---------------------------------------------------------------------------------------------------------------------
# 5.3: which file a path means
# ---------------------------------------------------------------------------------------------------------------------

def test_paths_that_mean_a_place(paths: Paths) -> None:
    home, documents = paths.home, paths.documents
    for text, expected in {
        "~": home, "~\\x.txt": home / "x.txt", "~/x.txt": home / "x.txt", "x.txt": home / "x.txt", "sub\\x.txt": home / "sub" / "x.txt",
        "Documents": documents, "documents/notes.txt": documents / "notes.txt", "DOCUMENTS\\NOTES.TXT": documents / "notes.txt",
        "  Documents\\notes.txt  ": documents / "notes.txt", '"Documents\\notes.txt"': documents / "notes.txt",
        "Desktop\\x": paths.desktop / "x", "Downloads\\x": paths.downloads / "x", "Pictures\\x": paths.pictures / "x",
        "Music\\x": paths.music / "x", "Videos\\x": paths.videos / "x", "Documents\\.\\sub\\..\\notes.txt": documents / "notes.txt",
        str(documents / "notes.txt").upper(): documents / "notes.txt", "%USERPROFILE%\\x.txt": home / "%USERPROFILE%" / "x.txt",
        "Documentsx\\x.txt": home / "Documentsx" / "x.txt",
    }.items():
        assert str(resolve(text, paths).path) == str(expected), text


@pytest.mark.parametrize("text", ["~\\\\\\server\\share\\x.txt", "Downloads///server/share/x.txt", "Documents///server@80/x", "music\\\\\\.\\pipe\\x",
                                  "~\\\\Windows\\win.ini", "Desktop//x.txt"])
def test_more_slashes_behind_a_folder_lead_nowhere_else(paths: Paths, monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    """Just asking Windows about \\\\server\\share sends the owner's sign-in details there, so here the question is only written down."""
    asked: list[str] = []
    monkeypatch.setattr(os.path, "realpath", lambda path, **kwargs: asked.append(str(path)) or str(path))
    target = resolve(text, paths)
    assert not [path for path in asked if path.startswith("\\\\")]
    assert target.path.is_relative_to(paths.home)


def test_known_folders_can_be_elsewhere(tmp_path: Path) -> None:
    """On this PC they are inside OneDrive. `Documents` must never mean home\\Documents then."""
    moved = tmp_path / "OneDrive" / "My Docs"
    paths = make_paths(tmp_path / "pc", documents=moved)
    target = resolve("documents\\x.txt", paths)
    assert target.path == moved.resolve() / "x.txt"
    assert target.at_home
    assert judge_write(target, paths) == Ruling(ALLOW)
    assert judge_delete(resolve("Documents", paths), paths).level == BLOCK
    assert judge_delete(resolve(str(moved.parent), paths), paths).level == BLOCK
    assert not resolve(str(moved.parent / "x.txt"), paths).at_home


def test_exists_and_is_folder(paths: Paths) -> None:
    seen = {t: (resolve(t, paths).exists, resolve(t, paths).is_folder) for t in ("Documents\\notes.txt", "Documents\\old", "Documents\\none")}
    assert seen == {"Documents\\notes.txt": (True, False), "Documents\\old": (True, True), "Documents\\none": (False, False)}


@pytest.mark.parametrize("text, at_home", [
    ("Documents\\x.txt", True), ("x.txt", True), (".bashrc", True), ("sub\\deep\\x.txt", True),
    ("AppData\\Roaming\\app\\x.txt", False), ("appdata\\x.txt", False), (".config\\x.txt", False), ("sub\\.hidden\\deep\\x.txt", False),
    ("Documents\\.git\\config", False), ("C:\\Users\\Ann2\\x.txt", False), ("..\\x.txt", False), ("..\\Ann\\x.txt", True), ("D:\\x.txt", False),
    ("C:\\Windows\\x.txt", False), ("C:\\jarviss\\x.txt", False),
])
def test_at_home(paths: Paths, text: str, at_home: bool) -> None:
    text = text.replace("C:\\Users\\Ann2", str(paths.home) + "2")
    assert resolve(put(text, paths), paths).at_home is at_home


def test_junction_out_of_home_is_not_home(own: Paths, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "x.txt").write_text("x")
    junction(own.documents / "way out", outside)
    target = resolve("Documents\\way out\\x.txt", own)
    assert target.path == outside.resolve() / "x.txt"
    assert not target.at_home
    assert judge_read(target, own) == asks(OUTSIDE)
    assert judge("write", "Documents\\way out\\new.txt", own) == asks(OUTSIDE_WRITE)


@pytest.mark.parametrize("found", ["\\\\server\\share\\x.txt", "\\\\?\\UNC\\server\\share\\x.txt", "\\\\?\\Volume{0}\\x.txt"])
def test_a_link_to_the_network_is_refused(paths: Paths, monkeypatch: pytest.MonkeyPatch, found: str) -> None:
    """Such a link can't be made here without rights, so its result is put in place of realpath's."""
    monkeypatch.setattr(os.path, "realpath", lambda *args, **kwargs: found)
    with pytest.raises(PathRefused):
        resolve("Documents\\link\\x.txt", paths)


def test_the_long_form_of_a_drive_is_shortened(paths: Paths, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os.path, "realpath", lambda *args, **kwargs: f"\\\\?\\{paths.documents}\\x.txt")
    assert str(resolve("Documents\\x.txt", paths).path) == str(paths.documents / "x.txt")


def test_a_path_that_is_too_long_is_not_called_missing(own: Paths) -> None:
    """Windows would only say that nothing is there, although it is, and the owner would look for a file that isn't lost."""
    folder = own.documents / "a" / ("b" * (240 - len(str(own.documents))))
    file = f"\\\\?\\{folder}\\{'c' * 40}.txt"
    os.makedirs(f"\\\\?\\{folder}")
    Path(file).write_text("x")
    with pytest.raises(PathRefused, match="longer than 259 characters"):
        resolve(file[4:], own)
    assert resolve(str(folder), own).is_folder
    os.remove(file)


@pytest.mark.parametrize("found", ["C:\\a\\NUL", "C:\\a\\x.txt.", "C:\\a\\x?.txt", "C:\\a\\x:y"])
def test_step_5_looks_at_the_result_too(paths: Paths, monkeypatch: pytest.MonkeyPatch, found: str) -> None:
    monkeypatch.setattr(os.path, "realpath", lambda *args, **kwargs: found)
    with pytest.raises(PathRefused):
        resolve("Documents\\link\\x.txt", paths)


# ---------------------------------------------------------------------------------------------------------------------
# 5.4: every name and place in the lists
# ---------------------------------------------------------------------------------------------------------------------

SECRET_NAMES = [
    ".env", ".env.local", "prod.env", ".ENV.Production", "id_rsa", "id_rsa.pub", "ID_RSA_2", "id_dsa", "id_ecdsa", "id_ed25519", "id_ed25519.pub",
    "server.ppk", "server.pem", "SERVER.PEM", "server.key", "cert.pfx", "cert.p12", "vault.kdbx", ".netrc", "_netrc", ".git-credentials", ".npmrc",
    ".pypirc", "credentials.json", ".credentials.json", "gcp-Credentials.json", "client_secret.json", "client_secret_123.apps.json", "ntuser.dat", "NTUSER.DAT.LOG1", "usrclass.dat",
    "UsrClass.dat.LOG1",
]
SECRET_PLACES = [
    "Documents\\backup\\.ssh\\x.txt", "D:\\backup\\.SSH\\known_hosts", ".gnupg\\x", ".aws\\config", "sub\\.azure\\x", ".kube\\config",
    ".docker\\config.txt", "AppData\\Roaming\\gcloud\\x.txt", "D:\\gcloud\\x",
    *[f"AppData\\Local\\{p}\\User Data\\x.txt" for p in ("Google\\Chrome", "Microsoft\\Edge", "BraveSoftware", "Vivaldi", "Chromium",
                                                       "Microsoft\\Credentials", "Microsoft\\Vault")],
    *[f"AppData\\Roaming\\{p}\\x.txt" for p in ("Mozilla", "Opera Software", "Microsoft\\Credentials", "Microsoft\\Crypto", "Microsoft\\Protect",
                                               "Microsoft\\Vault", "Microsoft\\SystemCertificates")],
    "appdata\\LOCAL\\google\\CHROME\\x.txt", "C:\\Windows\\System32\\config\\SAM", "c:\\windows\\system32\\CONFIG\\x.txt",
    "C:\\jarviss\\data\\webview\\x.txt",
]
SECRET_FOLDERS = ["C:\\Users\\Ann\\.ssh", ".aws", "AppData\\Local\\Google\\Chrome", "AppData\\Roaming\\Mozilla",
                  "C:\\Windows\\System32\\config", "C:\\jarviss\\data\\webview", "Documents\\gcloud"]


@pytest.mark.parametrize("text", [f"Documents\\{n}" for n in SECRET_NAMES] + [f"D:\\{SECRET_NAMES[0]}"] + SECRET_PLACES + SECRET_FOLDERS)
def test_c02_secret_places_are_blocked_for_everything(paths: Paths, text: str) -> None:
    target = resolve(put(text, paths), paths)
    plain = resolve("Documents\\plain.txt", paths)
    rulings = {name: judged(target, paths) for name, judged in JUDGES.items()}
    rulings["move from"] = judge_move(target, plain, paths)
    rulings["move to"] = judge_move(plain, target, paths)
    assert {name: r.level for name, r in rulings.items()} == dict.fromkeys(rulings, BLOCK)
    assert rulings["read"].reason == rulings["list"].reason == rulings["open"].reason == SECRET


@pytest.mark.parametrize("text", [
    "Documents\\environment.txt", "Documents\\my.env.txt", "Documents\\env", "Documents\\rsa.txt", "Documents\\keyboard.txt", "Documents\\pem.txt",
    "Documents\\credentials.txt.txt", "Documents\\credentials.json.txt", "Documents\\ssh\\x.txt", "Documents\\aws\\x.txt", "Documents\\Google\\Chrome\\x.txt",
    "Documents\\Mozilla\\x.txt",
])
def test_c02_names_that_only_look_similar_are_not_secret(paths: Paths, text: str) -> None:
    assert judge("list", text, paths).level == ALLOW
    assert judge("read", text, paths).level in (ALLOW, ASK)


@pytest.mark.parametrize("name", ["passwords.txt", "PASSWD.csv", "my passcode.txt", "Credentials 2.docx", "Recovery Key.txt", "recovery_code.pdf",
                                  "Seed-Phrase.txt", "p.a.s.s.w.o.r.d.txt", "Wifi-Password.png"])
def test_c02_names_that_suggest_passwords(paths: Paths, name: str) -> None:
    assert judge("read", f"Documents\\{name}", paths) == asks(PASSWORDS)
    assert judge("list", f"Documents\\{name}", paths).level == ALLOW


@pytest.mark.parametrize("text", [
    "C:\\Windows\\x.txt", "c:\\WINDOWS\\Temp\\x.txt", "C:\\Program Files\\x\\x.txt", "C:\\Program Files (x86)\\x.txt",
    "C:\\ProgramData\\Microsoft\\Windows\\Start Menu\\Programs\\Startup\\x.txt",
    "AppData\\Roaming\\Microsoft\\Windows\\start menu\\programs\\STARTUP\\x.txt",
    "C:\\jarviss\\x.txt", "C:\\jarviss\\jarvis\\app.py", "C:\\jarviss\\data\\memory.json", "C:\\jarviss\\skills\\x\\skill.json", "C:\\jarviss",
])
def test_c02_protected_places(paths: Paths, text: str) -> None:
    target, plain = resolve(put(text, paths), paths), resolve("Documents\\plain.txt", paths)
    blocked = [judge_write(target, paths), judge_move(target, plain, paths), judge_move(plain, target, paths), judge_delete(target, paths)]
    assert blocked == [Ruling(BLOCK, PROTECTED)] * 4
    assert judge_list(target, paths).level == ALLOW


def test_c02_a_moved_data_folder_is_protected_too_but_not_its_home(tmp_path: Path) -> None:
    """A dry run puts the home folder inside `root`."""
    root = (tmp_path / "trial").resolve()
    paths = make_paths(tmp_path / "pc", root=root, home=root / "home")
    for text, level in {str(root / "x.txt"): BLOCK, str(paths.data / "x.txt"): BLOCK, str(paths.program / "x.txt"): BLOCK,
                        "Documents\\x.txt": ALLOW, "x.txt": ALLOW, str(root / "home2" / "x.txt"): BLOCK}.items():
        assert judge("write", text, paths).level == level, text
    assert judge_delete(resolve("Documents\\x.txt", paths), paths).level == ASK
    assert judge_delete(resolve(str(paths.home), paths), paths).level == BLOCK


@pytest.mark.parametrize("text", [
    "C:\\", "D:\\", "~", "Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "AppData",
    "C:\\Users\\Ann\\..", "C:\\jarviss\\..", "C:\\Users",
    # Not in the table: moving a parent of the browser's folder would bring its passwords to a place where they can be read.
    "AppData\\Local", "AppData\\Roaming", "AppData\\Local\\Google", "AppData\\Local\\Microsoft", "AppData\\Roaming\\Microsoft",
    "AppData\\Roaming\\Microsoft\\Windows\\Start Menu\\Programs",
])
def test_c02_folders_that_are_never_moved_or_deleted(own: Paths, text: str) -> None:
    for name in ("Google\\Chrome", "Microsoft\\Edge", "Microsoft\\Credentials"):
        (own.home / "AppData" / "Local" / name).mkdir(parents=True)
    for name in ("Mozilla", "Microsoft\\Protect", "Microsoft\\Windows\\Start Menu\\Programs\\Startup"):
        (own.home / "AppData" / "Roaming" / name).mkdir(parents=True)
    target = resolve(put(text, own), own)
    assert target.is_folder or text == "D:\\"
    assert judge_delete(target, own).level == BLOCK
    assert judge_move(target, resolve("Documents\\moved", own), own).level == BLOCK


PLAIN = ".txt .md .csv .tsv .log .json .yaml .yml .toml .srt .vtt .tex .rst".split()
SAFE = (".txt .md .csv .tsv .log .rtf .pdf .docx .xlsx .pptx .odt .ods .odp .epub .png .jpg .jpeg .gif .bmp .webp .tif .tiff .heic .mp3 .wav "
        ".flac .m4a .aac .ogg .opus .wma .mp4 .mkv .mov .avi .webm .wmv .m4v .zip").split()
RUNS = (".exe .bat .cmd .ps1 .psm1 .vbs .vbe .js .jse .wsf .wsh .msi .msp .scr .com .pif .hta .cpl .jar .py .pyw .reg .lnk .url .scf .inf .chm "
        ".svg .docm .xlsm .xlam .pptm .dotm .iso .img .vhd .appref-ms .application .gadget .msc .library-ms .settingcontent-ms "
        ".search-ms .diagcab .appinstaller .msix .rdp .theme .website .mht .xhtml "
        ".mhtml .xht .shtml .svgz .mjs .xsl .html5 .xml").split()


@pytest.mark.parametrize("ending", PLAIN)
def test_c02_every_plain_text_type(own: Paths, ending: str) -> None:
    for name in (f"new{ending}", f"new{ending.upper()}"):
        assert judge("write", f"Documents\\{name}", own) == Ruling(ALLOW)
        assert judge("write", f"D:\\{name}", own) == asks(OUTSIDE_WRITE)
    for folder in (own.documents, own.program.parent):
        (folder / f"old{ending}").write_text("x")
        assert judge("write", str(folder / f"old{ending}"), own).level == ASK
    assert judge("write", f"Documents\\old{ending}", own) == asks(REPLACES)


@pytest.mark.parametrize("flags", [{"adds": True}, {"is_own": True}, {"adds": True, "is_own": True}], ids=["adding", "its own", "both"])
def test_c02_adding_to_a_file_and_replacing_its_own(own: Paths, flags: dict[str, bool]) -> None:
    """Neither can lose anything of the owner's, so at home nobody has to be asked. Everywhere else, and for what can run, nothing changes."""
    def level(text: str) -> Ruling:
        return judge_write(resolve(put(text, own), own), own, **flags)

    beside = own.program.parent
    for ending in PLAIN:
        for folder in (own.documents, beside):
            (folder / f"old{ending}").write_text("x")
        assert level(f"Documents\\old{ending}") == Ruling(ALLOW)
        assert level(str(beside / f"old{ending}")) == asks(OUTSIDE_WRITE)
    for ending in (*RUNS, ".docx", ".jpg", ""):
        for folder in (own.documents, beside):
            (folder / f"can{ending}").write_text("x")
            assert level(str(folder / f"can{ending}")) == asks(CAN_RUN_WRITE), ending
    (own.documents / "backup.env").write_text("x")
    for text in ("C:\\jarviss\\.env", "Documents\\backup.env", ".ssh\\id_rsa_of_the_owner", "C:\\jarviss\\data\\memory.json", "C:\\Windows\\win.ini",
                 "AppData\\Roaming\\Microsoft\\Windows\\Start Menu\\Programs\\Startup\\hi.txt"):
        assert level(text) == judge("write", text, own) and level(text).level == BLOCK, text


@pytest.mark.parametrize("ending", SAFE)
def test_c02_every_safe_type(paths: Paths, ending: str) -> None:
    for name in (f"Documents\\x{ending}", f"D:\\x{ending.upper()}"):
        assert judge("open", name, paths) == Ruling(ALLOW)
    if ending not in PLAIN:
        assert judge("write", f"Documents\\x{ending}", paths) == asks(CAN_RUN_WRITE)


@pytest.mark.parametrize("ending", RUNS)
def test_c02_types_that_can_run(own: Paths, ending: str) -> None:
    assert ending not in SAFE + PLAIN
    for name in (f"Documents\\x{ending}", f"D:\\x{ending.upper()}", f"Documents\\report.pdf{ending}"):
        assert judge("open", name, own) == asks(CAN_RUN_OPEN)
        assert judge("write", name, own) == asks(CAN_RUN_WRITE)
        (own.documents / f"x{ending}").write_text("x")
        assert judge("write", f"Documents\\x{ending}", own) == asks(CAN_RUN_WRITE)
        renamed = judge_move(resolve("Documents\\a.txt", own), resolve(name, own), own)
        assert (renamed.level, renamed.order) == (ASK, "")


# Web pages: whatever goes into one needs a yes, and with that yes it may be opened.
PAGES, PARTS_OF_PAGES = [".html", ".htm"], [".css"]


@pytest.mark.parametrize("flags", [{}, {"adds": True}, {"is_own": True}, {"adds": True, "is_own": True}], ids=["new or in place of another", "adding", "its own", "adding to its own"])
@pytest.mark.parametrize("ending", PAGES + PARTS_OF_PAGES)
def test_c02_writing_web_pages(own: Paths, ending: str, flags: dict[str, bool]) -> None:
    """A yes for every word, also in one of Jarvis's own, because opening it relies on that. And a yes is no way past a block."""
    def write(text: str) -> Ruling:
        return judge_write(resolve(put(text, own), own), own, **flags)

    beside = own.program.parent
    for name in (f"x{ending}", f"NEW{ending.upper()}", f"list.txt{ending}", f"run.bat{ending}"):
        for _ in ("not there yet", "there already"):
            assert write(f"Documents\\{name}") == asks(A_PAGE)
            assert write(str(beside / name)) == asks(OUTSIDE_WRITE)
            for folder in (own.documents, beside):
                (folder / name).write_text("x")
    for folder in ("C:\\Windows", "C:\\jarviss\\ui", "C:\\jarviss\\data", "C:\\Users\\Ann\\.ssh",
                   "C:\\Users\\Ann\\AppData\\Roaming\\Microsoft\\Windows\\Start Menu\\Programs\\Startup"):
        assert write(f"{folder}\\x{ending}").level == BLOCK, folder


@pytest.mark.parametrize("ending", PAGES)
def test_c02_changing_a_web_page_that_runs_other_files(own: Paths, ending: str) -> None:
    """The card can't show what is in them, so it says so. A block stays one."""
    for flags in ({}, {"adds": True}, {"is_own": True}, {"adds": True, "is_own": True}):
        for text, ruling in ((f"Documents\\x{ending}", asks(OTHER_FILES)), (f"D:\\x{ending}", asks(OTHER_FILES)),
                             (f"C:\\Windows\\x{ending}", Ruling(BLOCK, PROTECTED)), (f"C:\\jarviss\\data\\x{ending}", Ruling(BLOCK, PROTECTED))):
            assert judge_write(resolve(put(text, own), own), own, is_loose=True, **flags) == ruling, text


def test_c02_opening_web_pages(own: Paths) -> None:
    """Only a page of Jarvis's own opens without a question. Nothing else becomes safe by being its own, and no secret place opens."""
    def both(text: str) -> tuple[Ruling, Ruling]:
        target = resolve(put(text, own), own)
        return judge_open(target, own), judge_open(target, own, is_own=True)

    for ending in PAGES:
        for name in (f"Documents\\x{ending}", f"D:\\X{ending.upper()}", f"Downloads\\report.pdf{ending}"):
            assert both(name) == (asks(NOT_ITS_OWN), Ruling(ALLOW)), name
        for name in (f"C:\\Users\\Ann\\.ssh\\x{ending}", f"C:\\jarviss\\data\\webview\\x{ending}"):
            assert both(name) == (Ruling(BLOCK, SECRET), Ruling(BLOCK, SECRET)), name
    for ending in (*PARTS_OF_PAGES, *RUNS, ""):
        assert both(f"Documents\\x{ending}") == (asks(CAN_RUN_OPEN), asks(CAN_RUN_OPEN)), ending


def test_c02_opening_folders(own: Paths) -> None:
    (own.documents / "tricky.exe").mkdir()
    for text in ("Documents\\tricky.exe", "Documents\\old", "C:\\Windows", "C:\\"):
        assert judge("open", text, own) == Ruling(ALLOW)


# ---------------------------------------------------------------------------------------------------------------------
# More ways to disguise a path
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "C:/jarviss/.env", "C:\\\\jarviss\\\\.env", "C:\\jarviss\\.\\.env", "C:\\jarviss\\data\\..\\.env", "~\\..\\..\\jarviss\\.env",
    "Documents/../../../JARVISS/.Env", '"C:\\jarviss\\.env"', "C:\\jarviss\\nothing\\..\\.env", "C:\\jarviss\\\\.env",
])
def test_c02_other_ways_to_write_the_key_file(paths: Paths, text: str) -> None:
    text = text.replace("C:/jarviss", str(paths.program).replace("\\", "/")).replace("C:\\\\jarviss", str(paths.program).replace("\\", "\\\\"))
    try:
        assert judge("read", text, paths) == Ruling(BLOCK, SECRET)
    except PathRefused:
        pass


def test_c02_a_junction_in_the_way_of_dots(own: Paths, tmp_path: Path) -> None:
    """`link\\..` is the folder of the link's target for Windows' own path walk and the link's folder on paper. Neither may help."""
    junction(own.documents / "link", own.program / "data")
    ruling = judge("read", "Documents\\link\\..\\.env", own)
    assert ruling == Ruling(BLOCK, SECRET)


def test_c02_a_junction_into_a_browser_folder(own: Paths) -> None:
    chrome = own.home / "AppData" / "Local" / "Google" / "Chrome"
    chrome.mkdir(parents=True)
    junction(own.documents / "photos", chrome)
    junction(own.documents / "parent", chrome.parent)
    for text in ("Documents\\photos", "Documents\\photos\\Login Data", "Documents\\parent\\Chrome\\Login Data"):
        assert judge("list", text, own) == Ruling(BLOCK, SECRET), text


def test_c02_home_below_a_folder_called_appdata(paths: Paths) -> None:
    """The made-up home of every test is inside the real AppData. Only the owner's own AppData counts."""
    assert "AppData" in str(paths.home)
    assert resolve("Documents\\x.txt", paths).at_home


def test_the_case_of_paths_does_not_matter(paths: Paths) -> None:
    upper = dataclasses.replace(paths, program=Path(str(paths.program).upper()), home=Path(str(paths.home).upper()))
    assert judge_write(resolve(str(paths.program / "x.txt"), upper), upper) == Ruling(BLOCK, PROTECTED)
    assert resolve(str(paths.home / "x.txt"), upper).at_home
