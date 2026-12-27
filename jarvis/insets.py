"""Pictures of the owner's inside documents and drawings: what they are made of, and how large they come out."""

from __future__ import annotations

import base64
import html
import itertools
import math
import textwrap
from dataclasses import dataclass, replace
from io import BytesIO
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Sequence

LONGEST_TO_SEE = 1000
# So many points of a picture come into a millimetre at least, because it would look coarse otherwise.
COARSE = 96 / 25.4
# On a slide one sits further away.
COARSE_ON_SLIDE = 72
# Beside others, a small one is made as high as that all the same: in millimetres, and on a slide in inches.
LOWEST, LOWEST_ON_SLIDE = 40, 1.5
GAP, GAP_ON_SLIDE = 4, 0.25
SMALL_ON_SLIDE = 1.5
# The size of the letters
CAPTION, CAPTION_ON_SLIDE = 9, 14
CAPTION_INK = "595959"
# On a slide, in inches: how wide a letter is, and how narrow a caption may become
LETTER, NARROWEST = CAPTION_ON_SLIDE / 2 / 72, 1.8
# Pictures shrink step by step until there is room for them and their captions.
SMALLER, NOTHING_LEFT = 0.97, 0.01
# So many letters a caption may have. It is cut when the pictures would lose too much of their size to it.
CAPTIONS_ON_SLIDE, MOST_LOST = (400, 60), 3


@dataclass(frozen=True)
class Inset:
    """One of the owner's pictures. data: a JPEG, or a PNG if one can look through some of it or if it is drawn."""

    path: str
    data: bytes
    width: int
    height: int

    def smaller(self, longest: int) -> Inset:
        """The same one with fewer points, if it has more than that on its longer side."""
        from PIL import Image

        from jarvis.pictures import JPEG_QUALITY

        if max(self.width, self.height) <= longest:
            return self
        file = BytesIO()
        with Image.open(BytesIO(self.data), formats=("JPEG", "PNG")) as picture:
            kind = picture.format
            picture.thumbnail((longest, longest))
            picture.save(file, kind, quality=JPEG_QUALITY)
            return Inset(self.path, file.getvalue(), *picture.size)

    def to_see(self) -> bytes:
        """A smaller JPEG on white, for Claude."""
        from PIL import Image

        from jarvis.pictures import pack, upright

        with Image.open(BytesIO(self.data), formats=("JPEG", "PNG")) as picture:
            return pack(upright(picture, LONGEST_TO_SEE, LONGEST_TO_SEE))

    @property
    def address(self) -> str:
        kind = "png" if self.data.startswith(b"\x89PNG") else "jpeg"
        return f"data:image/{kind};base64,{base64.b64encode(self.data).decode()}"


@dataclass(frozen=True)
class Shown:
    """A picture as it stands in a document. caption: the words below it, or none. size: small, large, or neither."""

    inset: Inset
    caption: str = ""
    size: str = ""

    @property
    def share(self) -> float:
        """How many times as wide as high it is."""
        return self.inset.width / self.inset.height


def in_a_row(shown: Sequence[Shown], wide: float, high: float) -> list[tuple[float, float]]:
    """How large pictures beside each other come out, in millimetres: equally high, and as large as there is room."""
    height = min(high, _fine(shown, COARSE, LOWEST), (wide - GAP * (len(shown) - 1)) / sum(one.share for one in shown))
    return [(one.share * height, height) for one in shown]


def _fine(shown: Sequence[Shown], coarse: float, lowest: float) -> float:
    """How high pictures beside each other may be. A tiny one among them doesn't make the others tiny."""
    height = min(one.inset.height for one in shown) / coarse
    return max(height, lowest) if len(shown) > 1 else height


@dataclass(frozen=True)
class Spot:
    """Where a picture and the words below it stand in a field of a slide, all in inches. caption: cut if it is much too
    long for the field."""

    left: float
    top: float
    width: float
    height: float
    caption: str
    words_left: float
    words_width: float
    words_height: float


def in_a_field(shown: Sequence[Shown], wide: float, high: float, in_the_middle: bool = False) -> list[Spot]:
    """Where pictures stand that have a field of a slide to themselves: in as many rows as make them largest. They begin
    at the top, or stand in the middle of its height."""
    best = _best_rows([replace(one, caption="") for one in shown], wide, high)
    wanted = _area(best) / MOST_LOST
    for longest in CAPTIONS_ON_SLIDE:
        cut = [replace(one, caption=textwrap.shorten(one.caption, longest, placeholder=" …")) for one in shown]
        if _area(spots := _best_rows(cut, wide, high)) >= wanted:
            best = spots
            break
    lowest = max(spot.top + spot.height + spot.words_height for spot in best)
    down = (high - lowest) / 2 if in_the_middle else 0
    return [replace(spot, top=spot.top + down) for spot in best]


def _best_rows(shown: Sequence[Shown], wide: float, high: float) -> list[Spot]:
    return max((_in_rows(shown, count, wide, high) for count in range(1, len(shown) + 1)), key=_area)


def _area(spots: Sequence[Spot]) -> float:
    return sum(spot.width * spot.height for spot in spots)


