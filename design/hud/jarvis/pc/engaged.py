"""Whether the owner is in the middle of something in which nobody may speak up: a call, a film, a game, a presentation."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

from jarvis import log

# What Windows says about its own notifications
LOCKED, FULL_SCREEN, GAME, PRESENTATION = 1, 2, 3, 4
MICROPHONES, SWITCHED_ON, IS_RECORDING = 1, 1, 1


def is_locked() -> bool:
    """Whether nobody is signed in at the screen: the PC is locked, its screen saver runs, or somebody else uses it."""
    return _state_of_screen() == LOCKED


def is_engaged() -> bool:
    return _is_screen_taken() or _is_in_call()


def _is_screen_taken() -> bool:
    state = _state_of_screen()
    if state == FULL_SCREEN:
        # That may be Jarvis's own window.
        return _process_in_front() != os.getpid()
    return state in (LOCKED, GAME, PRESENTATION)


def _state_of_screen() -> int:
    """0 when Windows doesn't say."""
    state = ctypes.c_int()
    failed = ctypes.WinDLL("shell32").SHQueryUserNotificationState(ctypes.byref(state))
    return 0 if failed else state.value


def _process_in_front() -> int:
    user = ctypes.WinDLL("user32")
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    process = wintypes.DWORD()
    user.GetWindowThreadProcessId(user.GetForegroundWindow(), ctypes.byref(process))
    return process.value


def _is_in_call() -> bool:
    """Whether another program is recording from a microphone just now. Belongs to a thread that has begun with COM."""
    try:
        return bool(_who_records() - {0, os.getpid()})
    except Exception:
        log.error("microphones")
        return False


def _who_records() -> set[int]:
    """The process ids. 0 is Windows itself."""
    from comtypes import CLSCTX_ALL
    from pycaw.api.audiopolicy import IAudioSessionControl2, IAudioSessionManager2
    from pycaw.pycaw import AudioUtilities

    found = set()
    microphones = AudioUtilities.GetDeviceEnumerator().EnumAudioEndpoints(MICROPHONES, SWITCHED_ON)
    for number in range(microphones.GetCount()):
        manager = microphones.Item(number).Activate(IAudioSessionManager2._iid_, CLSCTX_ALL, None)
        sessions = manager.QueryInterface(IAudioSessionManager2).GetSessionEnumerator()
        for each in range(sessions.GetCount()):
            session = sessions.GetSession(each).QueryInterface(IAudioSessionControl2)
            if session.GetState() == IS_RECORDING:
                found.add(session.GetProcessId())
    return found
