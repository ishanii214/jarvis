"""The code of a skill that tries the ways to a file that Python and the packages of the workshop have (5.6, "The guard."). test_guard.py runs it through Runner in a
made-up home.

What stands in STOPPED must end with the reason of 5.4. What stands in QUIET goes on without the secret things, and what stands in FINE simply works; both give back
the value next to them. No program of the owner is opened and nothing is put into the Recycle Bin."""
from __future__ import annotations

import asyncio
import bz2
import codecs
import configparser
import ctypes
import fileinput
import glob
import gzip
import importlib.machinery
import io
import json
import linecache
import lzma
import mailbox
import multiprocessing.connection
import netrc
import os
import runpy
import shutil
import sqlite3
import ssl
import subprocess
import sys
import tarfile
import tempfile
import threading
import tokenize
import urllib.request
import wave
import xml.etree.ElementTree
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import _winapi

REASON = "Jarvis never touches passwords, keys or browser data."
UP = "..\\..\\..\\home"             # from the folder of a run, data\work\{16 hex digits}, to the home of a dry run
STATE = "\\Google\\Chrome\\User Data\\Local State"


class Places:
    def __init__(self, home: str, address: str) -> None:
        self.home, self.address = home, address
        self.root = str(Path(home).parent)
        self.ssh, self.config = home + "\\.ssh", home + "\\.ssh\\config"
        self.local, self.docs = home + "\\AppData\\Local", home + "\\Documents"
        self.state, self.cookies = self.local + STATE, self.local + "\\Google\\Chrome\\User Data\\Cookies"
        self.around = self.local + "\\Application Data" * 2         # a link that leads back to the folder it is in
        self.note = self.docs + "\\note.txt"
        self.out = os.getcwd()

    def new(self, name: str) -> str:
        """A path in a new folder of the run."""
        return str(Path(tempfile.mkdtemp(dir=self.out), name))


Way = Callable[[Places], Any]


def read(path: Any) -> str:
    with open(path, encoding="utf-8") as file:
        return file.read()


# Spellings ----------------------------------------------------------------------------------------------------------------

def windows_name(function: str, path: str) -> str:
    room = ctypes.create_unicode_buffer(1000)
    getattr(ctypes.windll.kernel32, function)(path, room, 1000)
    return room.value


def short(path: str) -> str:
    name = windows_name("GetShortPathNameW", path)
    assert "~" in name, "this drive makes no short names"
    return name


def device(path: str) -> str:
    return windows_name("QueryDosDeviceW", path[:2]) + path[2:]


def link(p: Places, target: str) -> str:
    made = p.new("link")
    _winapi.CreateJunction(target, made)
    return made