def _in_rows(shown: Sequence[Shown], count: int, wide: float, high: float) -> list[Spot]:
    """Nothing if there isn't room for them in that many rows."""
    each, more = divmod(len(shown), count)
    ends = [n * each + min(n, more) for n in range(count + 1)]
    rows = [shown[start:end] for start, end in itertools.pairwise(ends)]
    heights = [_fine(row, COARSE_ON_SLIDE, LOWEST_ON_SLIDE) for row in rows]
    for n, row in enumerate(rows):
        if any(one.size == "small" for one in row):
            heights[n] = min(heights[n], SMALL_ON_SLIDE)
        while not _cells(row, heights[n], wide):
            heights[n] *= SMALLER
            if heights[n] < NOTHING_LEFT:
                return []
    while True:
        spots, top = [], 0.0
        for row, height in zip(rows, heights, strict=True):
            left, words = 0.0, 0.0
            for one, cell in zip(row, _cells(row, height, wide), strict=True):
                width, below = one.share * height, _words_height(one.caption, cell)
                spots.append(Spot(left + (cell - width) / 2, top, width, height, one.caption, left, cell, below))
                left, words = left + cell + GAP_ON_SLIDE, max(words, below)
            top += height + words + GAP_ON_SLIDE
        if top - GAP_ON_SLIDE <= high:
            return spots
        # The captions need more room when the pictures become narrower, so this goes on in small steps.
        heights = [height * SMALLER for height in heights]
        if min(heights) < NOTHING_LEFT:
            return []


def _cells(row: Sequence[Shown], height: float, wide: float) -> list[float]:
    """How much of the width each picture gets with its caption, or nothing if there isn't enough of it."""
    needs = [max(one.share * height, min(NARROWEST, len(one.caption) * LETTER)) for one in row]
    rest = wide - GAP_ON_SLIDE * (len(row) - 1) - sum(needs)
    # What is left is shared out, so that the captions need fewer lines.
    return [need + rest / len(row) for need in needs] if rest >= -0.001 else []


def _words_height(caption: str, wide: float) -> float:
    return 0.12 + math.ceil(len(caption) * LETTER / wide) * CAPTION_ON_SLIDE * 1.3 / 72 if caption else 0.0


def add_to_word(document: Any, shown: Sequence[Shown], wide: float, high: float, on_new_page: bool = False) -> None:
    """One stands in a paragraph of its own, several in a table without lines."""
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm

    sizes = in_a_row(shown, wide, high)
    if len(shown) == 1:
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.page_break_before = on_new_page
        _put_in_word(paragraph, shown[0], sizes[0])
        if shown[0].caption:
            document.add_paragraph(shown[0].caption, style="Caption")
        return
    if on_new_page:
        document.add_page_break()
    table = document.add_table(1, len(shown))
    table.alignment, table.autofit = WD_TABLE_ALIGNMENT.CENTER, False
    margins = OxmlElement("w:tblCellMar")
    for side in ("left", "right"):
        margin = OxmlElement(f"w:{side}")
        margin.set(qn("w:w"), str(Mm(GAP / 2).twips))
        margin.set(qn("w:type"), "dxa")
        margins.append(margin)
    table._tbl.tblPr.append(margins)
    table._tbl.tr_lst[0].get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    for column, cell, one, size in zip(table.columns, table.rows[0].cells, shown, sizes, strict=True):
        column._gridCol.w = cell.width = Mm(size[0] + GAP)
        _put_in_word(cell.paragraphs[0], one, size)
        if one.caption:
            cell.add_paragraph(one.caption, style="Caption")
    document.add_paragraph()


def _put_in_word(paragraph: Any, one: Shown, size: tuple[float, float]) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Mm, Pt

    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = bool(one.caption)
    paragraph.paragraph_format.space_after = Pt(4 if one.caption else 10)
    width, height = size
    picture = paragraph.add_run().add_picture(BytesIO(one.inset.data), Mm(width), Mm(height))
    picture._inline.docPr.set("descr", one.caption)


def add_to_slide(slide: Any, shown: Sequence[Shown], field: tuple[float, ...], in_the_middle: bool = False) -> None:
    """field: its left and upper edge, its width and its height, in inches."""
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    left, top, wide, high = field
    for one, spot in zip(shown, in_a_field(shown, wide, high, in_the_middle), strict=True):
        place = (left + spot.left, top + spot.top, spot.width, spot.height)
        picture = slide.shapes.add_picture(BytesIO(one.inset.data), *map(Inches, place))
        picture._element.nvPicPr.cNvPr.set("descr", one.caption)
        if not spot.caption:
            continue
        place = (left + spot.words_left, top + spot.top + spot.height, spot.words_width, spot.words_height)
        frame = slide.shapes.add_textbox(*map(Inches, place)).text_frame
        frame.word_wrap = True
        frame.margin_left = frame.margin_right = frame.margin_bottom = 0
        frame.margin_top = Inches(0.06)
        paragraph = frame.paragraphs[0]
        paragraph.alignment = PP_ALIGN.CENTER
        run = paragraph.add_run()
        run.text, run.font.size = spot.caption, Pt(CAPTION_ON_SLIDE)
        run.font.color.rgb = RGBColor.from_string(CAPTION_INK)


def as_html(shown: Sequence[Shown], wide: float, high: float) -> str:
    """For a page that is printed. The addresses are the pictures themselves."""
    parts = []
    for one, (width, height) in zip(shown, in_a_row(shown, wide, high), strict=True):
        words = html.escape(one.caption)
        below = f"<figcaption>{words}</figcaption>" if words else ""
        picture = f'<img src="{one.inset.address}" alt="{words}" style="height: {height:.1f}mm">'
        parts.append(f'<div style="width: {width:.1f}mm">{picture}{below}</div>')
    return f"<figure class=pictures>{''.join(parts)}</figure>"
