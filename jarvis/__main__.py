"""Starts Jarvis: in its window, with --text as a chat in the console, or with --check to see whether all is well.

Windows' own start at sign-in adds --minimized (jarvis.pc.startup). It is the window, only out of the owner's way.
"""

from __future__ import annotations

import ctypes
import faulthandler
import io
import os
import signal
import sys
import time
import warnings
from typing import TYPE_CHECKING

from jarvis import log
from jarvis.paths import SwitchProblem, make_folders, read_environment

if TYPE_CHECKING:
    from jarvis.app import App
    from jarvis.paths import Environment, Paths
    from jarvis.single import SingleInstance

USAGE = "Usage: python -m jarvis [--text | --check]"
WINDOW, TEXT, CHECK = "", "--text", "--check"
MINIMIZED = "--minimized"
WRONG_USE = 2

CANT_WRITE = (
    "Jarvis can't write to its folder, {root}. Move Jarvis to a folder of your own, or free some disk space, then start "
    "it again."
)
NO_WINDOW = (
    'Jarvis couldn\'t open its window. Install "Microsoft Edge WebView2 Runtime" from Microsoft\'s website, then start '
    "Jarvis again. The details are in {log}."
)
WINDOW_GONE = "Jarvis's window has stopped working. Start Jarvis again."
CANT_START = "Jarvis couldn't start. The details are in {log}."
NOT_ANSWERING = (
    "Jarvis is already running but isn't answering. Restart the PC, or end 'pythonw' in Task Manager, then start it again."
)
IN_ITS_WINDOW = "Jarvis is already running in its own window. Close that first."

# The SDK would use these, and send the owner's words and key somewhere else.
UNWANTED_VARIABLES = ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_CUSTOM_HEADERS")

# Even a busy PC needs less. After so many seconds a start may be standing still, and then it has to show where.
LONGEST_START = 60

MB_ICONERROR = 0x10
MB_SETFOREGROUND = 0x10000


def main(argv: list[str]) -> int:
    if argv not in ([], [MINIMIZED], [TEXT], [CHECK]):
        print(USAGE, file=sys.stderr)
        return WRONG_USE
    minimized = argv == [MINIMIZED]
    mode = argv[0] if argv and not minimized else WINDOW
    is_silent = mode != WINDOW or os.environ.get("JARVIS_HIDDEN", "").strip() == "1"
    try:
        env = read_environment(os.environ)
    except SwitchProblem as problem:
        return _give_up(str(problem), is_silent)
    for name in UNWANTED_VARIABLES:
        os.environ.pop(name, None)
    # NumPy would reserve 235 MB for threads that nothing here needs.
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    # What a library doesn't like about one of the owner's files is nothing to show in the console.
    warnings.simplefilter("ignore")
    has_terminal = sys.stderr is not None and sys.stderr.isatty()
    try:
        make_folders(env.paths)
        _prepare_streams(env.paths)
        log.start_logging(env.paths, to_console=mode == WINDOW and has_terminal)
    except OSError:
        # The check goes on, because its first line is about this.
        if mode != CHECK:
            return _give_up(CANT_WRITE.format(root=env.paths.root), is_silent)
    if mode == CHECK:
        from jarvis.check import run_check

        return run_check(env)
    return _run(env, mode, is_silent, minimized)


def _run(env: Environment, mode: str, is_silent: bool, minimized: bool) -> int:
    from jarvis.single import SingleInstance

    single = SingleInstance(env.paths.root)
    place = single.acquire()
    if place != "first" and mode == TEXT:
        print(IN_ITS_WINDOW, file=sys.stderr)
        return WRONG_USE
    if place == "shown":
        return 0
    if place == "stuck":
        return _give_up(NOT_ANSWERING, is_silent)
    if mode == WINDOW:
        # The window takes longer than an impatient owner. Only a start that seems to stand still gives no answer.
        latest = time.monotonic() + LONGEST_START
        single.on_second_launch(lambda: time.monotonic() < latest)
    app: App | None = None
    problem = ""
    try:
        from jarvis.packed import use_pack

        pack = use_pack(env.paths.pack)
        from jarvis.app import App

        app = App(env, window=mode == WINDOW, pack=pack)
        if mode == TEXT:
            from jarvis.console import run_console

            return run_console(app)
        problem = _run_window(app, env, single, minimized)
    except Exception:
        log.error("main")
        problem = CANT_START.format(log=log.log_file(env.paths))
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if app:
            app.begin_stop()
            app.finish_stop()
        single.release()
        log.stop_logging()
    # Not earlier, because the owner may start Jarvis again before closing the message.
    return _give_up(problem, is_silent) if problem else 0


def _run_window(app: App, env: Environment, single: SingleInstance, minimized: bool) -> str:
    """Returns when the window has closed. If it couldn't be otherwise, the text says what has happened."""
    from jarvis.ui.window import WindowGone, WindowProblem, run_window

    # This writes down what every thread is doing, from outside of Python, so also when nothing in Python goes on. The
    # page tells the owner.
    faulthandler.dump_traceback_later(LONGEST_START, file=sys.stderr)
    app.on_loaded = faulthandler.cancel_dump_traceback_later
    try:
        run_window(app, env, single, minimized)
    except WindowProblem:
        log.error("window")
        return NO_WINDOW.format(log=log.log_file(env.paths))
    except WindowGone as gone:
        log.event("problem", where="window", gone=str(gone))
        return WINDOW_GONE
    return ""


def _prepare_streams(paths: Paths) -> None:
    """pythonw has no output streams, and libraries that print would fail."""
    if sys.stdout is None or sys.stderr is None:
        file = log.console_file(paths)
        is_big = file.exists() and file.stat().st_size > log.MAX_BYTES
        stream = open(file, "w" if is_big else "a", encoding="utf-8", errors="replace", buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _give_up(text: str, is_silent: bool) -> int:
    if is_silent:
        print(text, file=sys.stderr)
    else:
        ctypes.WinDLL("user32").MessageBoxW(None, text, "Jarvis", MB_ICONERROR | MB_SETFOREGROUND)
    return 1


def _end_process(code: int) -> None:
    """Ends this process at once, whatever its threads are doing.

    Some programs put a library of theirs into every process with a window, and it can crash while Windows shuts the
    process down in the normal way. TerminateProcess leaves that part out, so the exit code stays the right one.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (AttributeError, OSError, ValueError):
            pass
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    kernel.TerminateProcess(kernel.GetCurrentProcess(), code)


if __name__ == "__main__":
    _end_process(main(sys.argv[1:]))
