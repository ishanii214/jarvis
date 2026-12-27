"""A thread for windows, as pywebview has one, for trying Jarvis's browser window without the rest of the program.

Only for a desktop that nobody sees: see on_desktop.py.
"""
from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any


class GuiThread:
    def __init__(self) -> None:
        import clr
        from webview.util import interop_dll_path

        clr.AddReference("System.Windows.Forms")
        for name in ("Core", "WinForms"):
            clr.AddReference(interop_dll_path(f"Microsoft.Web.WebView2.{name}.dll"))
        from System.Threading import ApartmentState, Thread, ThreadStart

        self._ready = threading.Event()
        self._thread = Thread(ThreadStart(self._run))
        self._thread.SetApartmentState(ApartmentState.STA)
        self._thread.IsBackground = True
        self._thread.Start()
        assert self._ready.wait(20)

    def _run(self) -> None:
        from System.Windows.Forms import Application, Control

        self._control = Control()
        self._control.CreateControl()
        assert self._control.Handle
        self._ready.set()
        Application.Run()

    def post(self, do: Callable[[], None]) -> None:
        from System import Action

        self._control.BeginInvoke(Action(do))

    def do(self, work: Callable[[], Any]) -> Any:
        """Waits for the result."""
        results: list[Any] = []
        done = threading.Event()

        def run() -> None:
            try:
                results.append(work())
            except Exception as error:
                results.append(error)
            done.set()

        self.post(run)
        assert done.wait(30), "the thread of the windows doesn't answer"
        if isinstance(results[0], Exception):
            raise results[0]
        return results[0]

    def end(self) -> None:
        from System.Windows.Forms import Application

        self.post(Application.ExitThread)
        self._thread.Join(5000)
