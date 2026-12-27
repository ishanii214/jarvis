"""Charts in documents, out of a table and a line below it, such as "Chart: lines, Rain per month".

In Word, Excel and PowerPoint they are real charts, which can be changed there. For a PDF they are drawn here.
"""

from __future__ import annotations

import html
import math
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, cast

from jarvis.errors import ToolFailed
from jarvis.markdown import plain_text

if TYPE_CHECKING:
    from jarvis.markdown import Block

# The fonts of all documents, the second one for the letters of Hindi and the other Indian languages, which Calibri
# doesn't have
FONT, HINDI_FONT = "Calibri", "Nirmala UI"

Kind = Literal["column", "bar", "line", "pie"]
# A number, and how Office is to write it
Number = tuple[float, str]

ORDER = re.compile(r"chart: *(column|bar|line|pie)s?(?: chart)? *(?:[,;:.\u2013\u2014-] *(.*))?$", re.IGNORECASE)
NUMBER = re.compile(r"[-+]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?")
MONEY = re.compile(r"([-+]?)((?:\u20b9|\$|\u20ac|\u00a3|Rs\.?)\s?)(\d.*)")
# A number with zeros in front, or a very long one, is a phone number or an account and not something to add up.
IS_A_NAME = re.compile(r"[-+]?0\d|\+|\d{16}")
PERCENT = re.compile(r"([-+]?\d+(?:\.\d+)?)\s?%")
# 1,20,000 instead of 120,000
IN_LAKHS = re.compile(r"\d,\d\d,\d{3}")
NOTHING = {"", "-", "\u2013", "\u2014", "n/a"}
# The last row of a table is often the sum of the others, and would dwarf them.
SUMS = {"total", "totals", "grand total", "sum", "all", "overall", "kul", "yog", "कुल", "योग"}

# In this order, neighbours can be told apart by people who don't see all colours. There is no ninth one: it would look
# like one of these.
COLOURS = ("257DE0", "F47230", "00B894", "F2A600", "EE7FAC", "008A17", "6A4CE2", "EC4647")
INK, PALE_INK, GROUND, GRID = "191919", "666666", "C2C2C2", "E7E7E7"
# With more points than that, the dots on a line would touch.
MOST_DOTS = 24
# How thick a column is at most, measured by the size of the letters, and the air between two, measured by the column
THICKEST, AIR = 1.9, 0.08

NO_NUMBERS = (
    "A chart needs a table right above it: the first column names the points, and at least one other column holds "
    "nothing but numbers. A unit such as kg belongs into the head of the column. Nothing was made."
)
TOO_MANY = (
    f"A chart shows at most {len(COLOURS)} columns of numbers, and a pie at most {len(COLOURS)} parts: nobody can tell "
    "more colours apart. Put the small ones together as Other, use bars, or make several tables with a chart each. "
    "Nothing was made."
)
BELOW_ZERO = "A pie can't show numbers below zero, or nothing but zeros. Use columns instead. Nothing was made."


@dataclass(frozen=True)
class Series:
    """column: its place in the table, from 0."""

    name: str
    column: int
    values: tuple[float | None, ...]


@dataclass(frozen=True)
class Chart:
    """names: the column of the table with the labels, from 0. shown_as: how Office writes the numbers."""

    kind: Kind
    title: str
    names: int
    labels: tuple[str, ...]
    series: tuple[Series, ...]
    shown_as: str
    in_lakhs: bool = False

    @property
    def values(self) -> list[float]:
        return [value for series in self.series for value in series.values if value is not None]

    @property
    def are_shares(self) -> bool:
        return self.shown_as.endswith("%")

    @property
    def stretch(self) -> float:
        """How much higher than usual it has to be, so that every lying bar has its place."""
        return min(2.6, max(1.0, len(self.labels) * len(self.series) ** 0.6 / 14)) if self.kind == "bar" else 1.0


