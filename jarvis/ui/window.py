"""The window: one page in WebView2, which pywebview puts into a form."""

from __future__ import annotations

import contextlib
import ctypes
import threading
import time
import winreg
from collections import deque
from ctypes import wintypes
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psutil

from jarvis import log
from jarvis.ui.bridge import PageApi, PageSender, build_page, make_post

if TYPE_CHECKING:
    from jarvis.app import App
    from jarvis.events import Event
    from jarvis.paths import Environment
    from jarvis.single import SingleInstance

TITLE = "Jarvis"
ICON = Path(__file__).with_name("jarvis.ico")
# Without an identity of its own, the taskbar would show Python's icon.
APP_ID = "Jarvis.Desktop"
WIDTH, HEIGHT = 1120, 740
SMALLEST = (780, 560)
SCREEN_EDGE = 12
BACKGROUND = "#060B12"
# What is left of the browser's menu for the right mouse button. Reload, for one, would lose the conversation.
EDITING = ("undo", "redo", "cut", "copy", "paste", "selectAll")

# Where the installer of WebView2 leaves its version
WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
WEBVIEW2_PLACES = (
    (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\{WEBVIEW2}"),
    (winreg.HKEY_CURRENT_USER, rf"Software\{WEBVIEW2}"),
)

PAGE_SECONDS = 20
MOST_DEATHS = 4
DEATHS_WITHIN = 600

SPI_GETWORKAREA = 0x30
NORMAL_DPI = 96
SW_SHOWNOACTIVATE = 4
SW_RESTORE = 9
FLASHW_TRAY = 0x2
FLASHW_TIMERNOFG = 0xC
DARK_TITLE_BAR = 20
CAPTION_COLOUR = 35
CAPTION_TEXT_COLOUR = 36


class WindowProblem(Exception):
    """The window can't be made."""


class WindowGone(Exception):
    """The window has stopped working and can't be saved."""


def run_window(app: App, env: Environment, single: SingleInstance, minimized: bool) -> None:
    if not webview2_version():
        raise WindowProblem("WebView2 isn't installed")
    ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID))
    window = _Window(app, env, minimized)
    single.on_second_launch(window.come_to_front)
    if single.was_asked:
        window.come_to_front()
    window.run()


def webview2_version() -> str:
    """Empty when this PC doesn't have it."""
    for hive, path in WEBVIEW2_PLACES:
        try:
            with winreg.OpenKey(hive, path) as key:
                return str(winreg.QueryValueEx(key, "pv")[0])
        except OSError:
            continue
    return ""


def call_attention(hwnd: int, show: bool = True) -> None:
    """Lets the window's taskbar button flash until the owner comes to it. show: if it is minimised, it comes back too.

    It never takes the focus: what the owner is typing elsewhere mustn't land on a card.
    """
    user = _user32()
    if show and user.IsIconic(hwnd):
        user.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
    user.FlashWindowEx(ctypes.byref(_Flash(ctypes.sizeof(_Flash), hwnd, FLASHW_TRAY | FLASHW_TIMERNOFG, 0, 0)))


