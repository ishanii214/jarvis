"""The picture of an installed app, as the start menu shows it."""

from __future__ import annotations

import ctypes
import io
from ctypes import wintypes

from comtypes import COMMETHOD, GUID, HRESULT, COMError, IUnknown

SIZE = 48
# SIIGBF_ICONONLY: the app's own picture, not one of its content
ICON_ONLY = 0x4


class _Size(ctypes.Structure):
    _fields_ = [("width", ctypes.c_long), ("height", ctypes.c_long)]


class _Bitmap(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_long),
        ("width", ctypes.c_long),
        ("height", ctypes.c_long),
        ("row", ctypes.c_long),
        ("planes", wintypes.WORD),
        ("bits_per_pixel", wintypes.WORD),
        ("bits", ctypes.c_void_p),
    ]


class _ImageFactory(IUnknown):
    _iid_ = GUID("{bcc18b79-ba16-442f-80c4-8a59c30c463b}")
    _methods_ = (
        COMMETHOD(
            [],
            HRESULT,
            "GetImage",
            (["in"], _Size, "size"),
            (["in"], ctypes.c_int, "flags"),
            (["out"], ctypes.POINTER(wintypes.HBITMAP), "bitmap"),
        ),
    )


_gdi = ctypes.WinDLL("gdi32")
_gdi.GetObjectW.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p]
_gdi.GetBitmapBits.argtypes = [wintypes.HBITMAP, ctypes.c_long, ctypes.c_void_p]
_gdi.DeleteObject.argtypes = [wintypes.HANDLE]


def icon_of(app_id: str) -> bytes | None:
    """A PNG, or None if Windows has none. The thread has to be ready for COM. Takes up to a quarter of a second."""
    factory = ctypes.POINTER(_ImageFactory)()
    make = ctypes.WinDLL("shell32").SHCreateItemFromParsingName
    name = ctypes.c_wchar_p(f"shell:AppsFolder\\{app_id}")
    if make(name, None, ctypes.byref(_ImageFactory._iid_), ctypes.byref(factory)):
        return None
    try:
        handle = factory.GetImage(_Size(SIZE, SIZE), ICON_ONLY)
    except COMError:
        return None
    try:
        return _as_png(handle)
    finally:
        _gdi.DeleteObject(handle)


def _as_png(handle: int) -> bytes | None:
    from PIL import Image

    found = _Bitmap()
    if not _gdi.GetObjectW(handle, ctypes.sizeof(found), ctypes.byref(found)) or found.bits_per_pixel != 32:
        return None
    pixels = ctypes.create_string_buffer(found.row * found.height)
    _gdi.GetBitmapBits(handle, len(pixels), pixels)
    picture = Image.frombuffer("RGBA", (found.width, found.height), pixels.raw, "raw", "BGRA", found.row, 1)
    file = io.BytesIO()
    picture.save(file, "PNG")
    return file.getvalue()