def number_in(text: str) -> Number | None:
    """What a cell holds. None: it isn't a number."""
    text = text.replace("\u2212", "-")  # the real minus sign
    if percent := PERCENT.fullmatch(text):
        return float(percent[1]) / 100, "0.##%" if "." in percent[1] else "0%"
    if money := MONEY.fullmatch(text):
        amount = number_in(f"{money[1]}{money[3]}")
        if not amount or amount[1].endswith("%"):
            return None
        return amount[0], f'"{money[2]}"#,##0{".00" if "." in money[3] else ""}'
    if not NUMBER.fullmatch(text) or IS_A_NAME.match(text):
        return None
    bare = text.replace(",", "")
    number = float(bare) if "." in bare else int(bare)
    if "," not in text:
        return number, "General"
    return number, "#,##0.00" if "." in text else "#,##0"


def chart_of(block: Block, with_formulas: bool = False) -> Chart:
    """block: the text is the line with the order, and the rows are those of the table above it. with_formulas: a cell
    that calculates counts as a number, because the chart looks it up by itself."""
    order = ORDER.match(block.text)
    assert order
    kind = cast(Kind, order[1].lower())
    head, *rows = block.rows
    while len(rows) > 1 and plain_text(rows[-1][0]).strip(" :").casefold() in SUMS:
        rows.pop()
    columns = [_numbers([row[n] for row in rows], with_formulas) for n in range(len(head))]
    names = _names(columns, len(rows))
    found = [(n, numbers) for n, numbers in enumerate(columns) if n > names and numbers]
    # Shares and amounts don't go together in one picture. The first column of numbers decides.
    found = [(n, numbers) for n, numbers in found if _has_shares(numbers) == _has_shares(found[0][1])]
    if not found:
        raise ToolFailed(NO_NUMBERS)
    if kind == "pie":
        del found[1:]
    if (len(rows) if kind == "pie" else len(found)) > len(COLOURS):
        raise ToolFailed(TOO_MANY)
    series = tuple(
        Series(plain_text(head[n]), n, tuple(number[0] if number else None for number in numbers))
        for n, numbers in found
    )
    formats = sorted({number[1] for _, numbers in found for number in numbers if number} - {"General"})
    chart = Chart(
        kind=kind,
        title=plain_text(order[2] or "").strip() or (series[0].name if len(series) == 1 else ""),
        names=names,
        labels=tuple(plain_text(row[names]) for row in rows),
        series=series,
        shown_as=max(formats, key=len, default="General").replace("0.##%", "0.0%"),
        in_lakhs=any(IN_LAKHS.search(cell) for row in rows for cell in row[1:]),
    )
    if kind == "pie" and chart.values and (min(chart.values) < 0 or not any(chart.values)):
        raise ToolFailed(BELOW_ZERO)
    return chart


def _numbers(cells: Sequence[str], with_formulas: bool) -> list[Number | None] | None:
    """What a column holds. None: something else than numbers. An empty list: nothing at all."""
    numbers: list[Number | None] = []
    calculates = False
    for cell in cells:
        text = plain_text(cell).strip()
        number = number_in(text)
        if with_formulas and cell.startswith("="):
            calculates = True
        elif not number and text.casefold() not in NOTHING:
            return None
        numbers.append(number)
    return numbers if calculates or any(numbers) else []


def _names(columns: list[list[Number | None] | None], rows: int) -> int:
    """The first column names the points, unless it does nothing but count the rows."""
    counted = [number[0] if number else None for number in columns[0] or ()]
    if rows > 1 and counted == list(range(1, rows + 1)):
        return next((n for n, numbers in enumerate(columns) if numbers is None), 0)
    return 0


def _has_shares(numbers: list[Number | None]) -> bool:
    return any(number is not None and number[1].endswith("%") for number in numbers)


# PowerPoint, and Word and Excel through it, so that a chart looks the same everywhere


