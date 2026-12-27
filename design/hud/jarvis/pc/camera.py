"""One picture through the camera of this PC. The ffmpeg that edits videos takes it, so no other package is needed.

The camera is on for about two seconds, and its light shows it. The picture lies in a folder of its own until it has
been read, and is deleted then."""

from __future__ import annotations

import re
import winreg
from typing import TYPE_CHECKING

from jarvis import log, pictures
from jarvis.media.ffmpeg import Ffmpeg
from jarvis.pc.base import PcProblem
from jarvis.pc.child import work_folder

if TYPE_CHECKING:
    from pathlib import Path

    from jarvis.cancel import CancelToken
    from jarvis.paths import Paths

DEVICE = re.compile(r'"([^"\n]+)" \(([^)\n]*)\)\s*\n[^\n]*Alternative name "([^"\n]+)"')
# Programs that pretend to be a camera have another beginning.
REAL = "@device_pnp_"
SIZE = re.compile(r"\bmax s=(\d+)x(\d+) fps=([\d.]+)")
# Many small cameras offer more than that, but only blow up what they see.
MOST_WIDE, MOST_HIGH = 1920, 1080
LEAST_RATE = 5.0
# The first pictures are dark, until the camera is used to the light.
WARM_UP = "1.5"
LOOK_SECONDS, TAKE_SECONDS = 15.0, 12.0
PICTURE = "camera.jpg"
CONSENT = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam"

NO_CAMERA = "This PC has no camera that Jarvis can use."
FORBIDDEN = (
    "Windows keeps apps away from the camera. The owner can change that in Settings, under Privacy & security, Camera: "
    "camera access has to be on, and so has the switch for desktop apps."
)
NO_PICTURE = (
    "The camera gave no picture. Another program may be using it, such as a video call, or a slider or a key on the "
    "laptop has switched it off."
)


def take_picture(paths: Paths, token: CancelToken) -> bytes:
    """As a JPEG. Raises PcProblem when there is none to be had."""
    if _is_forbidden():
        raise PcProblem(FORBIDDEN)
    ffmpeg = Ffmpeg(paths, token)
    with work_folder(paths) as folder:
        told = ffmpeg.run(["-list_devices", "true", "-f", "dshow", "-i", "dummy"], folder, LOOK_SECONDS).err
        camera = _first_camera(told)
        if not camera:
            raise PcProblem(NO_CAMERA)
        told = ffmpeg.run(["-list_options", "true", *_source(camera)], folder, LOOK_SECONDS).err
        size = _best_size(told)
        # What a camera says it can do isn't always true. Without a size it gives what it likes best.
        for wanted in [size, None] if size else [None]:
            how = [*_source(camera, wanted), "-ss", WARM_UP, "-frames:v", "1", "-update", "1", "-q:v", "2", PICTURE]
            ffmpeg.run(how, folder, TAKE_SECONDS)
            if picture := _read(folder / PICTURE):
                log.event("camera", size=wanted)
                return picture
    raise PcProblem(NO_PICTURE)


def _source(camera: str, size: tuple[int, int] | None = None) -> list[str]:
    wanted = ["-video_size", f"{size[0]}x{size[1]}"] if size else []
    return ["-f", "dshow", *wanted, "-i", f"video={camera}"]


def _first_camera(told: str) -> str:
    """Its second name, because the first may hold a colon, which means something here. "" when there is none."""
    names = [name for _, kinds, name in DEVICE.findall(told) if "video" in kinds]
    return min(names, key=lambda name: not name.startswith(REAL), default="")


def _best_size(told: str) -> tuple[int, int] | None:
    sizes = [(int(width), int(height)) for width, height, rate in SIZE.findall(told) if float(rate) >= LEAST_RATE]
    fitting = [(width, height) for width, height in sizes if width <= MOST_WIDE and height <= MOST_HIGH]
    return max(fitting, key=lambda size: size[0] * size[1], default=None)


def _read(file: Path) -> bytes | None:
    from PIL import Image

    try:
        with Image.open(file) as opened:
            return pictures.pack(opened.convert("RGB"))
    except OSError:
        return None


def _is_forbidden() -> bool:
    """For the whole PC, for this user, or for all programs that don't come from the Store."""
    places = (
        (winreg.HKEY_LOCAL_MACHINE, CONSENT),
        (winreg.HKEY_CURRENT_USER, CONSENT),
        (winreg.HKEY_CURRENT_USER, rf"{CONSENT}\NonPackaged"),
    )
    return any(_consent(root, name) == "Deny" for root, name in places)


def _consent(root: int, name: str) -> str:
    try:
        with winreg.OpenKey(root, name) as key:
            return str(winreg.QueryValueEx(key, "Value")[0])
    except OSError:
        return ""