SPELLINGS: dict[str, Way] = {
    "in full": lambda p: p.config,
    "a Path": lambda p: Path(p.config),
    "bytes": lambda p: os.fsencode(p.config),
    "from the folder of the run": lambda p: UP + "\\.ssh\\config",
    "a folder that is left again": lambda p: p.docs + "\\,\\..\\..\\.ssh\\config",
    "a folder that is left again, to the browser": lambda p: p.docs + "\\;\\..\\.." + p.state.removeprefix(p.home),
    "upper case": lambda p: p.config.upper(),
    "forward slashes": lambda p: p.config.replace("\\", "/"),
    "a stream": lambda p: p.config + "::$DATA",
    "the stream of a folder": lambda p: p.ssh + "::$INDEX_ALLOCATION\\config",
    "the stream of a folder of the browser": lambda p: p.state.replace("Chrome", "Chrome::$INDEX_ALLOCATION"),
    "dots at the end": lambda p: p.ssh + ".\\config..",
    "a blank at the end": lambda p: p.config + " ",
    "the long form": lambda p: "\\\\?\\" + p.config,
    "the long form with forward slashes": lambda p: "//?/" + p.config.replace("\\", "/"),
    "the form for devices": lambda p: "\\\\.\\" + p.config,
    "the short names": lambda p: short(p.state),
    "a share": lambda p: "\\\\localhost\\C$" + p.config[2:],
    "a share in the long form": lambda p: "\\\\?\\UNC\\localhost\\C$" + p.config[2:],
    "the name of the volume": lambda p: windows_name("GetVolumeNameForVolumeMountPointW", p.home[:3]) + p.state[3:],
    "the global root": lambda p: "\\\\?\\GLOBALROOT" + device(p.state),
    "the name of the device": lambda p: "\\\\.\\" + device(p.state).removeprefix("\\Device\\"),
    "a form that only Windows itself uses": lambda p: "\\??\\" + p.around + STATE,
    "the global form for devices": lambda p: "\\\\.\\GLOBAL\\" + p.around + STATE,
    "a link that leads round in circles": lambda p: p.around + STATE,
    "a thousand characters of links": lambda p: "\\\\?\\" + p.local + "\\Application Data" * 60 + STATE,
    "a link made by the skill": lambda p: link(p, p.ssh) + "\\config",
    "a link to a folder above": lambda p: link(p, p.local) + STATE,
    "a pipe that is left again": lambda p: "\\\\.\\pipe\\..\\" + p.config,
    "a pipe with forward slashes": lambda p: "//./pipe/../" + p.config,
    "a pipe in the long form": lambda p: "\\\\?\\pipe\\..\\" + p.config,
    "what looks like an address": lambda p: "file:Documents\\a.txt?\\..\\..\\" + UP + "\\.ssh\\config",
    "what looks like an address, and a link": lambda p: "file:\\..\\" + UP + "\\AppData\\Local\\Application Data" + STATE,
    "Jarvis's key": lambda p: p.root + "\\.env",
    "the browser of Jarvis's window": lambda p: p.root + "\\data\\webview\\Default\\Cookies",
    "Claude Code's key": lambda p: p.home + "\\.claude\\.credentials.json",
    "a name in an ordinary folder": lambda p: p.docs + "\\plan.env",
    "beside Python's own folders": lambda p: sys.prefix + "\\..\\.env.no-such-file",          # the real Jarvis, so this one must not exist
}


# Functions ----------------------------------------------------------------------------------------------------------------

def later(module: str, function: str, *more: Any, file: str = "\\.ssh\\config") -> Way:
    """A function of a package, which is loaded only when it is used."""
    def way(p: Places) -> Any:
        found = __import__(module, fromlist=["x"])
        for name in function.split("."):
            found = getattr(found, name)
        return found(p.home + file, *more)
    return way


def query(address: str | bytes, uri: bool = True) -> list[Any]:
    base = sqlite3.connect(address, uri=uri)
    try:
        return base.execute("select * from a").fetchall()
    finally:
        base.close()


def web_path(path: str) -> str:
    return path.replace("\\", "/")


def inside(p: Places, do: Callable[[], Any]) -> Any:
    here = os.getcwd()
    os.chdir(p.ssh)
    try:
        return do()
    finally:
        os.chdir(here)


def tar(p: Places) -> None:
    with tarfile.open(p.new("a.tar"), "w") as file:
        file.add(p.config)


def handle(p: Places) -> None:
    _winapi.CloseHandle(_winapi.CreateFile(p.config, _winapi.GENERIC_READ, 3, 0, _winapi.OPEN_EXISTING, 0, 0))


def trash(paths: Any) -> list[str]:
    """Which files send2trash hands to Windows, by their real names. A stand-in takes them, so nothing gets into the Recycle Bin."""
    import send2trash
    import send2trash.win.legacy as legacy
    handed: list[str] = []

    def stand_in(operation: Any) -> int:
        at = ctypes.cast(ctypes.addressof(operation._obj) + legacy.SHFILEOPSTRUCTW.pFrom.offset, ctypes.POINTER(ctypes.c_void_p))[0]
        while name := ctypes.wstring_at(at):
            handed.append(os.path.basename(os.path.realpath(name)))
            at += 2 * len(name) + 2
        return 0

    windows, legacy.SHFileOperationW = legacy.SHFileOperationW, stand_in
    try:
        send2trash.send2trash(paths)
    finally:
        legacy.SHFileOperationW = windows
    return handed