def add_to_slide(slide: Any, chart: Chart, left: int, top: int, width: int, height: int, size: float) -> Any:
    """size: of the letters, in points."""
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls, qn
    from pptx.util import Pt

    paint = RGBColor.from_string
    white, colours = paint("FFFFFF"), [paint(colour) for colour in COLOURS]
    is_pie, has_dots = chart.kind == "pie", len(chart.labels) <= MOST_DOTS
    kinds = {
        "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
        "bar": XL_CHART_TYPE.BAR_CLUSTERED,
        "line": XL_CHART_TYPE.LINE_MARKERS if has_dots else XL_CHART_TYPE.LINE,
        "pie": XL_CHART_TYPE.PIE,
    }
    room = (height if chart.kind == "bar" else width) / Pt(1) * 0.85
    if chart.kind == "bar":
        size = max(7.0, min(size, room / len(chart.labels) / 1.3))
    has_numbers = _shows_numbers(chart, room, size)
    data = CategoryChartData(number_format=chart.shown_as)
    data.categories = chart.labels
    for series in chart.series:
        data.add_series(series.name, series.values)
    drawn = slide.shapes.add_chart(kinds[chart.kind], left, top, width, height, data).chart
    _set_font(drawn.font, size, PALE_INK)
    drawn.has_title = bool(chart.title)
    if chart.title:
        drawn.chart_title.include_in_layout = False
        drawn.chart_title.text_frame.text = chart.title
        letters = drawn.chart_title.text_frame.paragraphs[0].runs[0].font
        _set_font(letters, size + 2, INK)
        letters.bold = True
    drawn.has_legend = is_pie or len(chart.series) > 1
    if drawn.has_legend:
        drawn.legend.position = XL_LEGEND_POSITION.RIGHT if is_pie else XL_LEGEND_POSITION.BOTTOM
        drawn.legend.include_in_layout = False
    plot = drawn.plots[0]
    if is_pie:
        for n in range(len(chart.labels)):
            part = plot.series[0].points[n].format
            _fill(part.fill, colours[n])
            part.line.color.rgb, part.line.width = white, Pt(1.5)
    for n, series in enumerate(() if is_pie else plot.series):
        if chart.kind == "line":
            series.format.line.color.rgb, series.format.line.width, series.smooth = colours[n], Pt(size * 0.16), False
            if has_dots:
                dot, shapes = series.marker, ("CIRCLE", "SQUARE", "DIAMOND", "TRIANGLE")
                dot.style, dot.size = XL_MARKER_STYLE[shapes[n % len(shapes)]], round(size * 0.75)
                _fill(dot.format.fill, colours[n])
                dot.format.line.color.rgb, dot.format.line.width = white, Pt(1)
        else:
            series.invert_if_negative = False
            _fill(series.format.fill, colours[n])
    if is_pie or has_numbers:
        labels = plot.series[0].data_labels
        # Of amounts, the parts of a pie say how much of the whole they are.
        labels.show_percentage = is_pie and not chart.are_shares
        labels.show_value = not labels.show_percentage
        labels.number_format = "0%" if labels.show_percentage else chart.shown_as
        labels.number_format_is_linked = False
        labels.position = XL_LABEL_POSITION.OUTSIDE_END
        _set_font(labels.font, size, INK)
        for n in reversed(_without_room(chart) if is_pie else ()):
            none = f'<c:dLbl {nsdecls("c")}><c:idx val="{n}"/><c:delete val="1"/></c:dLbl>'
            labels._element.insert(0, parse_xml(none))
    if chart.kind in ("column", "bar"):
        plot.gap_width, plot.overlap = _gap(chart, room, size), round(-100 * AIR)
    if not is_pie:
        _set_axes(drawn, chart, has_numbers)
    # Where a value is the usual one, python-pptx leaves it out, and Office 2007 doesn't know which one that is.
    for name, usual in (("c:delete", "1"), ("c:legendPos", "r")):
        for bare in drawn._chartSpace.iter(qn(name)):
            bare.set("val", bare.get("val", usual))
    return drawn


def _set_font(font: Any, size: float, colour: str) -> None:
    from pptx.dml.color import RGBColor
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.util import Pt

    font.name, font.size, font.color.rgb = FONT, Pt(size), RGBColor.from_string(colour)
    indian = OxmlElement("a:cs")
    indian.set("typeface", HINDI_FONT)
    font._element.latin.addnext(indian)