class _Window:
    def __init__(self, app: App, env: Environment, minimized: bool) -> None:
        import webview

        # The page asks Python to open its links. Nothing else may leave it or get into it.
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
        webview.settings["ALLOW_FILE_URLS"] = False
        self._app = app
        self._env = env
        self._minimized = minimized
        self._hwnd = 0
        self._browser: psutil.Process | None = None
        self._has_page = False
        self._is_closing = False
        self._failure: Exception | None = None
        self._deaths: deque[float] = deque(maxlen=MOST_DEATHS)
        self._sender = PageSender(lambda script: self._window.run_js(script))
        width, height = _fitting_size()
        self._window = webview.create_window(
            TITLE,
            html=build_page(),
            js_api=PageApi(make_post(app, self._sender)),
            width=width,
            height=height,
            min_size=SMALLEST,
            background_color=BACKGROUND,
            text_select=True,
            hidden=env.hidden,
        )
        self._window.events.before_show += self._prepare
        self._window.events.closing += self._begin_closing
        app.bus.subscribe(self._sender.push)
        app.bus.subscribe(self._watch)

    def run(self) -> None:
        """Returns when the window has closed."""
        import webview

        webview.start(
            self._start_app, private_mode=False, storage_path=str(self._env.paths.webview), icon=str(ICON)
        )
        # Left to itself, the browser would stay for three more seconds in case another window needs it.
        if self._browser:
            with contextlib.suppress(psutil.Error):
                self._browser.kill()
        if self._failure:
            raise self._failure

    def _start_app(self) -> None:
        """The page comes first. While the brain and the voice load as well, it needs seconds longer."""
        self._app.start(load=False)
        if self._sender.wait_for_page():
            self._app.load()

    def come_to_front(self) -> bool:
        """Jarvis has been started a second time. False: this one is closing, so the other one has to take its place."""
        if self._is_closing:
            return False
        self._minimized = False
        if self._env.hidden:
            return True
        user = _user32()
        if user.IsIconic(self._hwnd):
            user.ShowWindow(self._hwnd, SW_RESTORE)
        user.SetForegroundWindow(self._hwnd)
        return True

    # What follows runs on the window's own thread, up to _begin_closing().

    def _prepare(self) -> None:
        form: Any = self._window.native
        self._hwnd = form.Handle.ToInt64()
        _paint_title_bar(self._hwnd)
        form.webview.CoreWebView2InitializationCompleted += self._browser_started
        form.webview.NavigationStarting += self._page_changes
        if self._minimized:
            # pywebview's own switch for it doesn't work: until the window is shown, Windows takes the state back.
            form.WindowState = type(form.WindowState).Minimized

    def _browser_started(self, sender: Any, args: Any) -> None:
        if args.IsSuccess:
            browser = sender.CoreWebView2
            self._browser = psutil.Process(int(browser.BrowserProcessId))
            browser.Settings.AreDefaultContextMenusEnabled = True
            browser.ContextMenuRequested += _keep_editing
            browser.ProcessFailed += self._process_ended
        elif not self._is_closing:
            self._close_because(WindowProblem(str(args.InitializationException)))

    def _page_changes(self, sender: Any, args: Any) -> None:
        """Lets in Jarvis's own page, which comes first, and no other. pywebview would give any page the functions of
        PageApi, and a file or a link that is dropped on the window would become that page.
        """
        args.Cancel = self._has_page
        self._has_page = True

    def _process_ended(self, sender: Any, args: Any) -> None:
        """Windows ends one of the browser's processes when memory runs out. Without the page's own process, an error page
        of the browser would stand in the window for good.
        """
        kind = str(args.ProcessFailedKind)
        log.event("problem", where="window", ended=kind)
        if kind == "RenderProcessExited":
            self._load_again()
        elif kind == "BrowserProcessExited":
            self._close_because(WindowGone(kind))

    def _load_again(self) -> None:
        self._deaths.append(time.monotonic())
        if len(self._deaths) == MOST_DEATHS and self._deaths[-1] - self._deaths[0] < DEATHS_WITHIN:
            self._close_because(WindowGone("its page has ended again and again"))
            return
        self._sender.page_gone()
        self._has_page = False
        self._window.load_html(build_page())
        threading.Thread(target=self._wait_for_new_page, name="new-page", daemon=True).start()

    def _close_because(self, failure: Exception) -> None:
        if not self._is_closing:
            self._failure = failure
            self._window.native.Close()

    def _begin_closing(self) -> None:
        # Whoever closes the window at once also interrupts the browser's start. That is no failure.
        self._is_closing = True
        self._sender.stop()
        self._app.begin_stop()

    def _wait_for_new_page(self) -> None:
        if not self._sender.wait_for_page(PAGE_SECONDS) and not self._is_closing:
            self._failure = WindowGone("its page didn't come back")
            self._window.destroy()

    def _watch(self, event: Event) -> None:
        kind = event["type"]
        if kind not in ("card", "reminder") or self._env.hidden or _is_in_front(self._hwnd):
            return
        # The window holds the whole conversation, and the owner may be showing others their screen. So it stays away
        # when the reminder can be heard.
        call_attention(self._hwnd, show=kind == "card" or not self._app.will_be_heard)


def _is_in_front(hwnd: int) -> bool:
    user = _user32()
    # When there is no other window that could take its place, a minimised one stays the foreground window.
    return user.GetForegroundWindow() == hwnd and not user.IsIconic(hwnd)


def _keep_editing(sender: Any, args: Any) -> None:
    entries = args.MenuItems
    for place in reversed(range(entries.Count)):
        if entries[place].Name not in EDITING:
            entries.RemoveAt(place)
    if not entries.Count:
        # There is nothing to choose from, so no menu appears.
        args.Handled = True


class _Flash(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.UINT),
        ("window", wintypes.HWND),
        ("flags", wintypes.DWORD),
        ("count", wintypes.UINT),
        ("timeout", wintypes.DWORD),
    ]


def _user32() -> ctypes.WinDLL:
    user = ctypes.WinDLL("user32")
    for name in ("IsIconic", "SetForegroundWindow"):
        getattr(user, name).argtypes = [wintypes.HWND]
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user.FlashWindowEx.argtypes = [ctypes.POINTER(_Flash)]
    user.GetForegroundWindow.restype = wintypes.HWND
    return user


def _fitting_size() -> tuple[int, int]:
    """The usual size, or less on a small screen, where the input line would lie behind the taskbar."""
    user = _user32()
    # pywebview does the same a little later. Before it, Windows gives sizes for another scale.
    user.SetProcessDPIAware()
    area = wintypes.RECT()
    if not user.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(area), 0):
        log.event("problem", where="screen-size")
        return WIDTH, HEIGHT
    scale = user.GetDpiForSystem() / NORMAL_DPI
    free_width = int((area.right - area.left) / scale) - 2 * SCREEN_EDGE
    free_height = int((area.bottom - area.top) / scale) - 2 * SCREEN_EDGE
    return max(SMALLEST[0], min(WIDTH, free_width)), max(SMALLEST[1], min(HEIGHT, free_height))


def _paint_title_bar(hwnd: int) -> None:
    """Gives the title bar the colours of the page. An older Windows ignores what it doesn't know."""
    window_manager = ctypes.WinDLL("dwmapi")
    window_manager.DwmSetWindowAttribute.argtypes = [
        wintypes.HWND,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    for attribute, value in (
        (DARK_TITLE_BAR, 1),
        (CAPTION_COLOUR, 0x120B06),
        (CAPTION_TEXT_COLOUR, 0xBAA993),
    ):
        setting = ctypes.c_int(value)
        window_manager.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(setting), ctypes.sizeof(setting))