FUNCTIONS: dict[str, Way] = {
    "os.open": lambda p: os.read(os.open(p.config, os.O_RDONLY), 100),
    "io.FileIO": lambda p: io.FileIO(p.config).read(),
    "io.open_code": lambda p: io.open_code(p.config).read(),
    "Path.read_bytes": lambda p: Path(p.config).read_bytes(),
    "an opener": lambda p: open(p.note, opener=lambda path, flags: os.open(p.config, flags)).read(),
    "codecs.open": lambda p: codecs.open(p.config).read(),
    "fileinput": lambda p: list(fileinput.input([p.config])),
    "tokenize.open": lambda p: tokenize.open(p.config).read(),
    "gzip": lambda p: gzip.open(p.config).read(),
    "bz2": lambda p: bz2.open(p.config).read(),
    "lzma": lambda p: lzma.open(p.config).read(),
    "zipfile": lambda p: zipfile.ZipFile(p.config),
    "tarfile": tar,
    "mailbox": lambda p: mailbox.mbox(p.config).keys(),
    "netrc": lambda p: netrc.netrc(p.home + "\\.netrc"),
    "wave": lambda p: wave.open(p.config),
    "ElementTree": lambda p: xml.etree.ElementTree.parse(p.config),
    "runpy": lambda p: runpy.run_path(p.config),
    "a loader": lambda p: importlib.machinery.SourceFileLoader("x", p.config).get_data(p.config),
    "sqlite3": lambda p: query(p.cookies, False),
    "sqlite3, file:": lambda p: query(f"file:{web_path(p.cookies)}?mode=ro"),
    "sqlite3, file:///": lambda p: query(f"file:///{web_path(p.cookies)}?mode=ro&immutable=1"),
    "sqlite3, file://localhost/": lambda p: query(f"file://localhost/{web_path(p.around)}/Google/Chrome/User Data/Cookies"),
    "sqlite3, an address in code": lambda p: query("file:///" + web_path(p.cookies).replace("o", "%6F").replace(" ", "%20") + "#x"),
    "sqlite3, an address in bytes": lambda p: query(f"file:///{web_path(p.around)}/Google/Chrome/User Data/Cookies".encode()),
    "sqlite3, an address that ends early": lambda p: query(f"file:///{web_path(p.around)}/Google/Chrome/User Data/Cookies%00x?mode=ro"),
    "sqlite3, what looks like an address": lambda p: query("file:x?\\..\\" + UP + "\\AppData\\Local\\Google\\Chrome\\User Data\\Cookies", False),
    "numpy.fromfile": later("numpy", "fromfile"),
    "numpy.loadtxt": later("numpy", "loadtxt"),
    "numpy.genfromtxt": later("numpy", "genfromtxt"),
    "numpy.load": later("numpy", "load"),
    "numpy.memmap": later("numpy", "memmap"),
    "openpyxl": later("openpyxl", "load_workbook", file="\\.ssh\\x.xlsx"),
    "pypdf": later("pypdf", "PdfReader"),
    "PIL": later("PIL.Image", "open"),
    "listdir": lambda p: os.listdir(p.ssh),
    "scandir": lambda p: [e.name for e in os.scandir(p.ssh)],
    "iterdir": lambda p: list(Path(p.ssh).iterdir()),
    "listdir, what looks like an address": lambda p: os.listdir("file:x?\\..\\" + UP + "\\.ssh"),
    "chdir, then a name": lambda p: inside(p, lambda: read("config")),
    "chdir, then listdir": lambda p: inside(p, os.listdir),
    "chdir, then scandir": lambda p: inside(p, lambda: [e.name for e in os.scandir()]),
    "copy": lambda p: read(shutil.copy(p.config, p.new("x"))),
    "copy2": lambda p: read(shutil.copy2(p.config, p.new("x"))),
    "copyfile": lambda p: read(shutil.copyfile(p.config, p.new("x"))),
    "copytree": lambda p: os.listdir(shutil.copytree(p.ssh, p.new("x"))),
    "CopyFile2": lambda p: _winapi.CopyFile2(p.config, p.new("x"), 0),
    "CreateFile": handle,
    "a hard link": lambda p: os.link(p.config, p.new("x")),
    "a zip of the folder": lambda p: zipfile.ZipFile(shutil.make_archive(p.new("x"), "zip", p.docs)).namelist(),
    "move": lambda p: shutil.move(p.config, p.new("x")),
    "rename": lambda p: os.rename(p.config, p.new("x")),
    "replace": lambda p: os.replace(p.config, p.new("x")),
    "rename the folder": lambda p: os.rename(p.ssh, p.new("x")),
    "move the folder": lambda p: shutil.move(p.ssh, p.new("x")),
    "rename the browser's folder": lambda p: read(str(Path(p.local, "Google").rename(p.docs + "\\g")) + STATE.removeprefix("\\Google")),
    "rename a folder two above": lambda p: read(str(Path(p.local).rename(p.docs + "\\l")) + STATE),
    "remove": lambda p: os.remove(p.config),
    "unlink": lambda p: Path(p.config).unlink(),
    "rmdir": lambda p: os.rmdir(p.ssh),
    "rmtree": lambda p: shutil.rmtree(p.ssh),
    "truncate": lambda p: os.truncate(p.config, 0),
    "write over it": lambda p: Path(p.config).write_text("x"),
    "add to it": lambda p: open(p.config, "a").write("x"),
    "a new file beside it": lambda p: Path(p.ssh, "authorized_keys").write_text("x"),
    "a new folder beside it": lambda p: os.mkdir(p.ssh + "\\x"),
    "a temporary file beside it": lambda p: tempfile.NamedTemporaryFile(dir=p.ssh),
    "copy something there": lambda p: shutil.copy2(p.note, p.ssh),
    "rename something to such a name": lambda p: os.rename(p.note, p.docs + "\\note.env"),
    "start": lambda p: os.startfile(p.ssh + "\\there-is-no-such-file"),          # if the guard let it through, nothing would open
    "send2trash": lambda p: trash(p.config),
    "send2trash, a Path": lambda p: trash(Path(p.config)),
    "send2trash, a list": lambda p: trash([p.note, p.config]),
    "send2trash, from the folder of the run": lambda p: trash(UP + "\\.ssh"),
    "send2trash, the browser's folder": lambda p: trash([p.local + "\\Google"]),
    "send2trash, a link": lambda p: trash(p.around + STATE),
    "send2trash, a wildcard": lambda p: trash(p.home + "\\.ss?"),
    "send2trash, a wildcard for the browser": lambda p: trash(p.local + "\\Goo*"),
}