def _without_room(chart: Chart) -> list[int]:
    """The small parts of a pie whose number would lie on that of a neighbour. The biggest parts are asked first."""
    values = [value or 0.0 for value in chart.series[0].values]
    if not (whole := sum(values)):
        return []
    shares = [value / whole for value in values]
    turns = [math.tau * (sum(shares[:n]) + share / 2) for n, share in enumerate(shares)]
    # Where the numbers stand, and how much place one takes, measured by the size of the letters. A pie is about 18 of
    # them wide.
    places = [(9 * math.sin(turn), 9 * math.cos(turn)) for turn in turns]
    wide, high = 0.55 * len("10.0%" if chart.shown_as == "0.0%" else "10%") + 1, 1.3
    shown: list[int] = []
    for n in sorted(range(len(shares)), key=lambda n: -shares[n]):
        x, y = places[n]
        if shares[n] and not any(abs(x - places[m][0]) < wide and abs(y - places[m][1]) < high for m in shown):
            shown.append(n)
    return [n for n in range(len(shares)) if n not in shown]


def _set_axes(drawn: Any, chart: Chart, has_numbers: bool) -> None:
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_AXIS_CROSSES, XL_TICK_LABEL_POSITION, XL_TICK_MARK

    names, values = drawn.category_axis, drawn.value_axis
    names.format.line.color.rgb, names.major_tick_mark = RGBColor.from_string(GROUND), XL_TICK_MARK.NONE
    # Below everything, and not in the middle of the columns for numbers below zero
    names.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    values.format.line.fill.background()
    values.major_tick_mark = XL_TICK_MARK.NONE
    values.has_major_gridlines = values.visible = not has_numbers
    if not has_numbers:
        values.major_gridlines.format.line.color.rgb = RGBColor.from_string(GRID)
    if chart.kind == "bar":
        # Otherwise the first one would be at the bottom, and with it turned around, the scale would be at the top.
        names.reverse_order = True
        values._element.crosses.val = XL_AXIS_CROSSES.MAXIMUM


def _fill(fill: Any, colour: Any) -> None:
    fill.solid()
    fill.fore_color.rgb = colour


def _gap(chart: Chart, room: float, size: float) -> int:
    """The free place between two groups of columns, in hundredths of the thickness of one. room: for all of them
    together, in the unit of size."""
    each = room / len(chart.labels)
    return min(500, max(50, round(100 * (each / (size * THICKEST) - len(chart.series)))))


def _shows_numbers(chart: Chart, room: float, size: float) -> bool:
    """Whether every column says its number. Then it needs no scale beside it."""
    if chart.kind not in ("column", "bar") or len(chart.series) > 1:
        return False
    each = room / len(chart.labels)
    if chart.kind == "bar":
        return each >= size * 1.2
    return each > max((len(_shown(value, chart)) for value in chart.values), default=8) * size * 0.6


def _by_itself(chart: Chart, width: int, height: int, frame: str = "") -> Any:
    """What a slide keeps of it: the drawing, and its numbers as a small workbook. frame: its colour. Office would
    choose a dark one."""
    from pptx import Presentation
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import nsdecls

    show = Presentation()
    drawn = add_to_slide(show.slides.add_slide(show.slide_layouts[6]), chart, 0, 0, width, height, 10)
    line = f'<a:solidFill><a:srgbClr val="{frame}"/></a:solidFill>' if frame else "<a:noFill/>"
    ground = f'<a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:ln>{line}</a:ln>'
    drawn._chartSpace.chart.addnext(parse_xml(f'<c:spPr {nsdecls("c", "a")}>{ground}</c:spPr>'))
    return drawn.part


