"""From the few decisions of a plan to all the variables of a stylesheet: colours that can be read on each other, sizes
that fit to a phone and to a large screen, corners and shadows."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from jarvis.sites.fonts import Family, family_of

READABLE = 4.6
STRONG = 9.0
SEEN = 2.1
# For a site that has to have the colours of another one: they are changed only when hardly anybody could read them.
STILL_READABLE = 3.0
HEX = re.compile(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
SMALL_SCREEN, LARGE_SCREEN = 360, 1240

DEFAULTS = {
    "bg": "#fbfaf8", "surface": "#ffffff", "ink": "#1d1a17", "muted": "#6a635c", "brand": "#1f5f4a",
    "accent": "#e2a32c", "good": "#1c7c4a", "bad": "#c0322b",
}
SPACES = {"airy": (64, 136), "normal": (48, 104), "dense": (36, 72)}


def colour(text: str, otherwise: str) -> str:
    found = HEX.search(text)
    if not found:
        return otherwise
    digits = found[1].lower()
    return "#" + (digits if len(digits) == 6 else "".join(sign * 2 for sign in digits))


def rgb(hex_: str) -> tuple[int, int, int]:
    return int(hex_[1:3], 16), int(hex_[3:5], 16), int(hex_[5:7], 16)


def mix(first: str, second: str, share: float) -> str:
    """share of the second colour in the first."""
    return "#" + "".join(f"{round(a + (b - a) * share):02x}" for a, b in zip(rgb(first), rgb(second), strict=True))


def brightness(hex_: str) -> float:
    def linear(value: int) -> float:
        part = value / 255
        return part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(value) for value in rgb(hex_))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: str, second: str) -> float:
    lighter, darker = sorted((brightness(first), brightness(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def readable(hex_: str, on: list[str], at_least: float) -> str:
    """The colour itself, or as much darker or lighter as it takes to stand out from all of these."""
    towards = "#000000" if min(brightness(ground) for ground in on) > 0.18 else "#ffffff"
    for step in range(0, 101, 4):
        tried = mix(hex_, towards, step / 100)
        if all(contrast(tried, ground) >= at_least for ground in on):
            return tried
    return towards


def on(ground: str, is_exact: bool = False) -> tuple[str, str]:
    """The ground and the letters on it: white where that can be read, else nearly black. A ground on which neither
    is readable gets a little darker. is_exact: the ground stays as it is."""
    if is_exact:
        return ground, "#ffffff" if contrast("#ffffff", ground) >= STILL_READABLE else "#16110d"
    if contrast("#ffffff", ground) >= READABLE - 0.3:
        return ground, "#ffffff"
    if contrast("#16110d", ground) >= READABLE + 1:
        return ground, "#16110d"
    return readable(ground, ["#ffffff"], READABLE - 0.3), "#ffffff"


@dataclass(frozen=True)
class Look:
    """How a site looks. values: the variables of its stylesheet, without the two dashes."""

    display: Family
    body: Family
    is_dark: bool
    values: dict[str, str] = field(default_factory=dict)

    def stylesheet(self) -> str:
        lines = "\n".join(f"  --{name}: {value};" for name, value in self.values.items())
        return f":root {{\n{lines}\n}}\n"


def look_of(asked: dict[str, str], language: str) -> Look:
    """From the lines "name: value" of a plan. What is missing or can't be read gets a value that fits."""
    is_hindi = language.lower().split("-")[0] in ("hi", "mr", "ne", "sa")
    display = family_of(asked.get("display", ""), is_hindi, "baloo-2" if is_hindi else "bricolage-grotesque")
    body = family_of(asked.get("body", ""), is_hindi, "mukta" if is_hindi else "figtree")
    given = {name: colour(asked.get(name, ""), value) for name, value in DEFAULTS.items()}
    is_dark = brightness(given["bg"]) < 0.2
    values = {
        "scheme": "dark" if is_dark else "light",
        **_colours(given, asked.get("exact", "").strip().lower().startswith("yes")),
        **_shape(asked),
        **_type(asked, display, body, is_hindi),
    }
    return Look(display, body, is_dark, values)


def _colours(given: dict[str, str], is_exact: bool) -> dict[str, str]:
    strong, enough = (READABLE, STILL_READABLE) if is_exact else (STRONG, READABLE)
    bg, surface = given["bg"], given["surface"]
    ink = readable(given["ink"], [bg, surface], strong)
    sunken = mix(bg, ink, 0.06)
    grounds = [bg, surface, sunken]
    colours = {
        "bg": bg, "surface": surface, "sunken": sunken, "ink": ink,
        "muted": readable(given["muted"], grounds, enough),
        "line": mix(surface, ink, 0.12),
        "line-strong": _line(surface, ink),
    }
    for name in ("brand", "accent"):
        ground, letters = on(given[name], is_exact)
        soft = mix(surface, ground, 0.12)
        colours |= {
            name: ground,
            f"on-{name}": letters,
            f"{name}-strong": mix(ground, "#000000" if brightness(ground) > 0.06 else "#ffffff", 0.14),
            f"{name}-soft": soft,
            f"{name}-ink": readable(ground, [*grounds, soft], enough),
        }
    for name in ("good", "bad"):
        ground, letters = on(given[name])
        colours |= {name: ground, f"on-{name}": letters, f"{name}-ink": readable(ground, grounds, READABLE)}
    red, green, blue = rgb(colours["brand"])
    focus = readable(colours["brand"], [bg, surface], 3)
    return colours | {"focus": focus, "focus-soft": f"rgb({red} {green} {blue} / 0.22)"}


