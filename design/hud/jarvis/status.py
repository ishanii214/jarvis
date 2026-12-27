"""The state of the PC: for the status line, and for the tool that reports it."""

from __future__ import annotations

import ctypes
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator
from ctypes import wintypes
from datetime import datetime

import psutil

from jarvis import log
from jarvis.events import Event

EVERY = 2.0
FIRST_CPU_SECONDS = 0.2
GIGABYTE = 1024**3
NO_BATTERY = 128
UNKNOWN = 255
NO_IDEA = 0xFFFFFFFF
ALL_PROCESSES = 5
BUFFER_TOO_SMALL = 0xC0000004
ROOM_FOR_NEW_ONES = 64 * 1024
TICKS = 10_000_000  # in a second


class _PowerStatus(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", wintypes.DWORD),
        ("BatteryFullLifeTime", wintypes.DWORD),
    ]


class _Name(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.USHORT),
        ("MaximumLength", wintypes.USHORT),
        ("Buffer", ctypes.c_void_p),
    ]


class _Process(ctypes.Structure):
    """The first part of SYSTEM_PROCESS_INFORMATION."""

    _fields_ = [
        ("NextEntryOffset", wintypes.ULONG),
        ("NumberOfThreads", wintypes.ULONG),
        ("Reserved1", ctypes.c_byte * 24),
        ("CreateTime", ctypes.c_longlong),
        ("UserTime", ctypes.c_longlong),
        ("KernelTime", ctypes.c_longlong),
        ("ImageName", _Name),
        ("BasePriority", wintypes.LONG),
        ("UniqueProcessId", wintypes.HANDLE),
        ("Reserved2", ctypes.c_void_p),
        ("HandleCount", wintypes.ULONG),
        ("SessionId", wintypes.ULONG),
        ("Reserved3", ctypes.c_void_p),
        ("PeakVirtualSize", ctypes.c_size_t),
        ("VirtualSize", ctypes.c_size_t),
        ("Reserved4", wintypes.ULONG),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
    ]


def battery() -> tuple[int, bool] | None:
    """Percent and whether it is charging, or None for a PC without a battery."""
    found = _PowerStatus()
    if not ctypes.WinDLL("kernel32").GetSystemPowerStatus(ctypes.byref(found)):
        return None
    if found.BatteryFlag & NO_BATTERY or found.BatteryLifePercent == UNKNOWN:
        return None
    return found.BatteryLifePercent, found.ACLineStatus == 1


def battery_seconds() -> int | None:
    """How long it will last, or None while Windows doesn't know."""
    found = _PowerStatus()
    if not ctypes.WinDLL("kernel32").GetSystemPowerStatus(ctypes.byref(found)) or found.BatteryLifeTime == NO_IDEA:
        return None
    return found.BatteryLifeTime


def memory() -> tuple[float, float]:
    """Gigabytes in use and in total."""
    found = psutil.virtual_memory()
    return (found.total - found.available) / GIGABYTE, found.total / GIGABYTE


def memory_by_program() -> Counter[str]:
    """Bytes in use for each file name, processes of the same name added up."""
    used: Counter[str] = Counter()
    for name, process in _processes():
        used[name] += process.WorkingSetSize
    return used


def processor_use(seconds: float) -> tuple[float, Counter[str]]:
    """Percent of the whole processor that is in use while this function waits: by everything, and for each file name."""
    before = _processor_times()
    began = time.monotonic()
    percent = psutil.cpu_percent(seconds)
    after = _processor_times()
    whole = (time.monotonic() - began) * TICKS * (psutil.cpu_count() or 1)
    used: Counter[str] = Counter()
    for (process, name), ticks in after.items():
        used[name] += 100 * (ticks - before.get((process, name), 0)) / whole
    return percent, used


def _processor_times() -> dict[tuple[tuple[int, int], str], int]:
    # Windows gives the number of a process that has ended to a new one.
    return {
        ((process.UniqueProcessId, process.CreateTime), name): process.UserTime + process.KernelTime
        for name, process in _processes()
    }


def _processes() -> Iterator[tuple[str, _Process]]:
    """All of them at once. psutil would ask Windows about one at a time, which takes about two seconds."""
    ask = ctypes.WinDLL("ntdll").NtQuerySystemInformation
    ask.restype = wintypes.ULONG
    found, size = ctypes.create_string_buffer(0), wintypes.ULONG()
    while (answer := ask(ALL_PROCESSES, found, wintypes.ULONG(len(found)), ctypes.byref(size))) == BUFFER_TOO_SMALL:
        found = ctypes.create_string_buffer(size.value + ROOM_FOR_NEW_ONES)
    if answer:
        raise OSError("Windows doesn't list its processes.")
    at = 0
    while True:
        process = _Process.from_buffer(found, at)
        if process.ImageName.Buffer:
            yield ctypes.wstring_at(process.ImageName.Buffer, process.ImageName.Length // 2), process
        if not process.NextEntryOffset:
            return
        at += process.NextEntryOffset


def money(dollars: float) -> str:
    if 0 < dollars < 0.01:
        return "under $0.01"
    return f"${dollars:.2f}"


class StatusLine:
    """Sends the texts of the status line every two seconds."""

    def __init__(self, emit: Callable[[Event], None], cost: Callable[[], float]) -> None:
        self._emit = emit
        self._cost = cost
        self._stopping = threading.Event()
        self.threads = (threading.Thread(target=self._run, name="status", daemon=True),)

    def start(self) -> None:
        self.threads[0].start()

    def stop(self) -> None:
        self._stopping.set()

    def _run(self) -> None:
        cpu = psutil.cpu_percent(FIRST_CPU_SECONDS)
        while not self._stopping.is_set():
            try:
                self._emit(self._now(cpu))
            except Exception:
                log.error("status")
            self._stopping.wait(EVERY)
            cpu = psutil.cpu_percent()

    def _now(self, cpu: float) -> Event:
        level = battery()
        used, total = memory()
        return {
            "type": "status",
            "time": f"{datetime.now():%H:%M}",
            "battery": "none" if level is None else f"{level[0]}%{', charging' if level[1] else ''}",
            "cpu": f"{cpu:.0f}%",
            "memory": f"{used:.1f} of {total:.1f} GB",
            "cost": money(self._cost()),
        }