def add_to_word(document: Any, chart: Chart, width: int, height: int) -> None:
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import parse_xml

    made = _by_itself(chart, width, height)
    package = document.part.package
    number = 1 + sum(str(other.partname).startswith("/word/charts/") for other in package.iter_parts())
    numbers = Part(PackURI(f"/word/embeddings/chart{number}.xlsx"), SHEET, made.chart_workbook.xlsx_part.blob, package)
    drawing = Part(PackURI(f"/word/charts/chart{number}.xml"), DRAWING, b"", package)
    link = drawing.relate_to(numbers, f"{RELATIONS}/package")
    drawing._blob = re.sub(rb'(<c:externalData[^>]* r:id=)"\w+"', rb'\1"' + link.encode() + b'"', made.blob)
    place = IN_WORD.format(
        relations=RELATIONS,
        width=width,
        height=height,
        # Far from the numbers that python-docx gives to pictures.
        id=1000 + number,
        name=html.escape(chart.title or f"Chart {number}"),
        link=document.part.relate_to(drawing, f"{RELATIONS}/chart"),
    )
    document.add_paragraph().add_run()._r.append(parse_xml(place))


RELATIONS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
SHEET = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DRAWING = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
IN_WORD = """<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
 xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
 xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
 xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:r="{relations}">
<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{width}" cy="{height}"/>
<wp:docPr id="{id}" name="{name}"/><wp:cNvGraphicFramePr/>
<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:chart r:id="{link}"/>
</a:graphicData></a:graphic></wp:inline></w:drawing>"""


def add_to_sheet(sheet: Any, chart: Chart, place: str) -> None:
    """The table begins in the first cell. The chart looks its numbers up there, so it follows when they are changed."""
    from openpyxl.chart import BarChart
    from openpyxl.utils import get_column_letter, quote_sheetname
    from openpyxl.xml.functions import fromstring
    from pptx.util import Cm

    # The workbook of a slide has the names in A and the numbers from B on.
    columns = {"A": chart.names, **{get_column_letter(n + 2): series.column for n, series in enumerate(chart.series)}}
    name = html.escape(quote_sheetname(sheet.title), quote=False)

    def here(found: re.Match[str]) -> str:
        cells = re.sub(r"[A-Z]+", lambda letter: get_column_letter(columns[letter[0]] + 1), found[1])
        return f"<c:f>{name}!{cells}</c:f>"

    drawn = BarChart()
    drawn.width, drawn.height = 17, 8.5 * chart.stretch
    text = _by_itself(chart, Cm(drawn.width), Cm(drawn.height), frame=GROUND).blob.decode()
    text = re.sub(r"<c:f>Sheet1!(.*?)</c:f>", here, text)
    text = re.sub(r"<c:externalData.*?</c:externalData>", "", text)
    # Left out, Excel would make the corners round, and openpyxl couldn't read the file any more.
    text = text.replace("<c:chart>", '<c:roundedCorners val="0"/><c:chart>', 1)
    drawn._write = lambda: fromstring(text.encode())
    sheet.add_chart(drawn, place)


# PDF: a drawing that is WIDE units wide. A letter of the usual size is about LETTER units wide.

WIDE, HIGH, SIZE, LETTER = 700.0, 350.0, 13.0, 6.8
STEPS = 5
LONGEST_LABEL = 24
# Beside a lying bar there is room for more.
LONGEST_BESIDE = 36
STRONG = f'fill="#{INK}"'
# Which corners of a column are round, from the upper left one on clockwise: those where its number is
ROUND = {"up": (1, 1, 0, 0), "right": (0, 1, 1, 0), "down": (0, 0, 1, 1), "left": (1, 0, 0, 1)}


def as_drawing(chart: Chart) -> str:
    parts, top, high = [], 8.0, HIGH * chart.stretch
    if chart.title:
        size = min(15.0, 1.75 * WIDE / len(chart.title))
        parts.append(_words(WIDE / 2, 18, chart.title, "middle", f'font-size="{size:.1f}" font-weight="600" {STRONG}'))
        top = 36.0
    if chart.kind == "pie":
        parts += _pie(chart, top, high)
    else:
        legend, below = _legend(chart, high)
        draw = _bars if chart.kind == "bar" else _upright
        parts += [*legend, *draw(chart, top, high - below)]
    look = f'viewBox="0 0 {WIDE:g} {high:g}" font-size="{SIZE:g}" fill="#{PALE_INK}"'
    return f'<svg xmlns="http://www.w3.org/2000/svg" {look}>{"".join(parts)}</svg>'