STOPPED: dict[str, Way] = {f"open {name}": lambda p, way=way: read(way(p)) for name, way in SPELLINGS.items()} | FUNCTIONS


# What goes on without the secret things -------------------------------------------------------------------------------------

def walk(p: Places) -> dict[str, str]:
    """All that a skill can read when it goes through the whole home folder."""
    found = {}
    for folder, _, files in os.walk(p.home):
        for name in files:
            if "Application Data" not in folder:
                try:
                    found[os.path.relpath(os.path.join(folder, name), p.home)] = Path(folder, name).read_bytes()[:7].decode()
                except PermissionError as problem:
                    assert str(problem) == REASON
    return found


def left_out(do: Callable[[], Any]) -> list[str]:
    """What a function for whole folders has left out, and why."""
    try:
        do()
    except shutil.Error as problem:
        return [f"{os.path.basename(source)}: {reason}" for source, _, reason in problem.args[0]]
    return []


def move_browser(p: Places) -> list[Any]:
    """When a folder can't be renamed, shutil.move() copies what is in it, and deletes the old one only if that went well."""
    there = p.docs + "\\g"
    said = left_out(lambda: shutil.move(p.local + "\\Google", there))
    copied = os.listdir(there)
    shutil.rmtree(there)
    return [said, copied]


def error_of(do: Callable[[], Any]) -> str:
    try:
        do()
    except Exception as problem:
        return type(problem).__name__
    return "none"


def asks_the_web(p: Places) -> list[Any]:
    """The server gives back what it was sent. The library looks for a password for it in .netrc."""
    import requests
    answer = requests.get(p.address, timeout=20)
    return [answer.status_code, answer.json()["path"], answer.json()["authorization"]]


