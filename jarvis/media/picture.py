"""Changing a picture with Pillow. Only text goes through ffmpeg, which can shape Hindi."""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from jarvis.errors import ToolFailed
from jarvis.media.captions import subtitles
from jarvis.media.ffmpeg import UNREADABLE
from jarvis.media.video import SHAPES, SUBTITLES

if TYPE_CHECKING:
    from pathlib import Path

    from jarvis.media.captions import Caption
    from jarvis.media.ffmpeg import Ffmpeg

# How Pillow calls the kinds
KINDS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".pdf": "PDF", ".bmp": "BMP", ".tif": "TIFF"}
KEEPS_CLEAR = {"PNG", "WEBP", "TIFF"}
QUALITY = 92
SMALLEST, LARGEST = 8, 12_000
LOOKS = {
    "brighter": ("Brightness", 1.25), "darker": ("Brightness", 0.75), "more_contrast": ("Contrast", 1.3),
    "more_colour": ("Color", 1.4), "sharper": ("Sharpness", 2.2),
}  # fmt: skip
BLUR = 0.008

MOVES = "{name} is a moving picture. Use edit_video for it."
NOT_AN_AREA = "The area has to be four numbers from 0 to 100: left, top, right and bottom, such as 0,0,50,100."


@dataclass(frozen=True)
class Changes:
    """What is to be done with a picture. area: in percent from its left and its top. longest: in pixels."""

    area: tuple[float, float, float, float] | None = None
    turn: str = "no"
    shape: str = "same"
    is_whole: bool = False
    longest: int = 0
    looks: tuple[str, ...] = ()
    texts: tuple[Caption, ...] = ()


def change(source: Path, result: Path, changes: Changes, ffmpeg: Ffmpeg) -> tuple[int, int]:
    """Writes the changed picture, in the kind that its name says, and returns its size."""
    image = _changed(_opened(source), changes)
    if changes.texts:
        image = _with_texts(image, changes.texts, result.parent, ffmpeg)
    kind = KINDS[result.suffix.lower()]
    if kind not in KEEPS_CLEAR or image.mode not in ("RGB", "RGBA", "L"):
        image = _on_white(image)
    options = {"quality": QUALITY} if kind in ("JPEG", "WEBP") else {}
    image.save(result, kind, **options)
    return image.size


def area_of(text: str) -> tuple[float, float, float, float]:
    try:
        left, top, right, bottom = (float(side.strip().rstrip("%")) for side in text.split(","))
    except ValueError:
        raise ToolFailed(NOT_AN_AREA) from None
    if not (0 <= left < right <= 100 and 0 <= top < bottom <= 100):
        raise ToolFailed(NOT_AN_AREA)
    return left, top, right, bottom


def _opened(source: Path) -> Any:
    from PIL import Image, ImageOps

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(source)
            if getattr(image, "n_frames", 1) > 1 and image.format in ("GIF", "WEBP", "PNG"):
                raise ToolFailed(MOVES.format(name=source.name))
            # Phones save how the picture was held, and not the picture as one sees it.
            image = ImageOps.exif_transpose(image)
            image.load()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise ToolFailed(UNREADABLE.format(name=source.name)) from error
    is_clear = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
    return image.convert("RGBA" if is_clear else "RGB")


def _changed(image: Any, changes: Changes) -> Any:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps

    if changes.area:
        left, top, right, bottom = changes.area
        across, down = image.width / 100, image.height / 100
        image = image.crop((round(left * across), round(top * down), round(right * across), round(bottom * down)))
    turns = {
        "right": Image.Transpose.ROTATE_270,
        "left": Image.Transpose.ROTATE_90,
        "upside_down": Image.Transpose.ROTATE_180,
        "mirror": Image.Transpose.FLIP_LEFT_RIGHT,
    }
    if changes.turn != "no":
        image = image.transpose(turns[changes.turn])
    if changes.shape != "same":
        image = _in_shape(image, SHAPES[changes.shape], changes.is_whole)
    if changes.longest:
        share = min(max(changes.longest, SMALLEST), LARGEST) / max(image.size)
        size = max(round(image.width * share), 1), max(round(image.height * share), 1)
        image = image.resize(size, Image.Resampling.LANCZOS)
    for look in changes.looks:
        if look == "black_and_white":
            clear = image.getchannel("A") if image.mode == "RGBA" else None
            image = ImageOps.grayscale(image.convert("RGB")).convert(image.mode)
            if clear:
                image.putalpha(clear)
        elif look == "blurred":
            image = image.filter(ImageFilter.GaussianBlur(max(image.size) * BLUR))
        else:
            name, strength = LOOKS[look]
            image = getattr(ImageEnhance, name)(image).enhance(strength)
    return image


def _in_shape(image: Any, ratio: float, is_whole: bool) -> Any:
    from PIL import ImageFilter, ImageOps

    width, height = image.size
    is_wide = width / height > ratio
    if not is_whole:
        size = (round(height * ratio), height) if is_wide else (width, round(width / ratio))
        return ImageOps.fit(image, size)
    size = (width, round(width / ratio)) if is_wide else (round(height * ratio), height)
    # What is missing at the edges is the picture itself, out of focus.
    back = ImageOps.fit(_on_white(image), size).filter(ImageFilter.GaussianBlur(max(size) * 0.03))
    back.paste(image, ((size[0] - width) // 2, (size[1] - height) // 2), image if image.mode == "RGBA" else None)
    return back


def _with_texts(image: Any, texts: tuple[Caption, ...], folder: Path, ffmpeg: Ffmpeg) -> Any:
    from PIL import Image

    _on_white(image).save(folder / "plain.png", compress_level=1)
    (folder / SUBTITLES).write_text(subtitles(texts, *image.size), encoding="utf-8")
    ffmpeg.make(["-i", "plain.png", "-vf", f"subtitles={SUBTITLES}", "-frames:v", "1", "written.png"], folder)
    with Image.open(folder / "written.png") as written:
        return written.convert("RGB")


def _on_white(image: Any) -> Any:
    from PIL import Image

    if image.mode != "RGBA":
        return image.convert("RGB")
    white = Image.new("RGB", image.size, "white")
    white.paste(image, mask=image.getchannel("A"))
    return white
