"""Python loads this by itself in every trial run, because program.switches() puts this folder into PYTHONPATH.

A new window takes the keyboard, even one that is only shown for a moment to load its page, and the owner may be typing elsewhere.
When the framework sets these two properties, .NET moves the window with a call that also makes it active, so they are left out here.
And before the framework shows the window, it is shown without becoming active, so that nothing is left to do.
Switches of its own:
TRIAL_COLD={seconds}    the import of the SDK takes that much longer, as after a cold start (2.5)
TRIAL_WITHOUT={names}   these packages can't be imported
TRIAL_LOADED={file}     what the program has loaded, and from where, which files in its folder it has opened, and what NumPy was told about threads when it was
                        loaded, is written there whenever a file `{file}.now` turns up
TRIAL_MENU={file}       from the moment on when a file `{file}.now` turns up, what is left in every menu of the right mouse button is added there, one line for
                        each, and the menu itself doesn't appear on the owner's screen"""
import ctypes
import importlib.machinery
import json
import os
import re
import sys
import threading
import time

SW_SHOWNOACTIVATE = 4
SW_SHOWMINNOACTIVE = 7
WITHOUT = os.environ.get("TRIAL_WITHOUT", "").split(",")
# Where the libraries are, and where the code is. A copy of Jarvis may use the libraries of another.
FOLDERS = {os.path.dirname(folder).lower() + os.sep for folder in (sys.prefix, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))}


def open_devtools():
    """WebView2 leaves the variable with its switches unread in a process that runs as an administrator, as on the machines of GitHub. pywebview gives it the port
    in another way, which always counts."""
    port = re.search(r"--remote-debugging-port=(\d+)", os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", ""))
    if port:
        sys.modules["webview"].settings["REMOTE_DEBUGGING_PORT"] = int(port[1])


def stay_behind(winforms):
    class Behind(winforms.BrowserView.BrowserForm):
        MinimumSize = property(lambda self: None, lambda self, size: None)
        TopMost = property(lambda self: False, lambda self, on: None)

        def Show(self):
            # Windows has no call for a window that fills the screen without becoming active. Only a trial run on a desktop of its own shows one.
            if str(self.WindowState) != "Maximized":
                how = SW_SHOWMINNOACTIVE if str(self.WindowState) == "Minimized" else SW_SHOWNOACTIVATE
                ctypes.WinDLL("user32").ShowWindow(ctypes.c_void_p(self.Handle.ToInt64()), how)
            super().Show()

    winforms.BrowserView.BrowserForm = Behind


class Finder:
    def find_spec(self, name, path=None, target=None):
        if name in WITHOUT:
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        if name != "webview.platforms.winforms" and not (name == "anthropic" and "TRIAL_COLD" in os.environ):
            return None
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        load = spec.loader.exec_module

        def exec_module(module):
            if name == "anthropic":
                time.sleep(float(os.environ["TRIAL_COLD"]))
            load(module)
            if name != "anthropic":
                stay_behind(module)
                open_devtools()

        spec.loader.exec_module = exec_module
        return spec


def look(module):
    """Where a module says that it is from, and its version."""
    spec, version = getattr(module, "__spec__", None), getattr(module, "__version__", None)
    return {"file": getattr(module, "__file__", None), "path": [str(p) for p in getattr(module, "__path__", None) or []], "package": getattr(module, "__package__", None),
            "origin": getattr(spec, "origin", None), "version": version if isinstance(version, str) else None}


def write_down(file):
    opened, threads = set(), []

    def watch(event, args):
        if event == "open" and isinstance(args[0], str):
            opened.update(args[0].lower()[len(folder):] for folder in FOLDERS if args[0].lower().startswith(folder))
        elif event == "import" and not threads and args[0] == "numpy":
            threads.append(os.environ.get("OPENBLAS_NUM_THREADS"))

    def answer():
        while True:
            time.sleep(0.2)
            if os.path.exists(f"{file}.now"):
                known = {"opened": sorted(opened), "modules": {name: look(module) for name, module in sorted(sys.modules.items())}, "threads": threads}
                with open(f"{file}.part", "w", encoding="utf-8") as out:
                    json.dump(known, out)
                os.replace(f"{file}.part", file)
                os.remove(f"{file}.now")

    sys.addaudithook(watch)
    threading.Thread(target=answer, name="trial", daemon=True).start()


def watch_menus(file):
    def watch():
        while not os.path.exists(f"{file}.now"):
            time.sleep(0.1)
        import webview
        from System import Action
        form = webview.windows[0].native

        def asked(sender, args):
            left = {"names": [str(args.MenuItems[n].Name) for n in range(args.MenuItems.Count)], "none": bool(args.Handled)}
            args.Handled = True
            with open(file, "a", encoding="utf-8") as out:
                out.write(json.dumps(left) + "\n")

        def last_in_line():
            form.webview.CoreWebView2.ContextMenuRequested += asked

        form.Invoke(Action(last_in_line))
        os.remove(f"{file}.now")

    threading.Thread(target=watch, name="trial", daemon=True).start()


sys.meta_path.insert(0, Finder())
if "TRIAL_LOADED" in os.environ:
    write_down(os.environ["TRIAL_LOADED"])
if "TRIAL_MENU" in os.environ:
    watch_menus(os.environ["TRIAL_MENU"])