def _upright(chart: Chart, top: float, bottom: float) -> Iterator[str]:
    """Columns or lines, with the names of the points below."""
    has_numbers = _shows_numbers(chart, WIDE - 24, SIZE)
    steps = _steps(chart, is_seen=not has_numbers)
    marks = [] if has_numbers else [_shown(step, chart) for step in steps]
    left, right = 12 + LETTER * max(map(len, marks), default=0), WIDE - 12
    slot = (right - left) / len(chart.labels)
    labels = [_short(label) for label in chart.labels]
    longest = LETTER * max(map(len, labels))
    is_steep = longest > slot - 6
    bottom -= 24 + (longest * 0.6 if is_steep else 0)
    # Room for the numbers above the columns, and below those that go down
    floor = bottom - (18 if has_numbers and steps[0] < 0 else 0)
    top += 18 if has_numbers else 6

    def high(value: float) -> float:
        return floor - (value - steps[0]) / (steps[-1] - steps[0]) * (floor - top)

    for step, mark in zip(steps, marks, strict=False):
        yield _line(left, high(step), right, high(step), GRID)
        yield _words(left - 6, high(step) + 4, mark, "end")
    ground = high(max(steps[0], 0))
    yield _line(left, ground, right, ground, GROUND)
    # Where there are too many names, only every second or third is written.
    for n in range(0, len(labels), math.ceil(18 / slot)):
        x, y = left + slot * (n + 0.5), bottom + (14 if is_steep else 18)
        turn = f'transform="rotate(-37 {x:.1f} {y:.1f})"' if is_steep else ""
        yield _words(x, y, labels[n], "end" if is_steep else "middle", turn)
    if chart.kind == "line":
        yield from _lines(chart, lambda n: left + slot * (n + 0.5), high)
        return
    thick = min(SIZE * THICKEST, slot * 0.7 / len(chart.series))
    for s, series in enumerate(chart.series):
        for n, value in enumerate(series.values):
            if value is None:
                continue
            x, y = left + slot * (n + 0.5) + thick * (s - len(chart.series) / 2), high(value)
            yield _column(x, min(y, ground), thick * (1 - AIR), abs(y - ground), s, "up" if value >= 0 else "down")
            if has_numbers:
                yield _words(x + thick / 2, y - 6 if value >= 0 else y + 15, _shown(value, chart), "middle", STRONG)


def _lines(chart: Chart, across: Any, high: Any) -> Iterator[str]:
    for s, series in enumerate(chart.series):
        points = [None if value is None else (across(n), high(value)) for n, value in enumerate(series.values)]
        # Where a number is missing, the line has a gap.
        path = " ".join(
            f"{'L' if n and points[n - 1] else 'M'}{at[0]:.1f} {at[1]:.1f}" for n, at in enumerate(points) if at
        )
        yield f'<path d="{path}" fill="none" stroke="#{COLOURS[s]}" stroke-width="2" stroke-linejoin="round"/>'
        if len(points) <= MOST_DOTS:
            yield from (_dot(*point, s) for point in points if point)


