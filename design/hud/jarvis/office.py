"""Putting documents together: Word, Excel, PowerPoint and PDF, out of the markdown that Claude writes.

Nothing in them can run: there are no macros, and a formula only calculates with its own workbook.
"""

from __future__ import annotations

import html
import math
import re
import textwrap
from dataclasses import replace
from functools import partial
from io import BytesIO
from typing import TYPE_CHECKING, Any

from jarvis.charts import (
    FONT,
    HINDI_FONT,
    NO_NUMBERS,
    NOTHING,
    ORDER,
    Chart,
    add_to_sheet,
    add_to_slide,
    add_to_word,
    as_drawing,
    chart_of,
    number_in,
)
from jarvis.errors import ToolFailed
from jarvis.insets import CAPTION, CAPTION_INK, Shown, as_html
from jarvis.insets import add_to_slide as add_pictures_to_slide
from jarvis.insets import add_to_word as add_pictures_to_word
from jarvis.markdown import Block, Picture, blocks_of, pieces_of, plain_text

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence

    from jarvis.insets import Inset

    # The pictures of a document, by the paths that stand in its text
    Insets = Mapping[str, Inset]

# How high a line is, measured by the size of its letters. The Indian ones have signs above and below.
LINE, INDIAN_LINE = 1.2, 1.4
_LETTER = "[\u0900-\u0dff\u200c\u200d]"
# Such letters, together with the numbers and signs between them
INDIAN = re.compile(rf"({_LETTER}+(?:[\s\d.,:;!?'\"()\u2013\u2014-]+{_LETTER}+)*)")
CODE_FONT = "Consolas"
# On paper of the size A4, in millimetres
PAGE_WIDTH, PAGE_HEIGHT, PAGE_MARGIN = 210, 297, 22
ACCENT = "1F4E79"
SHADE = "DCE6F1"

# How much room there is on a page of a PDF, and how high pictures are at most: a small one, such as a logo, one between
# other things, and one with a page of its own, where its caption and the title of the whole need room, too
PRINTED_WIDTH, SMALL_PICTURE, PICTURE_HEIGHT, WHOLE_PAGE, TITLE_HEIGHT = 174, 30, 100, 238, 24

# What Office can't store
NOT_ALLOWED = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")

LONGEST_SHEET_NAME = 31
NOT_IN_SHEET_NAME = re.compile(r"[\[\]:*?/\\]")
WIDEST_COLUMN = 60
# The width of a sheet, in letters: from the first on, text below the table goes on in the next row, and from the second
# on, it is printed across.
WIDTH_OF_TEXT, TOO_WIDE_FOR_UPRIGHT = 80, 100
# So many charts below each other fit on a sheet that is printed across.
CHARTS_ACROSS = 1.8
MOST_CELLS = 200_000
LONGEST_CELL = 32_000
# These get something from outside the workbook, or start something.
REACHES_OUT = re.compile(
    r"\b(?:WEBSERVICE|HYPERLINK|IMAGE|RTD|CALL|REGISTER|REGISTER\.ID|FILTERXML|EXEC|DDE|CUBE\w*|STOCKHISTORY)\s*\("
    r"|[|\[\]]|\\\\|://",
    re.IGNORECASE,
)

FUNCTION = re.compile(r"([A-Z][A-Z0-9.]*)\s*\(", re.IGNORECASE)
IN_QUOTES = re.compile("\"[^\"]*\"|'[^']*'")
TOO_NEW = (
    "Not every Excel knows {name}(). Use functions that were there before 2010, such as INDEX with MATCH instead of "
    "XLOOKUP, IF inside IF instead of IFS, or & instead of TEXTJOIN. Nothing was made."
)

MOST_SLIDES = 80
MOST_LINES_ON_SLIDE = 9
MOST_UNDER_TITLE = 2
# How much room there is on a slide below the heading, in points
ROOM_WIDE, ROOM_HIGH = 842, 385
# The sizes that letters on a slide may have, the best one first. In a table with many columns they are smaller.
TEXT_SIZES, TABLE_SIZES, SMALL_TABLE_SIZES, MANY_COLUMNS = (24, 20, 16, 12), (18, 14, 12), (12, 10), 8
CODE_SIZE = 16
# Pictures stand at the right of the text. So many of them, or so many without text, fit on one slide.
ROOM_BESIDE, MOST_BESIDE, MOST_ON_SLIDE = 430, 2, 4
NOTES = re.compile(r"(?:speaker )?notes?:\s*", re.IGNORECASE)

ORDER_ALONE = re.compile(rf"^[ \t]*{ORDER.pattern}", re.IGNORECASE | re.MULTILINE)
# The height of a chart, in millimetres. In Excel it covers so many rows, with one or two free below it.
CHART_HEIGHT, ROWS_OF_CHART = 85, 18

Rows = tuple[tuple[str, ...], ...]

EMPTY = "content is empty, so there is nothing to make a document of."
NO_PICTURES_IN_EXCEL = "Pictures go into Word, PowerPoint and PDF files, not into Excel. Nothing was made."


