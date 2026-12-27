"""Saves pictures of the page for the checks that need eyes (F1 and F10): python tests\\look.py {folder}

Every state, the card and the panels at the sizes of F1, one sheet per size with all of them, and one sheet with the reactor."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]

import limits                                                                                                           # noqa: E402
from devtools import HeadlessEdge                                                                                 # noqa: E402
from page_tools import A_VOWEL, SCENES, SIZES, STATES, VOICE_SCENES, hold, new_page, prepare, prepare_voice, send, settle, show, state     # noqa: E402


def sheet(files: list[tuple[str, Path]], columns: int, scale: float, target: Path) -> None:
    """Puts several pictures on one, with their names."""
    images = [(name, Image.open(file).convert("RGB")) for name, file in files]
    width, height = (round(v * scale) for v in images[0][1].size)
    rows = -(-len(images) // columns)
    whole = Image.new("RGB", (columns * (width + 8), rows * (height + 26)), "#404040")
    draw = ImageDraw.Draw(whole)
    for n, (name, image) in enumerate(images):
        x, y = n % columns * (width + 8), n // columns * (height + 26)
        whole.paste(image.resize((width, height), Image.Resampling.LANCZOS), (x, y + 20))
        draw.text((x + 4, y + 4), name, fill="white")
    whole.save(target)


def main(folder: Path) -> None:
    limits.hold()
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        edge = HeadlessEdge(Path(temporary) / "profile")
        try:
            for size in SIZES:
                files = []
                for name in (*SCENES, *VOICE_SCENES):
                    page = new_page(edge, size)
                    show(page, Path(temporary))
                    (prepare if name in SCENES else prepare_voice)(page, name)
                    files.append((f"{size}: {name}", folder / f"{size}-{name.replace(' ', '-')}.png"))
                    page.screenshot(files[-1][1])
                    page.close()
                sheet(files, 4, 0.5 if size != "large" else 0.32, folder / f"sheet-{size}.png")
            reactors = []
            for name in STATES:
                for level in ((0, 1, 10, 20) if name in ("listening", "speaking") else (0,)):
                    page = new_page(edge)
                    show(page, Path(temporary))
                    send(page, state(name))
                    hold(page, level, [round(tone * level / 20) for tone in A_VOWEL])
                    settle(page, 0.4)
                    file = folder / f"reactor-{name}-{level}.png"
                    page.screenshot(file)
                    left, top, right, bottom = page.run("""(() => { const a = document.querySelector("svg").getBoundingClientRect(), b = document.getElementById("hint").getBoundingClientRect();
                      return [a.left - 10, a.top - 10, a.right + 10, b.bottom + 6]; })()""")
                    Image.open(file).crop((round(left), round(top), round(right), round(bottom))).resize((300, 380)).save(file)
                    reactors.append((f"{name}, level {level}", file))
                    page.close()
            sheet(reactors, 5, 1, folder / "sheet-reactor.png")
        finally:
            edge.close()
    print(f"{len(list(folder.glob('*.png')))} pictures in {folder}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
