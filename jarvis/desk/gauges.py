"""The state of the PC as numbers, for the gauges of the window. status.py says it in words."""

from __future__ import annotations

import ctypes
import socket
import time
from collections.abc import Callable
from ctypes import wintypes
from typing import Any

import psutil

from jarvis import status

PERFORMANCE = r"\Processor Information(_Total)\% Processor Performance"
# As a number with a fraction, and more than 100 when the processor runs faster than usual
AS_IT_IS = 0x200 | 0x8000
PAGE = 4096
PAGE_FILES = 18
# What the PC sends to itself
LOOPBACK = 24
# What Windows puts over a card, such as its firewall. It counts the same bytes once more.
IS_A_LAYER = 0x2
# Any address out there does. It is only asked which way leads to it.
OUT_THERE = (1, 1, 1, 1)
LONGEST_CARD_NAME = 257

_ip = ctypes.WinDLL("iphlpapi")
_ip.GetIfTable2.argtypes = [ctypes.c_void_p]
_ip.FreeMibTable.argtypes = [ctypes.c_void_p]
_ip.GetBestRoute2.argtypes = [
    ctypes.c_void_p,
    wintypes.ULONG,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.ULONG,
    ctypes.c_void_p,
    ctypes.c_void_p,
]
_ip.ConvertInterfaceLuidToAlias.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_size_t]


class _PageFile(ctypes.Structure):
    """The first part of SYSTEM_PAGEFILE_INFORMATION."""

    _fields_ = [
        ("NextEntryOffset", wintypes.ULONG),
        ("TotalSize", wintypes.ULONG),
        ("TotalInUse", wintypes.ULONG),
    ]


class _Counted(ctypes.Structure):
    """PDH_FMT_COUNTERVALUE"""

    _fields_ = [("status", wintypes.DWORD), ("value", ctypes.c_double)]


class _Card(ctypes.Structure):
    """MIB_IF_ROW2, one entry in Windows' list of network cards, as far as it matters here."""

    _fields_ = [
        ("names", ctypes.c_ubyte * 1128),
        ("kind", wintypes.ULONG),
        ("media", wintypes.ULONG * 5),
        ("flags", ctypes.c_ubyte),
        ("states", ctypes.c_ulonglong * 6),
        ("received", ctypes.c_ulonglong),
        ("received_as", ctypes.c_ulonglong * 8),
        ("sent", ctypes.c_ulonglong),
        ("sent_as", ctypes.c_ulonglong * 8),
    ]


class _Address(ctypes.Structure):
    """SOCKADDR_INET"""

    _fields_ = [
        ("family", wintypes.USHORT),
        ("port", wintypes.USHORT),
        ("ip", ctypes.c_ubyte * 4),
        ("only_ipv6", ctypes.c_ubyte * 20),
    ]


class _Way(ctypes.Structure):
    """MIB_IPFORWARD_ROW2, which begins with the number of the card."""

    _fields_ = [("card", ctypes.c_ulonglong), ("rest", ctypes.c_ulonglong * 15)]


class Gauges:
    """Belongs to one thread, because speeds are worked out from one look to the next."""

    def __init__(self) -> None:
        # The first answer is always 0.
        psutil.cpu_percent(percpu=True)
        self._speed = _Speed()
        self._net, self._disk = _Flow(_traffic), _Flow(_disk_traffic)

    def look(self) -> dict[str, Any]:
        cores = psutil.cpu_percent(percpu=True)
        used, total = status.memory()
        swap_used, swap_total = _swap()
        down, up = self._net.look()
        read, written = self._disk.look()
        address, card = _way_out()
        return {
            "type": "gauges",
            "cpu": round(sum(cores) / len(cores)),
            "cores": [round(core) for core in cores],
            "ghz": self._speed.look(),
            "memory": {"percent": _percent(used, total), "used": round(used, 1), "total": round(total, 1)},
            "swap": {
                "percent": _percent(swap_used, swap_total),
                "used": round(swap_used, 1),
                "total": round(swap_total, 1),
            },
            "net": {"down": down, "up": up, "all_down": self._net.all[0], "all_up": self._net.all[1]},
            "address": address,
            "card": card,
            "disk": {"read": read, "write": written},
            "programs": len(psutil.pids()),
            "battery": _battery(),
            "on_for": ctypes.windll.kernel32.GetTickCount64() // 1000,
        }


class _Flow:
    """Bytes per second in both directions, worked out from what has gone through in all."""

    def __init__(self, count: Callable[[], tuple[int, int]]) -> None:
        self._count = count
        self.all = count()
        self._counted_at = time.monotonic()

    def look(self) -> tuple[int, int]:
        """The mean since the last look."""
        before, began = self.all, self._counted_at
        self.all, self._counted_at = self._count(), time.monotonic()
        seconds = max(self._counted_at - began, 0.001)
        # A network card that starts anew, or a disk that is unplugged, makes the sum smaller.
        first, second = (max(0, now - then) for now, then in zip(self.all, before, strict=True))
        return round(first / seconds), round(second / seconds)


