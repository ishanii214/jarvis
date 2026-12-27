"""How large a drawing is: the page that Claude writes, and the picture that comes out of it."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from jarvis.errors import ToolFailed

CSS_INCH = 96
SMALLEST_SIDE, LONGEST_SIDE = 16, 8_000
MOST_POINTS = 36_000_000
# A page that is no longer than this on either side can be thought of as a screen or a sheet.
LONGEST_PAGE = 1_600
OWN_SIZE = re.compile(r"\s*(\d{1,5})\s*[x×*]\s*(\d{1,5})\s*(?:px)?\s*", re.IGNORECASE)
WRONG_SIZE = (
    "size has to be square, portrait, story, wide, a4, a4_wide, card, logo or pixels such as 1500x500, with sides "
    "from 16 to 8000."
)


@dataclass(frozen=True)
class Size:
    """across, down: pixels of the finished picture. factor: how many of them one pixel of the page becomes. smallest:
    the height of letters, in pixels of the page, that can still be read. inches: how wide it is on paper, where that
    isn't the width of the page. is_clear: one can look through wherever nothing is drawn."""

    name: str
    across: int
    down: int
    factor: int = 1
    about: str = ""
    smallest: int = 0
    inches: float = 0.0
    is_clear: bool = False

    @property
    def width(self) -> int:
        return math.ceil(self.across / self.factor)

    @property
    def height(self) -> int:
        return math.ceil(self.down / self.factor)

    @property
    def paper(self) -> tuple[float, float]:
        """Width and height in inches."""
        width = self.inches or self.across / self.factor / CSS_INCH
        return width, width * self.down / self.across


SIZES = {
    size.name: size
    for size in (
        Size("square", 2160, 2160, 2, "a post, the picture of a profile or the cover of an album", 22),
        Size("portrait", 2160, 2700, 2, "an upright picture that is mostly looked at on a phone", 22),
        Size(
            "story", 2160, 3840, 2,
            "a status or a story that fills a phone. The app's own buttons cover the top and bottom 230 pixels, so "
            "only the ground and drawing go there, and no words",
            26,
        ),
        Size("wide", 2560, 1440, 2, "a slide, a banner, the still of a video or a desktop background", 20),
        Size(
            "a4", 2382, 3369, 3,
            "a sheet of A4, upright. Printers leave a white edge of about 5 millimetres, so words keep 45 pixels away "
            "from the edge",
            12,
        ),
        Size(
            "a4_wide", 3369, 2382, 3,
            "a sheet of A4, lying. Printers leave a white edge of about 5 millimetres, so words keep 45 pixels away "
            "from the edge",
            12,
        ),
        Size("card", 2100, 1200, 2, "a visiting card, 3.5 by 2 inches on paper, where 29 pixels are 7 point", 29, 3.5),
        Size("logo", 2000, 2000, 2, "a logo, an icon or a sticker, with nothing behind it", is_clear=True),
    )
}


def size_of(text: str) -> Size:
    """The size with this name, or one of the owner's own such as 1500x500, which comes out exactly like that."""
    name = text.strip().lower().replace(" ", "_").replace("-", "_")
    if name in SIZES:
        return SIZES[name]
    sides = OWN_SIZE.fullmatch(text)
    if not sides:
        raise ToolFailed(WRONG_SIZE)
    across, down = int(sides[1]), int(sides[2])
    if not (SMALLEST_SIDE <= min(across, down) and max(across, down) <= LONGEST_SIDE):
        raise ToolFailed(WRONG_SIZE)
    if across * down > MOST_POINTS:
        raise ToolFailed("That is too large to draw on this PC. 6000x6000 is the most.")
    factor = math.ceil(max(across, down) / LONGEST_PAGE)
    smallest = min(across, down) // factor // 50
    return Size(f"{across}x{down}", across, down, factor, "a size the owner has named", smallest)