def _line(surface: str, ink: str) -> str:
    for step in range(12, 60, 2):
        tried = mix(surface, ink, step / 100)
        if contrast(tried, surface) >= SEEN:
            return tried
    return mix(surface, ink, 0.5)


def _shape(asked: dict[str, str]) -> dict[str, str]:
    radius = _number(asked.get("radius", ""), 12, 0, 40)
    button = asked.get("button", "")
    corners = {
        "radius": f"{radius:g}px",
        "radius-s": f"{min(radius, max(radius * 0.6, 3 if radius else 0)):g}px",
        "radius-l": f"{radius * 1.5:g}px",
        "radius-btn": "99px" if "pill" in button else f"{_number(button, min(radius, 12), 0, 40):g}px",
        "radius-chip": "99px" if radius >= 8 else f"{radius:g}px",
    }
    kind = asked.get("shadow", "soft").strip().lower()
    if "hard" in kind:
        shadows = ("3px 3px 0 var(--ink)", "6px 6px 0 var(--ink)", "10px 10px 0 var(--ink)")
        corners |= {"card-line": "2px", "card-edge": "var(--ink)", "btn-line": "2px", "btn-edge": "var(--ink)"}
    elif "none" in kind or "flat" in kind:
        shadows = ("none", "0 0 0 1.5px var(--line-strong)", "0 24px 60px -16px rgb(0 0 0 / 0.35)")
    else:
        shadows = (
            "0 1px 2px rgb(0 0 0 / 0.05)",
            "0 2px 4px rgb(0 0 0 / 0.05), 0 14px 30px -10px rgb(0 0 0 / 0.2)",
            "0 24px 70px -14px rgb(0 0 0 / 0.38)",
        )
    small, large = SPACES.get(asked.get("density", "").strip().lower(), SPACES["normal"])
    steps = (4, 8, 12, 16, 24, 32, 48, 64, 96)
    return corners | dict(zip(("shadow-s", "shadow-m", "shadow-l"), shadows, strict=True)) | {
        **{f"s{index}": f"{step}px" for index, step in enumerate(steps, 1)},
        "gutter": _between(16, 40),
        "section": _between(small, large),
        "wide": f"{_number(asked.get('width', ''), 1200, 720, 1600):g}px",
        "fast": "0.16s ease-out",
        "ease": "cubic-bezier(0.2, 0.7, 0.2, 1)",
    }


def _type(asked: dict[str, str], display: Family, body: Family, is_hindi: bool) -> dict[str, str]:
    ratio = _number(asked.get("ratio", ""), 1.28, 1.12, 1.5)
    base_small, base_large = 16.0, 17.0
    values = {
        "font-display": f'"{display.name}", {display.stack}',
        "font-body": f'"{body.name}", {body.stack}',
        "text-xs": "0.78rem",
        "text-s": "0.89rem",
        "text-m": _between(base_small, base_large),
    }
    small_ratio = 1 + (ratio - 1) * 0.72
    for power, name in enumerate(("l", "xl", "2xl", "3xl", "4xl"), 1):
        values[f"text-{name}"] = _between(base_small * small_ratio**power, base_large * ratio**power)
    weight = _number(asked.get("weight", ""), 700, 300, 900)
    if not display.is_variable:
        weight = min(display.weights, key=lambda there: abs(there - weight))
    tracking = _number(asked.get("tracking", ""), -0.02, -0.06, 0.1)
    return values | {
        "display-weight": f"{weight:g}",
        "tracking": "0" if is_hindi else f"{tracking:g}em",
        "leading": "1.75" if is_hindi else "1.6",
        "leading-tight": "1.3" if is_hindi else f"{_number(asked.get('leading', ''), 1.1, 0.88, 1.4):g}",
    }


def _between(small: float, large: float) -> str:
    """A size that grows with the screen, in rem so that it also follows the letter size chosen in the browser."""
    slope = (large - small) / (LARGE_SCREEN - SMALL_SCREEN)
    start = small - slope * SMALL_SCREEN
    low, high = sorted((small, large))
    return f"clamp({low / 16:.4g}rem, {start / 16:.4g}rem + {slope * 100:.4g}vw, {high / 16:.4g}rem)"


def _number(text: str, otherwise: float, least: float, most: float) -> float:
    found = re.search(r"-?\d*\.?\d+", text)
    return min(max(float(found[0]), least), most) if found else otherwise