def _bars(chart: Chart, top: float, bottom: float) -> Iterator[str]:
    """Lying ones, with the names on the left."""
    has_numbers = _shows_numbers(chart, bottom - top, SIZE)
    bottom -= 0 if has_numbers else 22
    steps = _steps(chart, is_seen=not has_numbers)
    labels = [_short(label, LONGEST_BESIDE) for label in chart.labels]
    beside = LETTER * max(len(_shown(value, chart)) for value in chart.values) + 8 if has_numbers else 0
    left = 16 + LETTER * max(map(len, labels))
    begin, end = left + (beside if steps[0] < 0 else 0), WIDE - 24 - beside
    slot = (bottom - top) / len(labels)

    def across(value: float) -> float:
        return begin + (value - steps[0]) / (steps[-1] - steps[0]) * (end - begin)

    for step in () if has_numbers else steps:
        yield _line(across(step), top, across(step), bottom, GRID)
        yield _words(across(step), bottom + 17, _shown(step, chart), "middle")
    ground = across(max(steps[0], 0))
    yield _line(ground, top, ground, bottom, GROUND)
    for n in range(0, len(labels), math.ceil(14 / slot)):
        yield _words(left - 8, top + slot * (n + 0.5) + 4, labels[n], "end")
    thick = min(SIZE * THICKEST, slot * 0.7 / len(chart.series))
    for s, series in enumerate(chart.series):
        for n, value in enumerate(series.values):
            if value is None:
                continue
            x, y = across(value), top + slot * (n + 0.5) + thick * (s - len(chart.series) / 2)
            yield _column(min(x, ground), y, abs(x - ground), thick * (1 - AIR), s, "right" if value >= 0 else "left")
            if has_numbers:
                at, anchor = (x + 6, "start") if value >= 0 else (x - 6, "end")
                yield _words(at, y + thick / 2 + 4, _shown(value, chart), anchor, STRONG)


def _pie(chart: Chart, top: float, bottom: float) -> Iterator[str]:
    """On the left the pie, and on the right what its parts are."""
    values = [value or 0.0 for value in chart.series[0].values]
    whole = sum(values)
    radius = (bottom - top - 12) / 2
    x, y, turned = WIDE * 0.29, top + radius, 0.0
    room = min(28.0, (bottom - top - 12) / len(values))
    for n, value in enumerate(values):
        share = value / whole
        if share > 0.9999:
            yield f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" fill="#{COLOURS[n]}"/>'
        elif share:
            ends = [math.tau * part - math.pi / 2 for part in (turned, turned + share)]
            begin, end = [(x + radius * math.cos(angle), y + radius * math.sin(angle)) for angle in ends]
            round_it = f"A{radius:.1f} {radius:.1f} 0 {int(share > 0.5)} 1 {end[0]:.1f} {end[1]:.1f}Z"
            path = f"M{x:.1f} {y:.1f}L{begin[0]:.1f} {begin[1]:.1f}{round_it}"
            yield f'<path d="{path}" fill="#{COLOURS[n]}" stroke="#fff" stroke-width="2"/>'
        turned += share
        line = y + room * (n - (len(values) - 1) / 2)
        yield _box(WIDE * 0.57, line, n)
        written = f"{_short(chart.labels[n])}: {_shown(value, chart)}"
        if not chart.are_shares:
            written += f" ({round(share * 100, 1):g}%)"
        yield _words(WIDE * 0.57 + 14, line + 5, written, "start", STRONG)


def _legend(chart: Chart, bottom: float) -> tuple[list[str], float]:
    """In as many rows as it takes, and how high it is. A single name needs none."""
    if len(chart.series) < 2:
        return [], 0.0
    rows: list[list[tuple[int, str, float]]] = [[]]
    for n, series in enumerate(chart.series):
        name = _short(series.name)
        wide = 32 + LETTER * len(name)
        if rows[-1] and sum(one[2] for one in rows[-1]) + wide > WIDE - 20:
            rows.append([])
        rows[-1].append((n, name, wide))
    parts, high = [], 22.0 * len(rows)
    has_dots = chart.kind == "line" and len(chart.labels) <= MOST_DOTS
    for place, row in enumerate(rows):
        x, y = (WIDE - sum(one[2] for one in row)) / 2 + 6, bottom - high + 22 * place + 12
        for n, name, wide in row:
            parts += [_dot(x, y, n) if has_dots else _box(x, y, n), _words(x + 12, y + 4.5, name, "start")]
            x += wide
    return parts, high


