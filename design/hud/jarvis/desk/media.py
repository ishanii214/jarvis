"""What is playing, in whichever app or browser tab it is. Windows knows it for the panel of its own volume keys."""

from __future__ import annotations

import time
from typing import Any

LIBRARY = ", Windows.Media.Control, ContentType=WindowsRuntime"
CONTROL = "Windows.Media.Control.GlobalSystemMediaTransportControlsSession"
WAITING = (
    "System.WindowsRuntimeSystemExtensions, System.Runtime.WindowsRuntime, Version=4.0.0.0, Culture=neutral, "
    "PublicKeyToken=b77a5c561934e089"
)
ANSWER_MILLISECONDS = 2000
PLAYING = 4
NOTHING = {
    "type": "playing",
    "title": "",
    "artist": "",
    "app": "",
    "on": False,
    "at": 0,
    "as_of": 0,
    "speed": 1,
    "length": 0,
}
# Those whose id doesn't hold their name
KNOWN_AS = {"308046B0AF4A39CB": "Firefox", "MSEdge": "Edge", "ZuneMusic": "Media Player", "ZuneVideo": "Films & TV"}
LONGEST_NAME = 200


class NowPlaying:
    """Goes through .NET, which the window has loaded anyway. Belongs to one thread."""

    def __init__(self) -> None:
        import clr  # noqa: F401

        import System

        self._system = System
        self._session = self._kind(f"{CONTROL}{LIBRARY}")
        self._details = self._kind(f"{CONTROL}MediaProperties{LIBRARY}")
        manager = self._kind(f"{CONTROL}Manager{LIBRARY}")
        waiting = self._kind(WAITING)
        self._to_task = next(
            method
            for method in waiting.GetMethods()
            if method.Name == "AsTask"
            and method.IsGenericMethodDefinition
            and method.GetParameters().Length == 1
            and method.GetParameters()[0].ParameterType.Name == "IAsyncOperation`1"
        )
        self._manager_kind = manager
        self._manager = self._wait_for(manager.GetMethod("RequestAsync").Invoke(None, None), manager)

    def look(self) -> dict[str, Any]:
        session = self._manager_kind.GetMethod("GetCurrentSession").Invoke(self._manager, None)
        if session is None:
            return dict(NOTHING)
        details = self._wait_for(self._ask(session, "TryGetMediaPropertiesAsync"), self._details)
        line = self._ask(session, "GetTimelineProperties")
        playing = self._ask(session, "GetPlaybackInfo")
        app = str(_value(session, "SourceAppUserModelId", self._session))
        written_down = _value(line, "LastUpdatedTime").ToUnixTimeSeconds()
        # An app writes the time in the song down only now and then. The page goes on from there by itself.
        return {
            "type": "playing",
            "title": str(_value(details, "Title") or "")[:LONGEST_NAME],
            "artist": str(_value(details, "Artist") or "")[:LONGEST_NAME],
            "app": _app_name(app),
            "on": int(_value(playing, "PlaybackStatus")) == PLAYING,
            "at": round(_value(line, "Position").TotalSeconds),
            "as_of": max(0, int(written_down)),
            "speed": float(_value(playing, "PlaybackRate") or 1),
            "length": round(_value(line, "EndTime").TotalSeconds),
        }

    def _kind(self, name: str) -> Any:
        found = self._system.Type.GetType(name)
        if found is None:
            raise OSError("Windows can't say what is playing.")
        return found

    def _ask(self, session: Any, method: str) -> Any:
        return self._session.GetMethod(method).Invoke(session, None)

    def _wait_for(self, operation: Any, kind: Any) -> Any:
        array = self._system.Array
        to_task = self._to_task.MakeGenericMethod(array[self._system.Type]([kind]))
        task = to_task.Invoke(None, array[self._system.Object]([operation]))
        if not task.Wait(ANSWER_MILLISECONDS):
            raise TimeoutError("Windows didn't say what is playing.")
        return _value(task, "Result")


def as_of_now(song: dict[str, Any]) -> dict[str, Any]:
    """How far the song is at this moment."""
    if not song["on"] or not song["as_of"]:
        return song
    at = song["at"] + max(0, time.time() - song["as_of"]) * song["speed"]
    return {**song, "at": min(at, song["length"]) if song["length"] else at}


def minutes_and_seconds(seconds: float) -> str:
    whole = int(seconds)
    hours, minutes = whole // 3600, whole % 3600 // 60
    return f"{hours}:{minutes:02d}:{whole % 60:02d}" if hours else f"{minutes}:{whole % 60:02d}"


def _value(thing: Any, name: str, kind: Any = None) -> Any:
    return (kind or thing.GetType()).GetProperty(name).GetValue(thing)


def _app_name(app_id: str) -> str:
    """"Chrome" for "Chrome" or "chrome.exe", "Spotify" for "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"."""
    name = app_id.rpartition("!")[2].rpartition("\\")[2]
    name = name[:-4] if name.lower().endswith(".exe") else name.partition("_")[0].rpartition(".")[2]
    return KNOWN_AS.get(name, name[:1].upper() + name[1:40])
