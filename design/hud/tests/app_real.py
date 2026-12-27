r"""Asks the web app a few things without a window, prints what it answers and what that cost, and keeps a picture of each answer.

    python tests\app_real.py {folder for the pictures} ["Another question" ...]

With ANTHROPIC_API_KEY in its environment the real Claude answers, which costs a few cents for each question. Without it the
stand-in does. The key goes to Anthropic only: app_server.py puts it into the requests, and the page never has it."""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

from app_page import idle, open_app, say
from app_server import AppServer
from devtools import HeadlessEdge

ASKED = (
    "Who are you, and what can you do on this phone?",
    "आज कौन सा दिन है, और परसों कौन सी तारीख़ होगी?",
    "Kal subah 9 baje doctor ke paas jaana hai, calendar mein daal do",
    "WhatsApp Mum on +919876543210 that I'm on my way",
    "What's the weather like in Delhi right now?",
    "Set a timer for ten minutes, for the tea",
    "Remember that I drink my tea without sugar",
)


def main() -> None:
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    key = os.environ.pop("ANTHROPIC_API_KEY", "")
    print("The real Claude answers." if key else "The stand-in answers.", flush=True)
    with AppServer(real_key=key) as server, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as place:
        edge = HeadlessEdge(Path(place))
        try:
            page = open_app(edge, server, looks=True)
            for number, words in enumerate(sys.argv[2:] or ASKED, 1):
                begun = time.monotonic()
                say(page, words)
                idle(page, 180)
                seconds = time.monotonic() - begun
                answer = page.run("[...document.querySelectorAll('.reply')].at(-1).innerText")
                waiting = page.run("document.querySelector('#ready').innerText")
                print(f"\n> {words}\n{answer}\n{f'[Waiting for a touch] {waiting}' if waiting else ''}\n({seconds:.1f} s)", flush=True)
                page.screenshot(folder / f"{number}.png")
            page.click("#settings")
            page.wait("document.querySelector('#panel').open")
            print("\n" + page.run("[...document.querySelectorAll('#panel p')].at(-1).innerText"), flush=True)
        finally:
            edge.close()


if __name__ == "__main__":
    main()