def _steps(chart: Chart, is_seen: bool) -> list[float]:
    """The round numbers from one end of the picture to the other. It begins at zero, except for a line that is far away
    from it. is_seen: otherwise nobody needs round ones."""
    low, high = min(chart.values), max(chart.values)
    if chart.kind != "line" or low == high or low < (high - low) * 2:
        low, high = min(low, 0.0), max(high, 0.0)
    if not is_seen and high > low:
        return [low, high]
    rough = (high - low or abs(high) or 1.0) / STEPS
    power = 10.0 ** math.floor(math.log10(rough))
    step = next(part * power for part in (1, 2, 2.5, 5, 10) if part * power >= rough * 0.999)
    first, last = math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9)
    return [round(n * step, 10) for n in range(first, max(last, first + 1) + 1)]


def _shown(value: float, chart: Chart) -> str:
    sign = "-" if value < 0 else ""
    if chart.are_shares:
        return f"{sign}{round(abs(value) * 100, 1):g}%"
    whole, _, rest = f"{abs(value):.2f}".partition(".")
    if chart.in_lakhs and len(whole) > 3:
        whole = f"{re.sub(r'(?<=\d)(?=(?:\d\d)+$)', ',', whole[:-3])},{whole[-3:]}"
    elif chart.shown_as != "General" or len(whole) > 4:
        whole = f"{int(whole):,}"
    money, rest = re.match('"(.+)"', chart.shown_as), rest.rstrip("0")
    return f"{sign}{money[1] if money else ''}{whole}{f'.{rest}' if rest else ''}"


def _short(label: str, longest: int = LONGEST_LABEL) -> str:
    return label if len(label) <= longest else f"{label[: longest - 1].rstrip()}\u2026"


def _words(x: float, y: float, words: str, anchor: str, more: str = "") -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" {more}>{html.escape(words)}</text>'


def _line(x: float, y: float, to_x: float, to_y: float, colour: str) -> str:
    return f'<line x1="{x:.1f}" y1="{y:.1f}" x2="{to_x:.1f}" y2="{to_y:.1f}" stroke="#{colour}"/>'


def _column(x: float, y: float, wide: float, high: float, n: int, end: str) -> str:
    size = min(4.0, wide / 2, high) if end in ("up", "down") else min(4.0, wide, high / 2)
    a, b, c, d = (size * is_round for is_round in ROUND[end])
    sides = (
        f"M{x + a:.1f} {y:.1f}H{x + wide - b:.1f}a{b:.1f} {b:.1f} 0 0 1 {b:.1f} {b:.1f}",
        f"V{y + high - c:.1f}a{c:.1f} {c:.1f} 0 0 1 {-c:.1f} {c:.1f}",
        f"H{x + d:.1f}a{d:.1f} {d:.1f} 0 0 1 {-d:.1f} {-d:.1f}",
        f"V{y + a:.1f}a{a:.1f} {a:.1f} 0 0 1 {a:.1f} {-a:.1f}Z",
    )
    return f'<path d="{"".join(sides)}" fill="#{COLOURS[n]}"/>'


def _box(x: float, y: float, n: int) -> str:
    return f'<rect x="{x - 5.5:.1f}" y="{y - 5.5:.1f}" width="11" height="11" rx="2" fill="#{COLOURS[n]}"/>'


def _dot(x: float, y: float, n: int) -> str:
    """Every line has a shape of its own, for whoever can't tell the colours apart or prints without them."""
    look = f'fill="#{COLOURS[n]}" stroke="#fff" stroke-width="1.5"'
    match n % 4:
        case 0:
            return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" {look}/>'
        case 1:
            return f'<rect x="{x - 4.6:.1f}" y="{y - 4.6:.1f}" width="9.2" height="9.2" {look}/>'
        case 2:
            return f'<path d="M{x:.1f} {y - 6.4:.1f}l6.4 6.4l-6.4 6.4l-6.4 -6.4Z" {look}/>'
        case _:
            return f'<path d="M{x:.1f} {y - 6:.1f}l6 10.4h-12Z" {look}/>'