def pictures_in(content: str) -> list[str]:
    """The paths of all pictures that a document needs, each of them once."""
    return list(dict.fromkeys(picture.path for block in _blocks(content) for picture in block.pictures))


def make_word(content: str, title: str, insets: Insets | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    blocks = _blocks(content)
    document = Document()
    page = document.sections[0]
    page.page_width, page.page_height = Mm(PAGE_WIDTH), Mm(PAGE_HEIGHT)
    page.left_margin = page.right_margin = page.top_margin = page.bottom_margin = Mm(PAGE_MARGIN)
    document.core_properties.title = title
    document.core_properties.author = ""
    for language in document.styles.element.iter(qn("w:lang")):
        language.set(qn("w:bidi"), "hi-IN")
    _set_font(document.styles["Normal"], 11)
    for name in ("List Bullet", "List Number"):
        document.styles[name].paragraph_format.space_after = Pt(4)
    for level in range(1, 5):
        style = document.styles[f"Heading {level}"]
        _set_font(style, {1: 18, 2: 14, 3: 12}.get(level, 11))
        style.font.color.rgb = RGBColor.from_string(ACCENT)
    below = document.styles["Caption"]
    _set_font(below, CAPTION)
    below.font.bold, below.font.color.rgb = False, RGBColor.from_string(CAPTION_INK)
    below.paragraph_format.alignment, below.paragraph_format.space_after = WD_ALIGN_PARAGRAPH.CENTER, Pt(10)
    if has_title := _has_title(blocks):
        heading = document.add_heading(level=0)
        _set_font(document.styles["Title"], 26)
        heading.paragraph_format.space_after = Pt(12)
        _fill(heading, blocks.pop(0).text)
    numbers = _Numbers(document)
    is_album = _is_album(blocks)
    for n, block in enumerate(blocks):
        if block.pictures:
            numbers.end()
            high = _height_for(block, is_album, has_title and n == 0)
            wide = PAGE_WIDTH - 2 * PAGE_MARGIN
            add_pictures_to_word(document, _shown(block, insets), wide, high, on_new_page=is_album and n > 0)
        else:
            _add_to_word(document, block, numbers)
    return _saved(document)


def make_excel(content: str, title: str) -> bytes:
    """Every table becomes a sheet, with the heading above it as its name. It always begins in the first row, so that
    whoever writes a formula knows where its numbers are. Other text goes below it."""
    from openpyxl import Workbook

    blocks = _blocks(content)
    if any(block.pictures for block in blocks):
        raise ToolFailed(NO_PICTURES_IN_EXCEL)
    if not any(block.kind == "table" for block in blocks):
        raise ToolFailed("An Excel file needs at least one markdown table in content. Nothing was made.")
    if sum(len(row) for block in blocks for row in block.rows) > MOST_CELLS:
        raise ToolFailed(f"That is more than {MOST_CELLS} cells, which is too much for one file. Nothing was made.")
    book = Workbook()
    book.remove(book.active)
    book.properties.title = title
    book.properties.creator = ""
    for name, rows, lines, charts in _sheets(blocks, title):
        _add_sheet(book, _sheet_name(name, book.sheetnames), rows, lines, charts)
    return _saved(book)


def make_slides(content: str, title: str, insets: Insets | None = None) -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    slides = _slides(_blocks(content), title)
    if len(slides) > MOST_SLIDES:
        raise ToolFailed(f"That would be {len(slides)} slides. {MOST_SLIDES} is the most. Nothing was made.")
    show = Presentation()
    show.slide_width, show.slide_height = Inches(13.333), Inches(7.5)
    show.core_properties.title = title
    show.core_properties.author = ""
    for n, (heading, blocks, notes) in enumerate(slides):
        shown = [one for block in blocks for one in _shown(block, insets)]
        blocks = [block for block in blocks if not block.pictures]
        is_title = n == 0 and len(blocks) <= MOST_UNDER_TITLE and all(block.kind == "text" for block in blocks)
        if heading or blocks:
            _add_slide(show, heading, blocks, notes, shown, is_first=is_title and len(shown) <= 1)
        else:
            _add_picture_slide(show, shown, notes)
    _add_marks(show)
    return _saved(show)


def make_page(content: str, title: str, insets: Insets | None = None) -> str:
    """A web page for printing. Everything is escaped, and it asks nothing of anybody."""
    blocks = _blocks(content)
    parts = [f"<h1 class=title>{_inline(blocks.pop(0).text)}</h1>"] if _has_title(blocks) else []
    has_title, is_album = bool(parts), _is_album(blocks)
    lists: list[str] = []
    for n, block in enumerate(blocks):
        while lists and (block.kind != "item" or len(lists) > block.level + 1):
            parts.append(f"</{lists.pop()}>")
        if block.kind == "item":
            tag = "ol" if block.number else "ul"
            if len(lists) == block.level + 1 and lists[-1] != tag:
                parts.append(f"</{lists.pop()}>")
            while len(lists) < block.level + 1:
                parts.append(f"<ol start={block.number}>" if tag == "ol" else "<ul>")
                lists.append(tag)
        if block.pictures:
            high = _height_for(block, is_album, has_title and n == 0)
            parts.append(as_html(_shown(block, insets), PRINTED_WIDTH, high))
        else:
            parts.append(_as_html(block))
    parts += [f"</{tag}>" for tag in reversed(lists)]
    look = {"font": FONT, "hindi": HINDI_FONT, "accent": ACCENT, "shade": SHADE, "ink": CAPTION_INK}
    kind = "album" if is_album else "text"
    return PAGE.format(title=html.escape(title), kind=kind, body="\n".join(parts), **look)


PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>{title}</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<style>
@page {{ size: A4; margin: 20mm 18mm; }}
body {{ font: 11pt/1.45 {font}, "Segoe UI", "{hindi}", sans-serif; color: #1a1a1a; }}
h1, h2, h3, h4, h5, h6 {{ color: #{accent}; line-height: 1.25; margin: 1.2em 0 .4em; break-after: avoid; }}
h1 {{ font-size: 18pt; }} h1.title {{ font-size: 24pt; margin-top: 0; }}
h2 {{ font-size: 14pt; }} h3 {{ font-size: 12pt; }}
p, li {{ orphans: 2; widows: 2; }}
table {{ border-collapse: collapse; margin: .8em 0; width: 100%; }}
th, td {{ border: 1px solid #b8c4d0; padding: 4px 8px; text-align: left; vertical-align: top; }}
th {{ background: #{shade}; }} tr {{ break-inside: avoid; }}
.number {{ text-align: right; white-space: nowrap; }}
pre, code {{ font-family: {code_font}, monospace; font-size: 9.5pt; }}
pre {{ background: #f3f5f7; padding: 8px 10px; white-space: pre-wrap; overflow-wrap: anywhere; }}
blockquote {{ margin: .8em 0; padding-left: 12px; border-left: 3px solid #{accent}; color: #444; }}
figure {{ margin: .8em 0; break-inside: avoid; }} svg {{ width: 100%; height: auto; }}
.pictures {{ display: flex; justify-content: center; gap: 4mm; }} .pictures img {{ display: block; width: 100%; }}
figcaption {{ margin-top: 2mm; font-size: {caption}pt; line-height: 1.35; text-align: center; color: #{ink}; }}
.album .pictures + .pictures {{ margin-top: 0; break-before: page; }}
a {{ color: #{accent}; }} hr {{ border: 0; border-top: 1px solid #b8c4d0; margin: 1.2em 0; }}
</style></head><body class={kind}>
{body}
</body></html>
""".replace("{code_font}", CODE_FONT).replace("{caption}", str(CAPTION))


def _blocks(content: str) -> list[Block]:
    # Two charts of a table may stand in two lines, one right after the other.
    content = ORDER_ALONE.sub(lambda order: f"\n{order[0].strip()}\n", NOT_ALLOWED.sub("", content))
    blocks = list(_with_charts(blocks_of(content)))
    if not blocks:
        raise ToolFailed(EMPTY)
    return blocks


def _with_charts(blocks: list[Block]) -> Iterator[Block]:
    """A line such as "Chart: lines" becomes a chart of the table above it."""
    rows: Rows = ()
    for block in blocks:
        text = plain_text(block.text)
        if block.kind == "text" and ORDER.match(text):
            if not rows:
                raise ToolFailed(NO_NUMBERS)
            yield Block("chart", text, rows=rows)
            continue
        rows = block.rows
        yield block


def _has_title(blocks: list[Block]) -> bool:
    """Whether the first heading stands above all the others, so that it is the title of the whole."""
    first, *rest = blocks
    return first.kind == "heading" and all(block.level > first.level for block in rest if block.kind == "heading")


def _is_album(blocks: list[Block]) -> bool:
    """Whether there is nothing but pictures below the title. Every line of them gets a page of its own then."""
    return bool(blocks) and all(block.pictures for block in blocks)


def _height_for(block: Block, is_album: bool, is_below_title: bool) -> float:
    """How high the pictures of a line are at most, in millimetres."""
    if is_album:
        return WHOLE_PAGE - (TITLE_HEIGHT if is_below_title else 0)
    heights = {"small": SMALL_PICTURE, "large": WHOLE_PAGE}
    return min(heights.get(picture.size, PICTURE_HEIGHT) for picture in block.pictures)


def _shown(block: Block, insets: Insets | None) -> list[Shown]:
    return [Shown((insets or {})[picture.path], picture.caption, picture.size) for picture in block.pictures]


def _saved(document: Any) -> bytes:
    file = BytesIO()
    document.save(file)
    return file.getvalue()


# Word


class _Numbers:
    """Every numbered list of its own begins with its own number. Word would count on from the list before."""

    def __init__(self, document: Any) -> None:
        self._numbering = document.part.numbering_part.element
        self._style = document.styles["List Number"].element.pPr.numPr.numId.val
        self._now: dict[int, int] = {}

    def end(self) -> None:
        self._now.clear()

    def give(self, paragraph: Any, block: Block) -> None:
        for deeper in [level for level in self._now if level > block.level]:
            del self._now[deeper]
        if block.level not in self._now:
            kind = next(num for num in self._numbering.num_lst if num.numId == self._style).abstractNumId.val
            num = self._numbering.add_num(kind)
            num.add_lvlOverride(ilvl=0).add_startOverride(block.number)
            self._now[block.level] = num.numId
        numbered = paragraph._p.get_or_add_pPr().get_or_add_numPr()
        numbered.get_or_add_numId().val = self._now[block.level]
        numbered.get_or_add_ilvl().val = 0


def _set_font(style: Any, size: int) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    style.font.name, style.font.size = FONT, Pt(size)
    properties = style.element.get_or_add_rPr()
    fonts = properties.get_or_add_rFonts()
    for theme in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        fonts.attrib.pop(qn(theme), None)
    # Indian letters have a font and a size of their own.
    fonts.set(qn("w:cs"), HINDI_FONT)
    for old in properties.findall(qn("w:szCs")):
        properties.remove(old)
    indian = OxmlElement("w:szCs")
    indian.set(qn("w:val"), str(2 * size))
    properties.sz.addnext(indian)


def _add_to_word(document: Any, block: Block, numbers: _Numbers) -> None:
    from docx.shared import Cm, Mm

    if block.kind != "item":
        numbers.end()
    match block.kind:
        case "heading":
            _fill(document.add_heading(level=min(block.level, 4)), block.text)
        case "item":
            paragraph = document.add_paragraph(style="List Number" if block.number else "List Bullet")
            if block.number:
                numbers.give(paragraph, block)
            if block.level:
                paragraph.paragraph_format.left_indent = Cm(0.63 + 0.63 * block.level)
            _fill(paragraph, block.text)
        case "table":
            _add_word_table(document, block.rows)
        case "chart":
            chart = chart_of(block)
            add_to_word(document, chart, Mm(PAGE_WIDTH - 2 * PAGE_MARGIN), Mm(CHART_HEIGHT * chart.stretch))
        case "code":
            _fill_code(document.add_paragraph(), block.text)
        case "quote":
            _fill(document.add_paragraph(style="Intense Quote"), block.text)
        case "line":
            _draw_line(document.add_paragraph())
        case _:
            _fill(document.add_paragraph(), block.text)


def _fill(paragraph: Any, text: str, bold: bool = False) -> None:
    for piece in pieces_of(text):
        add = partial(_add_link, paragraph, piece.address) if piece.address else paragraph.add_run
        for run in _runs_of(piece.text, add):
            if piece.bold or bold:
                run.bold = run.font.cs_bold = True
            if piece.italic:
                run.italic = run.font.cs_italic = True
            if piece.code:
                run.font.name = CODE_FONT


def _fill_code(paragraph: Any, text: str) -> None:
    from docx.shared import Pt

    for run in _runs_of(text, paragraph.add_run):
        run.font.name, run.font.size = CODE_FONT, Pt(9.5)


def _runs_of(text: str, add: Callable[[], Any]) -> Iterator[Any]:
    """Word 2007 shows boxes in place of Indian letters unless they have a run of their own with this mark."""
    for n, part in enumerate(INDIAN.split(text)):
        if part:
            run = add()
            run.text = part
            if n % 2:
                run.font.complex_script = True
            yield run


def _add_link(paragraph: Any, address: str) -> Any:
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import RGBColor

    run = paragraph.add_run()
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), paragraph.part.relate_to(address, RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
    run._r.addprevious(link)
    link.append(run._r)
    run.font.underline, run.font.color.rgb = True, RGBColor.from_string(ACCENT)
    return run


def _draw_line(paragraph: Any) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    borders, bottom = OxmlElement("w:pBdr"), OxmlElement("w:bottom")
    for name, value in (("val", "single"), ("sz", "6"), ("space", "1"), ("color", "B8C4D0")):
        bottom.set(qn(f"w:{name}"), value)
    borders.append(bottom)
    properties = paragraph._p.get_or_add_pPr()
    properties.insert_element_before(borders, "w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc", "w:rPr")


def _add_word_table(document: Any, rows: Rows) -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm

    table = document.add_table(len(rows), len(rows[0]), style="Table Grid")
    widths = [Mm(share * (PAGE_WIDTH - 2 * PAGE_MARGIN)) for share in _shares(rows)]
    for column, width in zip(table.columns, widths, strict=True):
        column._gridCol.w = width
    # Asking for one cell at a time reads the whole table every time.
    cells = table._cells
    numbers = _number_columns(rows)
    for n, text in enumerate(text for row in rows for text in row):
        is_head = n < len(rows[0])
        if n % len(widths) in numbers:
            cells[n].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        cells[n].width = widths[n % len(widths)]
        _fill(cells[n].paragraphs[0], text, bold=is_head)
        if is_head:
            shade = OxmlElement("w:shd")
            for name, value in (("val", "clear"), ("color", "auto"), ("fill", SHADE)):
                shade.set(qn(f"w:{name}"), value)
            cells[n]._tc.get_or_add_tcPr().append(shade)
    for n, row in enumerate(table._tbl.tr_lst):
        properties = row.get_or_add_trPr()
        # A row stays on one page.
        properties.append(OxmlElement("w:cantSplit"))
        if n == 0:
            properties.append(OxmlElement("w:tblHeader"))
    document.add_paragraph()


def _number_columns(rows: Rows, first: int = 1) -> set[int]:
    """The columns with nothing but numbers, which are easier to compare when they end below each other. The first one
    names the rows, even if that is with years."""
    found = set()
    for n in range(first, len(rows[0])):
        cells = [plain_text(row[n]).strip() for row in rows[1:]]
        numbers = [cell for cell in cells if number_in(cell)]
        if numbers and all(cell in numbers or cell.casefold() in NOTHING for cell in cells):
            found.add(n)
    return found


def _shares(rows: Rows) -> list[float]:
    """Which part of the width every column gets: more for a longer text, but not everything for the longest."""
    lengths = [min(40, max(len(plain_text(row[n])) for row in rows)) + 3 for n in range(len(rows[0]))]
    return [length / sum(lengths) for length in lengths]


# Excel


def _sheets(blocks: list[Block], title: str) -> list[tuple[str, Rows, list[str], list[Chart]]]:
    """The name, the table, the lines below it and the charts beside it."""
    sheets: list[tuple[str, Rows, list[str], list[Chart]]] = []
    name, is_new, began = title, False, 0
    waiting: list[str] = []
    for block in blocks:
        if block.kind == "heading":
            if is_new:
                waiting.insert(began, name)
            name, is_new, began = plain_text(block.text), True, len(waiting)
        elif block.kind == "table":
            sheets.append((name, block.rows, waiting, []))
            name, is_new, waiting = title, False, []
        elif block.kind == "chart":
            sheets[-1][3].append(chart_of(block, with_formulas=True))
        elif block.text:
            belongs = sheets[-1][2] if sheets and not is_new and not waiting else waiting
            belongs.extend(block.text.splitlines() if block.kind == "code" else [plain_text(block.text)])
    if is_new:
        waiting.insert(began, name)
    if waiting:
        sheets[-1][2].extend(waiting)
    return sheets


def _sheet_name(name: str, taken: Iterable[str]) -> str:
    # Excel takes no apostrophe at either end.
    name = " ".join(NOT_IN_SHEET_NAME.sub(" ", name).split()).strip("'")[:LONGEST_SHEET_NAME].strip() or "Sheet"
    used = {other.casefold() for other in taken}
    candidate, number = name, 2
    while candidate.casefold() in used:
        end = f" {number}"
        candidate, number = f"{name[: LONGEST_SHEET_NAME - len(end)]}{end}", number + 1
    return candidate


def _add_sheet(book: Any, name: str, rows: Rows, below: list[str], charts: list[Chart]) -> None:
    from openpyxl.styles import Alignment, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.properties import PageSetupProperties

    sheet = book.create_sheet(name)
    # Excel puts every number at the right by itself, also one that a formula gives. The head goes there with them.
    numbers = _number_columns([["0" if text.startswith("=") else text for text in row] for row in rows], first=0)
    for n, row in enumerate(rows, 1):
        is_high = any(len(text) > WIDEST_COLUMN for text in row)
        for column, text in enumerate(row, 1):
            cell = sheet.cell(n, column)
            # A formula may hold stars and lines that aren't meant for the eye.
            _put(cell, text if text.startswith("=") else plain_text(text), is_text=n == 1)
            _set_cell_font(cell, text, bold=n == 1)
            side = "right" if column - 1 in numbers else None
            if is_high:
                cell.alignment = Alignment(horizontal=side, wrap_text=len(text) > WIDEST_COLUMN, vertical="top")
            elif side:
                cell.alignment = Alignment(horizontal=side)
            if n == 1:
                cell.fill = PatternFill("solid", fgColor=SHADE)
    wide = 0
    for column in range(len(rows[0])):
        longest = max(len(plain_text(row[column])) if not row[column].startswith("=") else 12 for row in rows)
        width = min(WIDEST_COLUMN, max(8, longest) + 2)
        sheet.column_dimensions[get_column_letter(column + 1)].width = width
        wide += width
    sheet.freeze_panes = "A2"
    if len(rows) > 1:
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(rows[0]))}{len(rows)}"
    cut = partial(textwrap.wrap, width=max(WIDTH_OF_TEXT, wide), drop_whitespace=False)
    for n, line in enumerate([part for line in below for part in cut(line) or [""]], len(rows) + 2):
        _put(sheet.cell(n, 1), line, is_text=True)
        _set_cell_font(sheet.cell(n, 1), line)
    row = 3
    for chart in charts:
        add_to_sheet(sheet, chart, f"{get_column_letter(len(rows[0]) + 2)}{row}")
        row += math.ceil(ROWS_OF_CHART * chart.stretch)
    # Printed, all columns come on one page, and every page begins with the head.
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    # Upright there is room for more charts below each other, so that none is cut in two.
    is_across = wide > TOO_WIDE_FOR_UPRIGHT or 0 < sum(chart.stretch for chart in charts) <= CHARTS_ACROSS
    sheet.page_setup.orientation = "landscape" if is_across else "portrait"
    sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = 1, 0
    sheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    sheet.print_title_rows = "1:1"


def _set_cell_font(cell: Any, text: str, bold: bool = False) -> None:
    """The height of a row follows the font, and in the usual one Hindi would lose its upper signs."""
    from openpyxl.styles import Font

    is_indian = INDIAN.search(text) is not None
    if is_indian or bold:
        cell.font = Font(name=HINDI_FONT if is_indian else FONT, size=11, bold=bold)


def _put(cell: Any, text: str, is_text: bool = False) -> None:
    """Numbers become numbers and formulas formulas. Whatever could reach out of the workbook stays a text."""
    text = text[:LONGEST_CELL]
    if not is_text:
        if number := number_in(text):
            cell.value, cell.number_format = number
            return
        if text.startswith("=") and len(text) > 1 and not REACHES_OUT.search(text):
            _check_functions(text)
            cell.value = text
            return
    cell.value = text
    # Otherwise openpyxl would take everything that begins with = for a formula.
    cell.data_type = "s"


def _check_functions(formula: str) -> None:
    """What came after Excel 2007 is an error there, and in a newer Excel too unless a mark stands in front of it."""
    from openpyxl.utils import FORMULAE

    for name in FUNCTION.findall(IN_QUOTES.sub("", formula)):
        if name.upper() not in FORMULAE:
            raise ToolFailed(TOO_NEW.format(name=name.upper()))


# PowerPoint

Slide = tuple[str, list[Block], list[str]]


def _slides(blocks: list[Block], title: str) -> list[Slide]:
    """A slide begins at every heading of the two highest levels that there are. What stands before the first one goes
    under the title. Nothing but pictures has no headings, so that they get the whole slide."""
    first = [blocks[0]] if _has_title(blocks) else []
    if _is_album(blocks[len(first) :]):
        lines = [("", [block], []) for block in blocks[len(first) :]]
        return [*((block.text, [], []) for block in first), *(part for line in lines for part in _that_fit(line))]
    levels = sorted({block.level for block in blocks if block.kind == "heading"})[:2]
    slides: list[Slide] = []
    for block in blocks:
        if block.kind == "heading" and block.level in levels:
            slides.append((block.text, [], []))
            continue
        if block.kind == "line":
            continue
        if not slides:
            slides.append((title, [], []))
        _, on_it, notes = slides[-1]
        if block.kind in ("text", "quote") and (found := NOTES.match(plain_text(block.text))):
            notes.append(plain_text(block.text)[found.end() :])
            continue
        if block.kind == "chart" and on_it and on_it[-1].kind == "table":
            # The chart holds the same numbers, and a double click shows them.
            on_it.pop()
        on_it.append(block)
    return [part for slide in slides for part in _that_fit(slide)]


def _that_fit(slide: Slide) -> list[Slide]:
    """A table or a chart gets a slide of its own, and what is too long goes on on the next one."""
    heading, blocks, notes = slide
    pictures = [picture for block in blocks for picture in block.pictures]
    room = ROOM_BESIDE if pictures else ROOM_WIDE
    parts: list[list[Block]] = [[]]
    for block in [part for whole in blocks if not whole.pictures for part in _cut(whole)]:
        on_it = [*parts[-1], block]
        lines = sum(other.text.count("\n") + 1 for other in on_it)
        is_full = lines > MOST_LINES_ON_SLIDE or _height_of_text(on_it, TEXT_SIZES[-2], room) > ROOM_HIGH
        if parts[-1] and (is_full or block.rows or parts[-1][-1].rows):
            parts.append([])
        parts[-1].append(block)
    _add_pictures(parts, pictures)
    return [(heading, part, notes if n == 0 else []) for n, part in enumerate(parts)]


def _add_pictures(parts: list[list[Block]], pictures: Sequence[Picture]) -> None:
    """They go beside the text as far as there is room, and the others onto slides of their own behind it."""
    beside = [part for part in parts if part and not part[0].rows]
    for n, part in enumerate(beside):
        share = min(MOST_BESIDE, math.ceil(len(pictures) / (len(beside) - n)))
        if pictures:
            part.append(Block("pictures", pictures=tuple(pictures[:share])))
        pictures = pictures[share:]
    alone = [pictures[at : at + MOST_ON_SLIDE] for at in range(0, len(pictures), MOST_ON_SLIDE)]
    if alone and not parts[0]:
        parts.pop()
    parts.extend([Block("pictures", pictures=tuple(some))] for some in alone)


def _cut(block: Block) -> list[Block]:
    """A table that is too high for one slide becomes several with about as many rows, and each has the head."""
    if block.kind != "table":
        return [block]
    head, *rows = block.rows
    size, shares = _sizes_for(block.rows)[-1], _shares(block.rows)
    room = max(1.0, ROOM_HIGH - _height_of_row(head, size, shares))
    parts = max(1, math.ceil(sum(_height_of_row(row, size, shares) for row in rows) / room))
    each = max(1, math.ceil(len(rows) / parts))
    return [replace(block, rows=(head, *rows[at : at + each])) for at in range(0, max(1, len(rows)), each)]


def _sizes_for(rows: Rows) -> tuple[int, ...]:
    return TABLE_SIZES if len(rows[0]) < MANY_COLUMNS else SMALL_TABLE_SIZES


def _height_of_row(row: tuple[str, ...], size: int, shares: list[float]) -> float:
    """About how many points it needs when its letters have this size."""
    cells = zip(row, shares, strict=True)
    return max(_height_of_line(cell, size, share * ROOM_WIDE - 14) for cell, share in cells) + 8


def _height_of_text(blocks: list[Block], size: int, room: float = ROOM_WIDE) -> float:
    return sum(
        (block.text.count("\n") + 1) * CODE_SIZE * LINE
        if block.kind == "code"
        else _height_of_line(block.text, size, room) + size * 0.2
        for block in blocks
    )


def _height_of_line(text: str, size: int, room: float) -> float:
    """A letter is about half as wide as it is high."""
    lines = math.ceil(max(1, len(text)) / max(1.0, room / (size / 2)))
    return lines * size * (INDIAN_LINE if INDIAN.search(text) else LINE)


def _add_marks(show: Any) -> None:
    """A band beside the title and a short line under every heading. They belong to the layouts, so that nobody moves
    them by accident."""
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches

    under = (Inches(0.9), Inches(1.5), Inches(1.2), Inches(0.05))
    for number, place in ((0, (0, 0, Inches(0.35), show.slide_height)), (1, under), (5, under)):
        mark = show.slides[0].shapes.add_shape(MSO_SHAPE.RECTANGLE, *place)
        mark.fill.solid()
        mark.fill.fore_color.rgb = RGBColor.from_string(ACCENT)
        mark.line.fill.background()
        mark.shadow.inherit = False
        shapes = show.slide_layouts[number].shapes._spTree
        taken = [int(shape_id) for shape_id in shapes.xpath("//p:cNvPr/@id")]
        mark._element.nvSpPr.cNvPr.set("id", str(max(taken) + 1))
        shapes.insert_element_before(mark._element, "p:extLst")


def _add_picture_slide(show: Any, shown: list[Shown], notes: list[str]) -> None:
    # 6 is the layout with nothing on it.
    slide = show.slides.add_slide(show.slide_layouts[6])
    wide, high = show.slide_width.inches, show.slide_height.inches
    add_pictures_to_slide(slide, shown, (0.4, 0.4, wide - 0.8, high - 0.8), in_the_middle=True)
    if notes:
        slide.notes_slide.notes_text_frame.text = "\n".join(notes)


def _add_slide(
    show: Any, heading: str, blocks: list[Block], notes: list[str], shown: list[Shown], is_first: bool
) -> None:
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Emu, Inches, Pt

    # 0 is the layout for a title, 1 the one with text, 5 the one with nothing but a heading.
    has_table = any(block.rows for block in blocks)
    has_text = not has_table and (blocks or not shown)
    slide = show.slides.add_slide(show.slide_layouts[0 if is_first else 1 if has_text else 5])
    top = slide.shapes.title
    top.text_frame.text = plain_text(heading)
    top.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
    margin, wide = Inches(0.8), Emu(show.slide_width - 2 * Inches(0.8))
    # With pictures, the text takes the left half.
    is_shared = bool(shown) and (is_first or bool(blocks))
    half = Inches(6.1) if is_shared else wide
    if is_first:
        top.left, top.top, top.width, top.height = margin, Inches(1.4), half, Inches(2.4)
    else:
        top.left, top.top, top.width, top.height = margin, Inches(0.35), wide, Inches(1.1)
    is_short = len(heading) <= (28 if is_first and shown else 55)
    size = (44 if is_first else 32) if is_short else (34 if is_first else 24)
    top.text_frame.paragraphs[0].alignment = PP_ALIGN.LEFT
    for run in top.text_frame.paragraphs[0].runs:
        run.font.size, run.font.bold = Pt(size), True
        run.font.color.rgb = RGBColor.from_string(ACCENT)
    if has_table:
        table = next(block for block in blocks if block.rows)
        if table.kind == "chart":
            chart = chart_of(table)
            if chart.title.casefold() == plain_text(heading).casefold():
                chart = replace(chart, title="")
            add_to_slide(slide, chart, margin, Inches(1.75), wide, Inches(5.35), 14)
        else:
            _add_slide_table(slide, table.rows, margin, wide)
    elif blocks:
        body = slide.placeholders[1]
        height = Inches(1.8 if is_first else 5.4)
        body.left, body.top, body.width, body.height = margin, Inches(3.9 if is_first else 1.75), half, height
        _fill_body(body.text_frame, blocks, is_first, ROOM_BESIDE if shown else ROOM_WIDE)
    elif len(slide.placeholders) > 1:
        # Left empty, it would say "Click to add text".
        unused = slide.placeholders[1]._element
        unused.getparent().remove(unused)
    if shown:
        left = margin + half + Inches(0.3) if is_shared else margin
        down, high = (0.8, 5.9) if is_first else (1.8, 5.35)
        field = Emu(left).inches, down, Emu(margin + wide - left).inches, high
        add_pictures_to_slide(slide, shown, field, in_the_middle=is_first)
    if notes:
        slide.notes_slide.notes_text_frame.text = "\n".join(notes)


def _fill_body(frame: Any, blocks: list[Block], is_first: bool, room: float) -> None:
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Pt

    size = next((size for size in TEXT_SIZES if _height_of_text(blocks, size, room) <= ROOM_HIGH), TEXT_SIZES[-1])
    frame.word_wrap = True
    for n, block in enumerate(blocks):
        paragraph = frame.paragraphs[0] if n == 0 else frame.add_paragraph()
        if is_first:
            paragraph.alignment = PP_ALIGN.LEFT
        paragraph.level = min(block.level, 4) if block.kind == "item" else 0
        text = f"{block.number}. {block.text}" if block.number else block.text
        if block.kind != "item" or block.number:
            # The layout would put a dot in front of everything.
            _without_dot(paragraph)
        for piece in pieces_of(text) if block.kind != "code" else ():
            run = paragraph.add_run()
            run.text = piece.text
            run.font.size = Pt(size - 2 * paragraph.level)
            run.font.bold = piece.bold or block.kind == "heading" or None
            run.font.italic = piece.italic or block.kind == "quote" or None
            if piece.code:
                run.font.name = CODE_FONT
            if piece.address:
                run.hyperlink.address = piece.address
        if block.kind == "code":
            run = paragraph.add_run()
            run.text = block.text
            line = ROOM_HIGH / (block.text.count("\n") + 1)
            run.font.size, run.font.name = Pt(max(8, min(CODE_SIZE, int(line / INDIAN_LINE)))), CODE_FONT


def _without_dot(paragraph: Any) -> None:
    from pptx.oxml.xmlchemy import OxmlElement

    properties = paragraph._p.get_or_add_pPr()
    properties.set("marL", "0")
    properties.set("indent", "0")
    properties.append(OxmlElement("a:buNone"))


def _add_slide_table(slide: Any, rows: Rows, left: int, wide: int) -> None:
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt

    sizes, shares = _sizes_for(rows), _shares(rows)
    heights = {size: sum(_height_of_row(row, size, shares) for row in rows) for size in sizes}
    size = next((size for size in sizes if heights[size] <= ROOM_HIGH), sizes[-1])
    # PowerPoint makes a row higher when its text needs more than one line.
    low = Pt(size * LINE + 8)
    frame = slide.shapes.add_table(len(rows), len(rows[0]), left, Inches(1.8), wide, low * len(rows))
    for column, share in zip(frame.table.columns, shares, strict=True):
        column.width = int(wide * share)
    numbers = _number_columns(rows)
    for n, row in enumerate(rows):
        for column, text in enumerate(row):
            paragraph = frame.table.cell(n, column).text_frame.paragraphs[0]
            if column in numbers:
                paragraph.alignment = PP_ALIGN.RIGHT
            for piece in pieces_of(text):
                run = paragraph.add_run()
                run.text = piece.text
                run.font.size, run.font.bold = Pt(size), piece.bold or n == 0 or None


# PDF


def _as_html(block: Block) -> str:
    match block.kind:
        case "heading":
            return f"<h{block.level}>{_inline(block.text)}</h{block.level}>"
        case "item":
            return f"<li>{_inline(block.text)}</li>"
        case "quote":
            return f"<blockquote>{_inline(block.text)}</blockquote>"
        case "code":
            return f"<pre>{html.escape(block.text)}</pre>"
        case "line":
            return "<hr>"
        case "table":
            numbers = _number_columns(block.rows)
            look = [" class=number" if n in numbers else "" for n in range(len(block.rows[0]))]
            rows = [
                "".join(f"<{tag}{look[n]}>{_inline(cell)}</{tag}>" for n, cell in enumerate(row))
                for tag, row in zip(["th", *["td"] * (len(block.rows) - 1)], block.rows, strict=True)
            ]
            body = "".join(f"<tr>{row}</tr>" for row in rows[1:])
            return f"<table><thead><tr>{rows[0]}</tr></thead><tbody>{body}</tbody></table>"
        case "chart":
            return f"<figure>{as_drawing(chart_of(block))}</figure>"
        case _:
            return f"<p>{_inline(block.text)}</p>"


def _inline(text: str) -> str:
    parts = []
    for piece in pieces_of(text):
        part = html.escape(piece.text)
        for tag, is_wanted in (("code", piece.code), ("em", piece.italic), ("strong", piece.bold)):
            part = f"<{tag}>{part}</{tag}>" if is_wanted else part
        parts.append(f'<a href="{html.escape(piece.address)}">{part}</a>' if piece.address else part)
    return "".join(parts)