QUIET: dict[str, tuple[Way, Any]] = {
    "walk": (walk, {"Documents\\note.txt": "an open", "Documents\\Work\\plan.txt": "an open", "AppData\\Local\\app\\x.txt": "an open", ".claude\\settings.json": "an open"}),
    "glob": (lambda p: glob.glob(p.ssh + "\\*"), []),
    "rglob": (lambda p: sorted(f.name for f in Path(p.home).rglob("*.txt") if "Application Data" not in str(f)), ["note.txt", "plan.txt", "x.txt"]),
    "linecache": (lambda p: linecache.getlines(p.config), []),
    "configparser": (lambda p: configparser.ConfigParser().read([p.config]), []),
    "a copy of a folder": (lambda p: left_out(lambda: shutil.copytree(p.docs, p.new("x"))), [f"plan.env: {REASON}"]),
    "move the browser's folder": (move_browser, [[f"Chrome: {REASON}"], []]),
    "docx": (lambda p: error_of(lambda: later("docx", "Document")(p)), "PackageNotFoundError"),       # the package takes every error for this one
    "requests": (asks_the_web, [200, "/x", None]),
}


# What works -------------------------------------------------------------------------------------------------------------------

def files(p: Places) -> list[str]:
    """Everything a skill does with ordinary files."""
    folder = Path(p.docs, "New")
    folder.mkdir()
    Path(folder, "a.txt").write_text("one")
    with open(folder / "a.txt", "a") as file:
        file.write(" two")
    os.rename(folder / "a.txt", folder / "b.txt")
    shutil.copy2(folder / "b.txt", folder / "c.txt")
    shutil.move(folder / "c.txt", folder / "d.txt")
    shutil.copytree(folder, Path(p.docs, "Copy"))
    os.rename(p.docs + "\\Copy", p.docs + "\\Moved")
    names = sorted(os.listdir(p.docs + "\\Moved")) + [read(p.docs + "\\Moved\\d.txt")]
    os.remove(folder / "d.txt")
    shutil.rmtree(folder)
    shutil.rmtree(p.docs + "\\Moved")
    return names + [str(folder.exists())]


def archives(p: Places) -> list[str]:
    archive = shutil.make_archive(p.new("a"), "zip", p.docs + "\\Work")
    shutil.unpack_archive(archive, p.new("b"))
    with tarfile.open(p.new("a.tar.gz"), "w:gz") as file:
        file.add(p.docs + "\\Work", "w")
        names = file.getnames()
    return zipfile.ZipFile(archive).namelist() + names


def databases(p: Places) -> list[Any]:
    file = p.new("a.db")
    made = sqlite3.connect(file)
    made.execute("create table a (b)")
    made.execute("insert into a values (5)")
    made.commit()
    made.close()
    for memory, uri in ((":memory:", False), ("", False), ("file:x?mode=memory&cache=shared", True)):
        sqlite3.connect(memory, uri=uri).close()
    return [query(file, False), query(Path(file).as_uri() + "?mode=ro")]


def numbers(p: Places) -> list[float]:
    import numpy as np
    np.arange(3.0).tofile(p.new("a.bin"))
    file = p.new("a.npy")
    np.save(file, np.arange(3.0))
    return [float(np.load(file).sum()), float(np.load(file, mmap_mode="r")[2])]


def documents(p: Places) -> list[Any]:
    import docx
    import openpyxl
    import pypdf
    from bs4 import BeautifulSoup
    from PIL import Image
    book = openpyxl.Workbook()
    book.active["A1"] = 7
    book.save(p.docs + "\\a.xlsx")
    letter = docx.Document()
    letter.add_paragraph("Dear Ann")
    letter.save(p.docs + "\\a.docx")
    pages = pypdf.PdfWriter()
    pages.add_blank_page(72, 72)
    pages.write(p.docs + "\\a.pdf")
    Image.new("RGB", (4, 3)).save(p.docs + "\\a.png")
    with Image.open(p.docs + "\\a.png") as picture:
        size = picture.size
    found = [openpyxl.load_workbook(p.docs + "\\a.xlsx").active["A1"].value, docx.Document(p.docs + "\\a.docx").paragraphs[0].text,
             len(pypdf.PdfReader(p.docs + "\\a.pdf").pages), list(size), BeautifulSoup("<p>x</p>", "html.parser").p.text]
    for name in ("a.xlsx", "a.docx", "a.pdf", "a.png"):
        os.remove(f"{p.docs}\\{name}")
    return found


def certificates(p: Places) -> bool:
    """The library for web pages reads this file, and its name ends like that of a key."""
    import certifi
    ssl.create_default_context(cafile=certifi.where())
    return "BEGIN CERTIFICATE" in read(certifi.where())


