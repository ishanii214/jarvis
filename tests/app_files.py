"""The parts of the web app (folder `app`) that are made and not written: its icons, and the list of files in its service
worker. Run this file after every change in `app`: `python tests\\app_files.py`. test_app_files.py says if it was forgotten.
"""
from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path
from typing import TYPE_CHECKING

import jarvis

if TYPE_CHECKING:
    from PIL import Image

APP = Path(__file__).resolve().parents[1] / "app"
WORKER = APP / "sw.js"
# They are for people, for the web space, or are the worker itself.
NOT_KEPT = {"sw.js", "_headers", "READ ME.md", "fonts/OFL.txt"}
TEXT = {".js", ".css", ".html", ".webmanifest"}

# The picture of jarvis\ui\jarvis.ico, measured in its largest form, which is 256 wide: eight bows round a bright ball.
DARK, BRIGHT, BALL = (6, 11, 18), (79, 215, 253), (234, 251, 255)
BOW_FROM, BOW_TO, BOW_ANGLE, BALL_RADIUS, GLOW_RADIUS = 81.5, 102.5, 34.8, 34, 66
# Name, size, how large the picture is in it, and whether the corners are filled. Android cuts a maskable icon to any
# shape, but never into the inner four fifths. An iPhone rounds the corners itself and shows nothing through them.
ICONS = [("icon-192", 192, 1.0, False), ("icon-512", 512, 1.0, False), ("maskable-512", 512, .92, True), ("apple-touch-icon", 180, .98, True)]


def files() -> list[str]:
    """What the service worker keeps on the device, as addresses below the folder of the app. The page itself is "./":
    Cloudflare leads from index.html to that."""
    names = (p.relative_to(APP).as_posix() for p in APP.rglob("*") if p.is_file())
    return sorted("./" if n == "index.html" else n for n in names if n not in NOT_KEPT)


def version(names: list[str]) -> str:
    """Changes with every change in any of the files."""
    sum_of_all = hashlib.sha256()
    for name in names:
        file = APP / (name if name != "./" else "index.html")
        content = file.read_bytes()
        if file.suffix in TEXT:
            content = content.replace(b"\r\n", b"\n")
        sum_of_all.update(f"{name}\n{len(content)}\n".encode() + content)
    return f"{jarvis.__version__}-{sum_of_all.hexdigest()[:8]}"


def stamped(worker: str) -> str:
    """The service worker with the version and the names of the files as they are now."""
    names = files()
    lines = "".join(f'  "{n}",\n' for n in names)
    worker = re.sub(r'(?m)^const VERSION = ".*";$', f'const VERSION = "{version(names)}";', worker)
    return re.sub(r"(?ms)^const FILES = \[.*?\];$", f"const FILES = [\n{lines}];", worker)


def draw(size: int, scale: float, is_filled: bool) -> Image.Image:
    from PIL import Image, ImageDraw, ImageFilter

    fine = size * 4
    unit = fine / 256 * scale
    middle = fine / 2
    picture = Image.new("RGBA", (fine, fine), (*DARK, 255 if is_filled else 0))
    brush = ImageDraw.Draw(picture)

    def circle(radius: float) -> tuple[float, float, float, float]:
        return middle - radius, middle - radius, middle + radius, middle + radius

    if not is_filled:
        brush.ellipse(circle(126 * unit), fill=(*DARK, 255))
    for n in range(8):
        turn = n * 45 + 22.5
        bow = [(r, turn + side * BOW_ANGLE / 2 * step / 24) for r, way in ((BOW_TO, 1), (BOW_FROM, -1)) for step in range(-24, 25) for side in (way,)]
        brush.polygon([(middle + r * unit * math.sin(math.radians(a)), middle - r * unit * math.cos(math.radians(a))) for r, a in bow],
                      fill=(*BRIGHT, 255))
    glow = Image.new("RGBA", (fine, fine), (*BRIGHT, 0))
    ImageDraw.Draw(glow).ellipse(circle((BALL_RADIUS + 5) * unit), fill=(*BRIGHT, 150))
    picture.alpha_composite(glow.filter(ImageFilter.GaussianBlur((GLOW_RADIUS - BALL_RADIUS) / 4 * unit)))
    ImageDraw.Draw(picture).ellipse(circle(BALL_RADIUS * unit), fill=(*BALL, 255))
    small = picture.resize((size, size), Image.Resampling.LANCZOS)
    return small.convert("RGB") if is_filled else small


def main() -> None:
    (APP / "icons").mkdir(exist_ok=True)
    for name, size, scale, is_filled in ICONS:
        draw(size, scale, is_filled).save(APP / "icons" / f"{name}.png", optimize=True)
    WORKER.write_text(stamped(WORKER.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    print(re.findall(r'VERSION = "(.*)"', WORKER.read_text(encoding="utf-8"))[0], len(files()), "files")


if __name__ == "__main__":
    main()