class _Speed:
    """In gigahertz, worked out as in the Task Manager. What psutil gives as the current speed is far from it."""

    def __init__(self) -> None:
        self._pdh = ctypes.WinDLL("pdh")
        self._query, self._counter = wintypes.HANDLE(), wintypes.HANDLE()
        self._pdh.PdhOpenQueryW(None, None, ctypes.byref(self._query))
        self._pdh.PdhAddEnglishCounterW(self._query, PERFORMANCE, None, ctypes.byref(self._counter))
        self._pdh.PdhCollectQueryData(self._query)
        usual = psutil.cpu_freq()
        self._usual = usual.max / 1000 if usual else 0.0

    def look(self) -> float | None:
        """The mean since the last look. None if Windows doesn't count it."""
        found = _Counted()
        self._pdh.PdhCollectQueryData(self._query)
        if self._pdh.PdhGetFormattedCounterValue(self._counter, AS_IT_IS, None, ctypes.byref(found)):
            return None
        return round(self._usual * found.value / 100, 1) or None


def disks() -> list[dict[str, Any]]:
    """Every drive that holds something, with its name in Windows."""
    found = []
    for disk in psutil.disk_partitions():
        if not disk.fstype:
            # An empty card reader or DVD drive
            continue
        try:
            space = psutil.disk_usage(disk.mountpoint)
        except OSError:
            continue
        found.append(
            {
                "drive": disk.device[:2],
                "name": _label(disk.mountpoint),
                "removable": "removable" in disk.opts,
                "free": space.free,
                "total": space.total,
            }
        )
    return found


def _traffic() -> tuple[int, int]:
    """Bytes received and sent since the network was started. psutil needs almost twenty milliseconds for the same."""
    table = ctypes.c_void_p()
    if _ip.GetIfTable2(ctypes.byref(table)):
        raise OSError("Windows doesn't list its network cards.")
    try:
        count = wintypes.ULONG.from_address(table.value).value
        listed = (_Card * count).from_address(table.value + ctypes.alignment(_Card))
        cards = [card for card in listed if card.kind != LOOPBACK and not card.flags & IS_A_LAYER]
        return sum(card.received for card in cards), sum(card.sent for card in cards)
    finally:
        _ip.FreeMibTable(table)


def _disk_traffic() -> tuple[int, int]:
    """Bytes read from all disks and written to them."""
    counted = psutil.disk_io_counters()
    return (counted.read_bytes, counted.write_bytes) if counted else (0, 0)


def _way_out() -> tuple[str, str]:
    """This PC's address in its network, and Windows' name for the card that leads to the internet.

    Both are empty when none does. Windows looks it up in its own list of ways, and nothing is sent.
    """
    there, here, way = _Address(socket.AF_INET, 0, OUT_THERE), _Address(), _Way()
    if _ip.GetBestRoute2(None, 0, None, ctypes.byref(there), 0, ctypes.byref(way), ctypes.byref(here)):
        return "", ""
    name = ctypes.create_unicode_buffer(LONGEST_CARD_NAME)
    _ip.ConvertInterfaceLuidToAlias(ctypes.byref(way), name, len(name))
    return socket.inet_ntoa(bytes(here.ip)), name.value


def _swap() -> tuple[float, float]:
    """Gigabytes in use and in total. psutil needs almost a second for the same."""
    answer = ctypes.create_string_buffer(4096)
    if ctypes.WinDLL("ntdll").NtQuerySystemInformation(PAGE_FILES, answer, len(answer), None):
        return 0.0, 0.0
    used = total = at = 0
    while True:
        file = _PageFile.from_buffer(answer, at)
        used, total = used + file.TotalInUse, total + file.TotalSize
        if not file.NextEntryOffset:
            return used * PAGE / status.GIGABYTE, total * PAGE / status.GIGABYTE
        at += file.NextEntryOffset


def _battery() -> dict[str, Any] | None:
    """None for a PC without one. The minutes are None while Windows doesn't know them, as always when it is charging."""
    level = status.battery()
    if level is None:
        return None
    seconds = status.battery_seconds()
    return {"percent": level[0], "charging": level[1], "minutes": None if seconds is None else seconds // 60}


def _percent(used: float, total: float) -> int:
    return round(100 * used / total) if total else 0


def _label(root: str) -> str:
    name = ctypes.create_unicode_buffer(261)
    ctypes.windll.kernel32.GetVolumeInformationW(ctypes.c_wchar_p(root), name, len(name), None, None, None, None, 0)
    return name.value
