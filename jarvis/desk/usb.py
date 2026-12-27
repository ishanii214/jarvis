"""What is plugged in by USB: the drives, and everything else by the best name that Windows knows for it."""

from __future__ import annotations

import ctypes
import re
import uuid
import winreg
from contextlib import suppress
from ctypes import wintypes
from typing import Any

from jarvis.desk.gauges import disks

DEVICES = r"SYSTEM\CurrentControlSet\Enum"
# Only of one kind, and only what is there at this moment
OF_A_KIND = 0x1 | 0x100
TRIES = 3
# DEVPKEY_Device_BusReportedDeviceDesc, the name that its maker has written into a device
SAID_ITSELF = uuid.UUID("540b947e-8b40-45bc-a8a2-6a0b894cbda2").bytes_le + (4).to_bytes(4, "little")
LONGEST_NAME = 60

HUBS = {"usbhub", "usbhub3"}
STORAGE = {"usbstor", "uaspstor"}
# These drivers of Windows take any device of their kind, so their name for it is only "USB Input Device" or the like.
FOR_ANY = STORAGE | {"usbccgp", "hidusb", "usbvideo", "usbaudio", "usbaudio2", "usbprint", "winusb"}

SHARED = 0x1 | 0x2
IF_IT_EXISTS = 3
NO_HANDLE = ctypes.c_void_p(-1).value
WHAT_IS_IT = 0x2D1400  # IOCTL_STORAGE_QUERY_PROPERTY
BUS_USB = 7
NO_LABEL = "USB drive"

_devices = ctypes.WinDLL("cfgmgr32")
_devices.CM_Locate_DevNodeW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.ULONG]
_kernel32 = ctypes.WinDLL("kernel32")
_kernel32.CreateFileW.restype = wintypes.HANDLE
_kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.HANDLE,
]
_kernel32.DeviceIoControl.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_void_p,
    ctypes.c_void_p,
]
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


class _Storage(ctypes.Structure):
    """STORAGE_DEVICE_DESCRIPTOR, and room for the texts behind it."""

    _fields_ = [
        ("sizes", wintypes.DWORD * 2),
        ("kinds", ctypes.c_ubyte * 4),
        ("maker_at", wintypes.DWORD),
        ("name_at", wintypes.DWORD),
        ("version_at", wintypes.DWORD),
        ("number_at", wintypes.DWORD),
        ("bus", wintypes.DWORD),
        ("texts", ctypes.c_char * 992),
    ]


def plugged_in() -> list[dict[str, Any]]:
    """Drives come first, then the others by name, each name once."""
    drives = []
    for disk in disks():
        found = _storage(disk["drive"])
        if found and found.bus == BUS_USB:
            name = _clean(disk["name"] or _text_at(found, found.name_at)) or NO_LABEL
            drives.append(_item(name, "drive", drive=disk["drive"], free=disk["free"], total=disk["total"]))
    return drives + [_item(name, "device") for name in _names(has_drives=bool(drives))]


def _item(name: str, kind: str, **of_drive: Any) -> dict[str, Any]:
    return {"name": name, "kind": kind, "drive": None, "free": None, "total": None} | of_drive


def _names(has_drives: bool) -> list[str]:
    """One for each device, although Windows lists a headset, say, once as a whole and once for each of its parts."""
    best: dict[str, tuple[int, str]] = {}
    for device in _present():
        known = _known(device)
        driver, kind = known.get("Service", "").lower(), known.get("DeviceDesc", "")
        if driver in HUBS or (driver in STORAGE and has_drives):
            continue
        # The best comes first. The name of a kind is better than none.
        names = (known.get("FriendlyName", ""), "" if driver in FOR_ANY else kind, _said_itself(device), kind)
        for place, name in enumerate(map(_clean, names)):
            if name:
                whole = re.sub(r"(&MI_|\\).*", "", device.partition("\\")[2])
                best[whole] = min(best.get(whole, (place, name)), (place, name))
                break
    return sorted({name for _, name in best.values()}, key=str.lower)


def _present() -> list[str]:
    """The ids of the devices, such as USB\\VID_046D&PID_C52B\\5&2A3B&0&1."""
    size = wintypes.ULONG()
    for _ in range(TRIES):
        if _devices.CM_Get_Device_ID_List_SizeW(ctypes.byref(size), "USB", OF_A_KIND):
            break
        ids = ctypes.create_unicode_buffer(size.value)
        # In between something may have been plugged in, and then there is no room for it.
        if not _devices.CM_Get_Device_ID_ListW("USB", ids, size, OF_A_KIND):
            return [device for device in ids[: size.value].split("\0") if device]
    raise OSError("Windows doesn't list its USB devices.")


def _known(device: str) -> dict[str, str]:
    found = {}
    with suppress(OSError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{DEVICES}\{device}") as key:
        for name in ("FriendlyName", "DeviceDesc", "Service"):
            with suppress(OSError):
                # In front of a semicolon stands where Windows has it from.
                found[name] = str(winreg.QueryValueEx(key, name)[0]).rpartition(";")[2]
    return found


def _said_itself(device: str) -> str:
    node, kind, name = wintypes.DWORD(), wintypes.ULONG(), ctypes.create_unicode_buffer(256)
    size = wintypes.ULONG(ctypes.sizeof(name))
    if _devices.CM_Locate_DevNodeW(ctypes.byref(node), device, 0):
        return ""
    failed = _devices.CM_Get_DevNode_PropertyW(
        node, SAID_ITSELF, ctypes.byref(kind), name, ctypes.byref(size), 0
    )
    return "" if failed else name.value


def _storage(drive: str) -> _Storage | None:
    """What a drive is, or None for one that Windows can't ask, such as one in the network."""
    handle = _kernel32.CreateFileW(f"\\\\.\\{drive}", 0, SHARED, None, IF_IT_EXISTS, 0, None)
    if handle in (None, NO_HANDLE):
        return None
    try:
        # Three zeros ask for the description of the device.
        question, found, size = (wintypes.DWORD * 3)(), _Storage(), wintypes.DWORD()
        answered = _kernel32.DeviceIoControl(
            handle,
            WHAT_IS_IT,
            question,
            ctypes.sizeof(question),
            ctypes.byref(found),
            ctypes.sizeof(found),
            ctypes.byref(size),
            None,
        )
        return found if answered else None
    finally:
        _kernel32.CloseHandle(handle)


def _text_at(found: _Storage, at: int) -> str:
    return bytes(found)[at:].partition(b"\0")[0].decode("ascii", "ignore") if at else ""


def _clean(name: str) -> str:
    """A device can call itself anything."""
    return " ".join("".join(letter if letter.isprintable() else " " for letter in name).split())[:LONGEST_NAME]