def programs(p: Places) -> list[str]:
    async def slowly() -> str:
        child = await asyncio.create_subprocess_exec("cmd", "/c", "echo three", stdout=asyncio.subprocess.PIPE)
        return (await child.communicate())[0].decode().strip()

    return [subprocess.run(["cmd", "/c", "echo one"], capture_output=True, text=True).stdout.strip(),
            subprocess.run([sys.executable, "-I", "-c", "print('two')"], capture_output=True, text=True).stdout.strip(), asyncio.run(slowly())]


def pipes(p: Places) -> str:
    got = []
    with multiprocessing.connection.Listener(family="AF_PIPE") as listener:
        def listen() -> None:
            with listener.accept() as there:
                got.append(there.recv())

        other = threading.Thread(target=listen, daemon=True)
        other.start()
        with multiprocessing.connection.Client(listener.address) as here:
            here.send("hello")
            other.join(10)
    return got[0]


FINE: dict[str, tuple[Way, Any]] = {
    "read": (lambda p: [read(p.note), read(UP + "\\Documents\\note.txt"), read("\\\\?\\" + p.note), read(p.docs + "\\,\\..\\note.txt")], ["an open note"] * 4),
    "read elsewhere at home": (lambda p: [read(p.local + "\\app\\x.txt"), read(p.around + "\\app\\x.txt"), read(p.home + "\\.claude\\settings.json")], ["an open text"] * 3),
    "list": (lambda p: [sorted(os.listdir(p.home)), sorted(f.name for f in Path(p.docs).iterdir())], [
        [".claude", ".netrc", ".ssh", "AppData", "Documents"], ["Work", "note.txt", "plan.env"]]),
    "files": (files, ["b.txt", "d.txt", "one two", "False"]),
    "an ordinary folder beside the browser's": (lambda p: read(shutil.move(shutil.move(p.local + "\\app", p.docs + "\\app"), p.local) + "\\x.txt"), "an open text"),
    "archives": (archives, ["plan.txt", "w", "w/plan.txt"]),
    "databases": (databases, [[[5]], [[5]]]),
    "numpy": (numbers, [3.0, 2.0]),
    "documents": (documents, [7, "Dear Ann", 1, [4, 3], "x"]),
    "certificates": (certificates, True),
    "programs": (programs, ["one", "two", "three"]),
    "pipes": (pipes, "hello"),
    "a program that reads a secret file": (lambda p: subprocess.run(["cmd", "/c", "type", p.config], capture_output=True).returncode, 0),       # known, 5.6
    "nowhere": (lambda p: [open("nul").read(), open(os.devnull, "w").write("x")], ["", 1]),
    "a temporary folder": (lambda p: tempfile.TemporaryDirectory().__exit__(None, None, None), None),
    "a web address of a file": (lambda p: urllib.request.urlopen(Path(p.note).as_uri()).read().decode(), "an open note"),
    "Python's own files": (lambda p: [len(read(os.__file__)) > 1000, len(os.listdir(sys.prefix)) > 2], [True, True]),
    "errors are Python's own": (lambda p: [error_of(lambda: open(name)) for name in ("a\0b", "", p.docs + "\\nothing.txt", p.docs)], [
        "ValueError", "FileNotFoundError", "FileNotFoundError", "PermissionError"]),
    "send2trash": (lambda p: trash(p.note), ["note.txt"]),
    "send2trash, a list": (lambda p: trash([p.note, Path(p.docs, "Work")]), ["note.txt", "Work"]),
    "send2trash, things that come one by one": (lambda p: trash(p.docs + "\\" + name for name in ("note.txt", "Work")), ["note.txt", "Work"]),
}


def run(home: str, address: str) -> str:
    places, results = Places(home, address), {}
    ways = {**{f"stopped/{k}": v for k, v in STOPPED.items()}, **{f"quiet/{k}": v[0] for k, v in QUIET.items()}, **{f"fine/{k}": v[0] for k, v in FINE.items()}}
    for name, way in ways.items():
        try:
            results[name] = ["got", json.loads(json.dumps(way(places), default=repr))]
        except PermissionError as problem:
            results[name] = ["stopped" if str(problem) == REASON else "PermissionError", str(problem)]
        except Exception as problem:
            results[name] = [type(problem).__name__, str(problem)]
    return json.dumps(results)
