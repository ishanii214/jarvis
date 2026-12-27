"""Text on videos and pictures, as a file of subtitles. The library that draws those can shape Hindi, breaks long lines
by itself, and finds the letters that the font lacks in the other fonts of Windows.
"""

from __future__ import annotations

from dataclasses import dataclass

# On every Windows 11, with the letters of all languages of India and Latin ones
FONT = "Nirmala UI"
SIZES = {"small": 0.05, "normal": 0.075, "large": 0.12}
COLOURS = {
    "white": "FFFFFF", "black": "101010", "yellow": "FFDD33", "red": "FF3B30", "green": "34D058", "blue": "3FA7FF",
    "pink": "FF6FB5", "orange": "FF9F1C",
}
# Of the keypad: 8 is top, 5 the middle, 2 bottom
PLACES = {"top": 8, "middle": 5, "bottom": 2}
MARGIN = 0.06
FOREVER = 9 * 3600.0

HEAD = """\
[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, \
StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
{styles}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
STYLE = "Style: {name},{font},{size},{colour},{colour},{edge},{edge},-1,0,0,0,100,100,0,0,1,{outline},{shadow},{place},\
{side},{side},{over},1"
EVENT = "Dialogue: {layer},{start},{end},{name},,0,0,0,,{text}\n"


@dataclass(frozen=True)
class Caption:
    """A text and where and when it is seen. end 0: until the end."""

    text: str
    place: str = "bottom"
    size: str = "normal"
    colour: str = "white"
    start: float = 0.0
    end: float = 0.0


def subtitles(captions: tuple[Caption, ...], width: int, height: int) -> str:
    """The file, for a picture of this size."""
    shorter = min(width, height)
    styles, events = [], []
    for number, one in enumerate(captions):
        size = round(shorter * SIZES[one.size])
        styles.append(
            STYLE.format(
                name=f"t{number}",
                font=FONT,
                size=size,
                colour=_colour(COLOURS[one.colour]),
                edge=_colour("FFFFFF" if one.colour == "black" else "101010"),
                outline=max(round(size * 0.055), 1),
                shadow=max(round(size * 0.03), 1),
                place=PLACES[one.place],
                side=round(width * MARGIN),
                over=round(height * MARGIN),
            )
        )
        start, end = _time(one.start), _time(one.end or FOREVER)
        events.append(EVENT.format(layer=number, start=start, end=end, name=f"t{number}", text=_as_typed(one.text)))
    return HEAD.format(width=width, height=height, styles="\n".join(styles)) + "".join(events)


def _as_typed(text: str) -> str:
    """Braces and backslashes would be orders to the library that draws the text."""
    text = text.replace("\\", "\\\u2060").replace("{", "\\{").replace("}", "\\}")
    return "\\N".join(line.strip() for line in text.strip().splitlines())


def _colour(rgb: str) -> str:
    return f"&H00{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}"


def _time(seconds: float) -> str:
    hundredths = round(seconds * 100)
    return f"{hundredths // 360000}:{hundredths // 6000 % 60:02}:{hundredths // 100 % 60:02}.{hundredths % 100:02}"
