"""Starts a program on a desktop of its own, where nobody sees its windows and where it can't reach the owner's.

As a program: on_desktop.py <seconds> <script> [arguments]. It prints what the script writes. When the script or its time
is over, everything it has started ends. All of it together gets at most 900 MB, and the processor only when nobody else
wants it.
"""
from __future__ import annotations

import ctypes
import msvcrt
import os
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

DESKTOP = "JarvisTests"
ALL_RIGHTS = 0x10000000
CREATE_SUSPENDED = 0x4
CREATE_NO_WINDOW = 0x08000000
USE_HANDLES = 0x100
EXTENDED_LIMITS = 9
KILL_ON_JOB_CLOSE, LIMIT_PRIORITY, LIMIT_MEMORY = 0x2000, 0x20, 0x200
BELOW_NORMAL = 0x4000
MOST_BYTES = 900 * 1024**2

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32.CreateDesktopW.restype = wintypes.HANDLE
_user32.CreateDesktopW.argtypes = [
    wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p
]
_user32.CloseDesktop.argtypes = [wintypes.HANDLE]
_kernel32.CreateJobObjectW.restype = wintypes.HANDLE
_kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
_kernel32.QueryInformationJobObject.argtypes = [
    wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p
]
_kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
_kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_kernel32.ResumeThread.argtypes = [wintypes.HANDLE]
_kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class _Startup(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("reserved", wintypes.LPWSTR), ("desktop", wintypes.LPWSTR), ("title", wintypes.LPWSTR),
        ("place", wintypes.DWORD * 4), ("signs", wintypes.DWORD * 2), ("fill", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("show", wintypes.WORD), ("more", wintypes.WORD), ("more_at", ctypes.c_void_p),
        ("stdin", wintypes.HANDLE), ("stdout", wintypes.HANDLE), ("stderr", wintypes.HANDLE),
    ]


class _Started(ctypes.Structure):
    _fields_ = [("process", wintypes.HANDLE), ("thread", wintypes.HANDLE), ("pid", wintypes.DWORD), ("tid", wintypes.DWORD)]


def run_hidden(args: list[str], seconds: float, environment: dict[str, str] | None = None) -> tuple[int | None, str, int]:
    """The exit code, or None when the time was over, what it has written, and the most memory it had, in bytes."""
    desktop = _user32.CreateDesktopW(DESKTOP, None, None, 0, ALL_RIGHTS, None)
    if not desktop:
        raise OSError(f"no desktop: {ctypes.get_last_error()}")
    job = _new_job()
    try:
        with tempfile.TemporaryFile() as out:
            handle = msvcrt.get_osfhandle(out.fileno())
            os.set_handle_inheritable(handle, True)
            startup = _Startup(desktop=DESKTOP, flags=USE_HANDLES, stdout=handle, stderr=handle)
            startup.size = ctypes.sizeof(_Startup)
            started = _Started()
            line = ctypes.create_unicode_buffer(subprocess.list2cmdline(args))
            block = _as_block(environment) if environment else None
            if not _kernel32.CreateProcessW(
                None, line, None, None, True, CREATE_SUSPENDED | CREATE_NO_WINDOW | (0x400 if block else 0), block, None,
                ctypes.byref(startup), ctypes.byref(started),
            ):
                raise OSError(f"not started: {ctypes.get_last_error()}")
            _kernel32.AssignProcessToJobObject(job, started.process)
            _kernel32.ResumeThread(started.thread)
            is_over = _kernel32.WaitForSingleObject(started.process, int(seconds * 1000)) == 0
            code = wintypes.DWORD()
            _kernel32.GetExitCodeProcess(started.process, ctypes.byref(code))
            _kernel32.TerminateJobObject(job, 1)
            _kernel32.CloseHandle(started.thread)
            _kernel32.CloseHandle(started.process)
            time.sleep(0.2)
            out.seek(0)
            return (code.value if is_over else None), out.read().decode("utf-8", "replace"), _most_used(job)
    finally:
        _kernel32.CloseHandle(job)
        _user32.CloseDesktop(desktop)


def _as_block(environment: dict[str, str]) -> ctypes.Array[ctypes.c_wchar]:
    return ctypes.create_unicode_buffer("\0".join(f"{name}={value}" for name, value in environment.items()) + "\0")


def _most_used(job: int) -> int:
    """The most memory that everything in it had at the same time, in bytes."""
    limits = (ctypes.c_ubyte * 144)()
    _kernel32.QueryInformationJobObject(job, EXTENDED_LIMITS, limits, ctypes.sizeof(limits), None)
    return ctypes.c_uint64.from_buffer(limits, 136).value


def _new_job() -> int:
    """When this program ends early, everything in the job ends too."""
    job = _kernel32.CreateJobObjectW(None, None)
    # The places are those in JOBOBJECT_EXTENDED_LIMIT_INFORMATION.
    limits = (ctypes.c_ubyte * 144)()
    ctypes.c_uint32.from_buffer(limits, 16).value = KILL_ON_JOB_CLOSE | LIMIT_PRIORITY | LIMIT_MEMORY
    ctypes.c_uint32.from_buffer(limits, 56).value = BELOW_NORMAL
    ctypes.c_uint64.from_buffer(limits, 120).value = MOST_BYTES
    if not _kernel32.SetInformationJobObject(job, EXTENDED_LIMITS, limits, ctypes.sizeof(limits)):
        raise OSError(f"no job: {ctypes.get_last_error()}")
    return job


if __name__ == "__main__":
    limit, script, *rest = sys.argv[1:]
    command = [sys.executable, "-X", "utf8", "-u", str(Path(script).resolve()), *rest]
    exit_code, written, most = run_hidden(command, float(limit))
    sys.stdout.reconfigure(encoding="utf-8")
    print(written, end="")
    print(f"(at most {most / 1024**2:.0f} MB{', and its time was over' if exit_code is None else ''})")
    sys.exit(1 if exit_code is None else exit_code)
