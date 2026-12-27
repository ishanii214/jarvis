"""The real page in a real window that lies outside the screen and doesn't take the focus. For F14 and F18, which a hidden window can't show.

Run as a program. It prints "ready {handle}" and then takes one command per line: state {name}, minimize, attention, quietly, quit."""
from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path


WM_SYSCOMMAND = 0x0112
SC_MINIMIZE = 0xF020


class Api:
    """The page's eleven methods. Nothing is behind them."""

    def ready(self) -> None: ...
    def send_text(self, text: str) -> None: ...
    def stop(self) -> None: ...
    def stop_power(self) -> None: ...
    def answer_card(self, number: str, choice: str) -> None: ...
    def set_mic(self, on: bool) -> None: ...
    def set_voice(self, on: bool) -> None: ...
    def new_conversation(self) -> None: ...
    def open_link(self, url: str) -> None: ...
    def open_key_page(self) -> None: ...
    def save_key(self, key: str) -> None: ...


def main(folder: str) -> None:
    import webview

    from jarvis.ui.bridge import build_page
    from jarvis.ui.window import call_attention
    user = ctypes.WinDLL("user32")
    user.GetForegroundWindow.restype = wintypes.HWND
    title = f"Jarvis test {os.getpid()}"
    window = webview.create_window(title, html=build_page("blue"), js_api=Api(), width=1120, height=740, x=-6000, y=100, focus=False, background_color="#060B12")

    def work() -> None:
        window.events.loaded.wait(60)
        user.FindWindowW.restype = wintypes.HWND
        handle = user.FindWindowW(None, title)
        print("ready", handle, flush=True)
        for line in sys.stdin:
            command, _, rest = line.strip().partition(" ")
            if command == "state":
                window.evaluate_js(f"jarvis.receive([{json.dumps({'type': 'state', 'state': rest, 'word': rest, 'hint': ''})}])")
            elif command == "minimize":
                # As it is for the owner: the window was the active one until its button put it away, and now another one is in front.
                # A new program that was never active may come to the front once, whatever it calls. This takes the keyboard for a moment.
                user.SetForegroundWindow(wintypes.HWND(handle))
                time.sleep(0.3)
                user.PostMessageW(wintypes.HWND(handle), WM_SYSCOMMAND, SC_MINIMIZE, 0)
                # Without another window that can come to the front, this one stays there, although it is minimised.
                until = time.monotonic() + 5
                while time.monotonic() < until and (not user.IsIconic(wintypes.HWND(handle)) or user.GetForegroundWindow() in (handle, None)):
                    time.sleep(0.01)
                time.sleep(0.7)
            elif command in ("attention", "quietly"):
                before, was_minimised = user.GetForegroundWindow(), bool(user.IsIconic(wintypes.HWND(handle)))
                call_attention(handle) if command == "attention" else call_attention(handle, show=False)
                time.sleep(0.5)
                print(json.dumps({"minimised": [was_minimised, bool(user.IsIconic(wintypes.HWND(handle)))], "same": user.GetForegroundWindow() == before}), flush=True)
                continue
            elif command == "quit":
                break
            print("done", flush=True)
        os._exit(0)

    threading.Thread(target=work, daemon=True).start()
    webview.start(private_mode=False, storage_path=folder)
    os._exit(0)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    main(sys.argv[1])
