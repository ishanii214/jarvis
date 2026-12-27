"""The clipboard of Windows itself, but not the owner's: the tests run on a window station of their own, and each of those has a clipboard."""
from __future__ import annotations

import subprocess
import sys

from helpers import PROGRAM

CHILD = r'''
import ctypes
import sys
import threading
from ctypes import wintypes

user = ctypes.WinDLL("user32", use_last_error=True)
user.CreateWindowStationW.restype = user.CreateDesktopW.restype = wintypes.HANDLE
user.CreateWindowStationW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
user.SetProcessWindowStation.argtypes = user.SetThreadDesktop.argtypes = [wintypes.HANDLE]
user.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPVOID, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
if not user.SetProcessWindowStation(user.CreateWindowStationW(None, 0, 0x37F, None)):
    sys.exit("no window station")
if not user.SetThreadDesktop(user.CreateDesktopW("jarvis-test", None, None, 0, 0x10000000, None)):
    sys.exit("no desktop")

from jarvis.pc.base import PcProblem
from jarvis.pc.windows import WindowsPc

pc = WindowsPc.__new__(WindowsPc)
user.OpenClipboard(None)
user.EmptyClipboard()
user.CloseClipboard()
assert pc.clipboard_text() is None
for text, wanted in {
    "Hello": "Hello", "नमस्ते 👋\nSee you at 5.": "नमस्ते 👋\r\nSee you at 5.", "a\r\nb\nc": "a\r\nb\r\nc", "one\0two": "onetwo",
    "\ud83d alone": "? alone", "x" * 1_000_000: "x" * 1_000_000,
}.items():
    pc.copy_text(text)
    assert pc.clipboard_text() == wanted, ascii(text[:40])

# For Word: the numbers at the beginning say where the pieces are, counted in bytes.
html = "<div><h3>नमस्ते</h3><p>Tom &amp; Jerry</p></div>"
pc.copy_text("plain", html)
assert pc.clipboard_text() == "plain"
kernel = ctypes.WinDLL("kernel32")
user.GetClipboardData.restype = kernel.GlobalLock.restype = ctypes.c_void_p
kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = [ctypes.c_void_p]
user.OpenClipboard(None)
memory = user.GetClipboardData(user.RegisterClipboardFormatW("HTML Format"))
data = ctypes.string_at(kernel.GlobalLock(memory))
kernel.GlobalUnlock(memory)
user.CloseClipboard()
places = dict(line.split(":") for line in data.decode().splitlines()[:5])
whole = data[int(places["StartHTML"]):int(places["EndHTML"])]
assert whole.startswith(b"<html><body>") and whole.endswith(b"</body></html>") and data.endswith(whole)
assert data[int(places["StartFragment"]):int(places["EndFragment"])].decode() == html
pc.copy_text("x" * 1_000_000)
user.OpenClipboard(None)
assert not user.GetClipboardData(user.RegisterClipboardFormatW("HTML Format")), "nothing is left of the text before"
user.CloseClipboard()

said = []
def in_between():
    try:
        pc.copy_text("too late")
    except PcProblem as problem:
        said.append(str(problem))
user.OpenClipboard(None)
other = threading.Thread(target=in_between)
other.start()
other.join()
user.CloseClipboard()
assert said == ["Another program is using the clipboard right now."] and len(pc.clipboard_text()) == 1_000_000
print("fine")
'''


def test_copying_and_reading() -> None:
    done = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", CHILD], cwd=PROGRAM, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.stdout.strip() == "fine", done.stderr
