"""Charts in the documents that Jarvis makes. Everything is read back from the finished file."""
from __future__ import annotations

import re
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest

from bench import Bench, real_bench
from jarvis import charts, office
from jarvis.charts import Chart, as_drawing, chart_of, number_in
from jarvis.errors import ToolFailed
from jarvis.markdown import Block

SALES = """# Shop

## Sales & more

| Month | Online | In the shop |
|---|---|---|
| January | 1,20,000 | 95,000 |
| February | 1,35,500 | |
| मार्च | 1,10,000 | 1,02,000 |
| **Total** | 3,65,500 | 1,97,000 |

Chart: columns, Sales per month
"""
CHART = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


@pytest.fixture
def real(tmp_path: Path) -> Bench:
    return real_bench(tmp_path)


def drawn(order: str, *rows: str, with_formulas: bool = False) -> Chart:
    return chart_of(Block("chart", order, rows=tuple(tuple(row.split("|")) for row in rows)), with_formulas)


def seen(chart: Chart) -> list[str]:
    """The words of the drawing for a PDF, from the first to the last."""
    return ["".join(text.itertext()) for text in ElementTree.fromstring(as_drawing(chart)).iter("{http://www.w3.org/2000/svg}text")]


@pytest.mark.parametrize(("text", "number"), [
    ("12", (12, "General")), ("-3.5", (-3.5, "General")), ("\u22125", (-5, "General")), ("\u2212\u20b98,000", (-8000, '"\u20b9"#,##0')), ("1,20,000", (120000, "#,##0")), ("1,200.50", (1200.5, "#,##0.00")),
    ("12%", (0.12, "0%")), ("2.5 %", (0.025, "0.##%")), ("₹1,20,000", (120000, '"₹"#,##0')), ("-₹8,000", (-8000, '"₹"#,##0')),
    ("Rs. 45.50", (45.5, '"Rs. "#,##0.00')), ("$5", (5, '"$"#,##0')), ("€ 1,000", (1000, '"€ "#,##0')),
    ("", None), ("0987", None), ("+91 98", None), ("₹0987", None), ("₹", None), ("$12%", None), ("5 kg", None), ("1e5", None), ("12.", None),
    ("1234567890123456", None), ("2026-12-27", None)])
def test_what_is_a_number(text: str, number: tuple[float, str] | None) -> None:
    assert number_in(text) == pytest.approx(number) if number is None else number_in(text) == (pytest.approx(number[0]), number[1])


@pytest.mark.parametrize(("line", "kind", "title"), [
    ("Chart: columns", "column", "Rain"), ("chart: Bar chart - Rain in Pune", "bar", "Rain in Pune"), ("**Chart:** lines, *My* rain", "line", "My rain"),
    ("Chart: pie: Who drinks", "pie", "Who drinks"), ("Chart: line – बारिश", "line", "बारिश")])
def test_the_line_below_a_table(line: str, kind: str, title: str) -> None:
    found = [chart_of(block) for block in office._blocks(f"| Month | Rain |\n|---|---|\n| May | 3 |\n\n{line}\n") if block.kind == "chart"]
    assert [(chart.kind, chart.title) for chart in found] == [(kind, title)]


@pytest.mark.parametrize("line", ["Chart: line 5 shows more rain", "Chart of the week: pie", "The chart: columns", "- Chart: pie", "Chart: scatter"])
def test_other_lines(line: str) -> None:
    assert "chart" not in [block.kind for block in office._blocks(f"| Month | Rain |\n|---|---|\n| May | 3 |\n\n{line}\n")]


def test_what_goes_into_it() -> None:
    chart = drawn("Chart: columns", "Month|Online|Note|In the shop|Growth", "Jan|1,20,000|good|95,000|4%", "Feb|1,35,500||–|-2%", "Total:|2,55,500||95,000|")
    assert chart.labels == ("Jan", "Feb"), "the sum would dwarf the others"
    assert [(series.name, series.column, series.values) for series in chart.series] == [("Online", 1, (120000, 135500)), ("In the shop", 3, (95000, None))], \
        "words and shares have no place beside amounts"
    assert (chart.title, chart.shown_as, chart.in_lakhs) == ("", "#,##0", True)

    shares = drawn("Chart: bars", "What|Share", "Rent|35%", "Food|27.5%")
    assert (shares.title, shares.shown_as, shares.series[0].values) == ("Share", "0.0%", (0.35, 0.275))
    counted = drawn("Chart: pie", "No.|Item|Price|Pieces", "1|Tea|₹20|4", "2|Rice|₹80|1")
    assert (counted.labels, [series.name for series in counted.series], counted.shown_as) == (("Tea", "Rice"), ["Price"], '"₹"#,##0'), "the first column only counts the rows"
    years = drawn("Chart: line", "Year|Income|Costs", "2025|12.5|9", "2026|14|11.25")
    assert (years.labels, [series.name for series in years.series], years.shown_as) == (("2025", "2026"), ["Income", "Costs"], "General")
    one = drawn("Chart: columns", "What|Sum", "Total|5")
    assert one.labels == ("Total",), "a table with nothing else"


@pytest.mark.parametrize(("order", "rows", "text"), [
    ("Chart: columns", ("Month|Rain", "May|3 mm"), charts.NO_NUMBERS), ("Chart: columns", ("Month|Rain", "May|", "June|"), charts.NO_NUMBERS),
    ("Chart: columns", ("Month|Rain",), charts.NO_NUMBERS), ("Chart: columns", ("Rain", "3"), charts.NO_NUMBERS), ("Chart: columns", ("a|b", "x|=B9*2"), charts.NO_NUMBERS),
    ("Chart: pie", ("a|b", "x|5", "y|-1"), charts.BELOW_ZERO), ("Chart: pie", ("a|b", "x|0", "y|0"), charts.BELOW_ZERO),
    ("Chart: pie", ("a|b", *(f"{n}x|1" for n in range(9))), charts.TOO_MANY), ("Chart: lines", ("|".join("abcdefghij"), "|".join("x123456789")), charts.TOO_MANY)])
def test_what_cant_be_drawn(order: str, rows: tuple[str, ...], text: str) -> None:
    with pytest.raises(ToolFailed) as failed:
        drawn(order, *rows)
    assert str(failed.value) == text


def test_without_a_table() -> None:
    for text in ("Chart: columns", "| a | b |\n|---|---|\n| x | 1 |\n\nIn between\n\nChart: columns"):
        with pytest.raises(ToolFailed, match="needs a table right above it"):
            office.make_word(text, "x")


def test_the_colours() -> None:
    """Checked for people who don't see all of them: in this order, neighbours are different enough. So nobody may change one without checking all again."""
    assert charts.COLOURS == ("257DE0", "F47230", "00B894", "F2A600", "EE7FAC", "008A17", "6A4CE2", "EC4647")


PARTS = "| What | Rupees |\n|---|---|\n| Rent | 18,000 |\n| Food | 9,500 |\n| Petrol | 3,200 |\n| School | 7,000 |\n| Phone | 600 |\n| Clothes | 1,500 |\n| Medicine | 800 |\n| Other | 400 |\n"
TWO = "| Town | 2025 | 2026 |\n|---|---|---|\n| Pune | 12 | 14 |\n| दिल्ली | 9 | 11 |\n"


def drawings(data: bytes) -> list[ElementTree.Element]:
    """The charts in a file for Word, Excel or PowerPoint, in their order."""
    file = ZipFile(BytesIO(data))
    return [ElementTree.fromstring(file.read(name)) for name in sorted(file.namelist()) if re.search(r"/charts/chart\d+\.xml$", name)]


@pytest.mark.parametrize("make", [office.make_word, office.make_excel, office.make_slides])
def test_nothing_is_taken_for_granted(make: Callable[[str, str], bytes]) -> None:
    """Office 2007 doesn't know what holds where a value was left out: the scale stayed, although every bar said its number."""
    one, two, pie = drawings(make(f"## One\n\n{PARTS}\nChart: bars\n\n## Two\n\n{TWO}\nChart: bars\n\n## Three\n\n{PARTS}\nChart: pie\n", "x"))
    for tree in (one, two, pie):
        bare = [element.tag for name in ("delete", "legendPos", "crosses", "smooth", "autoTitleDeleted") for element in tree.iter(f"{CHART}{name}") if not element.get("val")]
        assert bare == []

    def scale(tree: ElementTree.Element, name: str) -> str:
        return tree.find(f".//{CHART}valAx/{CHART}{name}").get("val")

    assert (scale(one, "delete"), scale(two, "delete")) == ("1", "0"), "only where the bars don't say their numbers"
    assert (scale(two, "crosses"), two.find(f".//{CHART}catAx/{CHART}scaling/{CHART}orientation").get("val")) == ("max", "maxMin"), \
        "the first one is at the top, and the scale at the bottom"


@pytest.mark.parametrize("make", [office.make_word, office.make_excel, office.make_slides])
def test_the_letters_of_a_chart(make: Callable[[str, str], bytes]) -> None:
    """The same as those of the document. Otherwise Word takes those of its theme, and for the title still others."""
    drawing = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    tree, = drawings(make(f"## Parts\n\n{PARTS}\nChart: pie, Where it goes\n", "x"))
    places = [parent for parent in tree.iter() if parent.tag in (f"{drawing}rPr", f"{drawing}defRPr") and parent.get("sz")]
    assert len(places) == 3, "the names, the title and the numbers"
    for place in places:
        assert (place.find(f"{drawing}latin").get("typeface"), place.find(f"{drawing}cs").get("typeface")) == ("Calibri", "Nirmala UI")


def test_the_frame_of_a_chart() -> None:
    drawing = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    text = f"{TWO}\nChart: bars\n"
    in_word, in_excel, on_a_slide = [drawings(make(text, "x"))[0].find(f"{CHART}spPr") for make in (office.make_word, office.make_excel, office.make_slides)]
    assert in_word.find(f"{drawing}ln/{drawing}noFill") is not None and on_a_slide is None
    assert in_excel.find(f"{drawing}ln/{drawing}solidFill/{drawing}srgbClr").get("val") == charts.GROUND, "it lies on the lines of the sheet"
    assert [look.find(f"{drawing}solidFill/{drawing}srgbClr").get("val") for look in (in_word, in_excel)] == ["FFFFFF"] * 2, "its letters are dark"


def without_number(tree: ElementTree.Element) -> list[int]:
    return [int(label.find(f"{CHART}idx").get("val")) for label in tree.iter(f"{CHART}dLbl") if label.find(f"{CHART}delete").get("val") == "1"]


def test_the_small_parts_of_a_pie() -> None:
    """Their numbers would lie on top of each other."""
    tree, = drawings(office.make_word(f"{PARTS}\nChart: pie\n", "x"))
    assert without_number(tree) == [4, 6, 7], "phone, medicine and other stand beside clothes"
    for rows, missing in ((["A|97", "B|3"], []), (["A|1"] * 8, []), (["A|50", "B|0", "C|50"], [1]), (["A|24", "B|3", "C|3", "D|20", "E|50"], []),
                          (["A|50%", "B|1.5%", "C|1.5%", "D|47%"], [2])):
        chart = drawn("Chart: pie", "What|How much", *(f"{n}{row}" for n, row in enumerate(rows)))
        assert charts._without_room(chart) == missing, rows
    unknown = drawn("Chart: pie", "What|How much", "A|=B9*2", "B|=B8*2", with_formulas=True)
    assert charts._without_room(unknown) == [], "nobody knows yet how big they are"


def test_in_powerpoint() -> None:
    from pptx import Presentation

    show = Presentation(BytesIO(office.make_slides(SALES + "Chart: pie\n", "x")))
    title, columns, pie = show.slides
    assert [slide.shapes.title.text for slide in show.slides] == ["Shop", "Sales & more", "Sales & more"]
    assert not any(shape.has_table for slide in show.slides for shape in slide.shapes), "the chart holds the same numbers"
    chart, = [shape.chart for shape in columns.shapes if shape.has_chart]
    assert (str(chart.chart_type), chart.chart_title.text_frame.text, chart.has_legend) == ("COLUMN_CLUSTERED (51)", "Sales per month", True)
    assert list(chart.plots[0].categories) == ["January", "February", "मार्च"]
    assert [(series.name, series.values) for series in chart.plots[0].series] == [("Online", (120000, 135500, 110000)), ("In the shop", (95000, None, 102000))]
    assert [str(series.format.fill.fore_color.rgb) for series in chart.plots[0].series] == ["257DE0", "F47230"]
    chart, = [shape.chart for shape in pie.shapes if shape.has_chart]
    assert (str(chart.chart_type), chart.chart_title.text_frame.text, len(chart.plots[0].series)) == ("PIE (5)", "Online", 1)
    assert "Click to add" not in "".join(shape.text_frame.text for slide in show.slides for shape in slide.shapes if shape.has_text_frame)
    slide, = Presentation(BytesIO(office.make_slides(f"## Two *years*\n\n{TWO}\nChart: columns, Two years\n", "x"))).slides
    chart, = [shape.chart for shape in slide.shapes if shape.has_chart]
    assert slide.shapes.title.text == "Two years" and not chart.has_title, "it stands above it already"


def test_a_table_and_other_text_beside_it() -> None:
    """The table is only left out when its chart comes right after it."""
    from pptx import Presentation

    text = SALES.replace("Chart: columns, Sales per month", "- a point\n\n| a | b |\n|---|---|\n| x | 1 |\n\nChart: bars\n\n- another point")
    show = Presentation(BytesIO(office.make_slides(text, "x")))
    kinds = [["table" if shape.has_table else "chart" if shape.has_chart else shape.text_frame.text for shape in slide.shapes] for slide in show.slides]
    assert kinds == [["Shop"], ["Sales & more", "table"], ["Sales & more", "a point"], ["Sales & more", "chart"], ["Sales & more", "another point"]]


def test_in_word() -> None:
    from docx import Document
    from openpyxl import load_workbook

    data = office.make_word(SALES + "Chart: lines\n", "x")
    file = ZipFile(BytesIO(data))
    assert file.testzip() is None and len(file.namelist()) == len(set(file.namelist()))
    document = Document(BytesIO(data))
    assert len(document.tables) == 1, "the table stays"
    kinds = [part for part in document.part.package.iter_parts() if "/charts/" in part.partname]
    assert [(str(part.partname), part.content_type) for part in kinds] == [(f"/word/charts/chart{n}.xml", charts.DRAWING) for n in (1, 2)]
    for part, kind, title in zip(kinds, ("barChart", "lineChart"), ("Sales per month", ""), strict=True):
        tree = ElementTree.fromstring(part.blob)
        assert tree.find(f".//{CHART}{kind}") is not None and "".join(tree.find(f"{CHART}chart/{CHART}title").itertext() if title else ()) == title
        link = tree.find(f"{CHART}externalData").get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        # What a click on "Edit data" shows
        sheet = load_workbook(BytesIO(part.rels[link].target_part.blob)).active
        assert [[cell.value for cell in row] for row in sheet.iter_rows()] == [
            [None, "Online", "In the shop"], ["January", 120000, 95000], ["February", 135500, None], ["मार्च", 110000, 102000]]
    places = re.findall(r'<wp:docPr id="(\d+)" name="([^"]*)"/>.*?<c:chart [^>]*r:id="(\w+)"', file.read("word/document.xml").decode(), re.DOTALL)
    assert [(number, name) for number, name, _ in places] == [("1001", "Sales per month"), ("1002", "Chart 2")]
    assert [str(document.part.rels[link].target_part.partname) for _, _, link in places] == ["/word/charts/chart1.xml", "/word/charts/chart2.xml"]


def test_in_excel() -> None:
    from openpyxl import load_workbook

    text = SALES + "Chart: lines\n\n## Costs 'now'\n\n| No. | What | Price | Double |\n|---|---|---|---|\n| 1 | Tea | ₹20 | =C2*2 |\n| 2 | Rice | ₹80.50 | =C3*2 |\n\nChart: pie\nChart: bars, Twice\n"
    data = office.make_excel(text, "x")
    book = load_workbook(BytesIO(data))
    assert [(sheet.title, len(sheet._charts)) for sheet in book] == [("Sales & more", 2), ("Costs 'now", 2)]
    assert (book.worksheets[1]["C2"].value, book.worksheets[1]["C2"].number_format, book.worksheets[1]["C3"].value) == (20, '"₹"#,##0', 80.5)
    trees = {name: ElementTree.fromstring(ZipFile(BytesIO(data)).read(name)) for name in ZipFile(BytesIO(data)).namelist() if "/charts/chart" in name}
    refs = [[cells.text for cells in tree.iter(f"{CHART}f")] for tree in trees.values()]
    first = ["'Sales & more'!$B$1", "'Sales & more'!$A$2:$A$4", "'Sales & more'!$B$2:$B$4", "'Sales & more'!$C$1", "'Sales & more'!$A$2:$A$4", "'Sales & more'!$C$2:$C$4"]
    sheet = "'Costs ''now'!"
    price = [f"{sheet}$C$1", f"{sheet}$B$2:$B$3", f"{sheet}$C$2:$C$3"]
    assert refs == [first, first, price, [*price, f"{sheet}$D$1", f"{sheet}$B$2:$B$3", f"{sheet}$D$2:$D$3"]], "it looks its numbers up in its own sheet, without the sum"
    assert not any(tree.findall(f"{CHART}externalData") for tree in trees.values()), "there is no second workbook that nobody could find"
    assert [tree.find(f"{CHART}roundedCorners").get("val") for tree in trees.values()] == ["0"] * 4
    places = [(chart.anchor._from.col, chart.anchor._from.row) for chart in book.worksheets[0]._charts]
    assert places == [(4, 2), (4, 20)], "beside the table, one below the other"
    assert book.worksheets[0].page_setup.orientation == "portrait", "across, the second one would be cut in two"
    alone = load_workbook(BytesIO(office.make_excel(SALES, "x"))).active
    assert alone.page_setup.orientation == "landscape"


def test_drawn_for_a_pdf() -> None:
    page = office.make_page(SALES + "Chart: lines, <b>Tom & Asha's</b>\n", "x")
    assert (page.count("<figure><svg"), page.count("<table>"), page.count("<script")) == (2, 1, 0) and "&lt;b&gt;Tom &amp; Asha" in page
    for svg in re.findall(r"<svg.*?</svg>", page):
        ElementTree.fromstring(svg)
        assert "nan" not in svg and "http" not in svg.replace("http://www.w3.org/2000/svg", ""), "it asks nothing of anybody"
    chart = drawn("Chart: columns, Rain", "Month|Rain", "May|1,20,000", "June|80,500.75")
    assert seen(chart) == ["Rain", "May", "June", "1,20,000", "80,500.75"], "every column says its number, so there is no scale"
    many = drawn("Chart: columns", "Month|Rain", *(f"Day {n}|{n * 10000}" for n in range(1, 16)))
    assert [text for text in seen(many) if not text.startswith("Day")] == ["Rain", "0", "50,000", "1,00,000", "1,50,000"] or "150,000" in seen(many)


def shapes(chart: Chart, name: str) -> list[dict[str, str]]:
    return [dict(shape.attrib) for shape in ElementTree.fromstring(as_drawing(chart)).iter(f"{{http://www.w3.org/2000/svg}}{name}")]


def test_below_zero() -> None:
    for kind in ("columns", "bars"):
        chart = drawn(f"Chart: {kind}", "Month|Profit", "May|₹12,500", "June|-₹8,000", "July|₹0")
        assert [text for text in seen(chart) if "₹" in text] == ["₹12,500", "-₹8,000", "₹0"]
        ground, = shapes(chart, "line")
        up, down, nothing = [[float(n) for n in re.match(r"M([\d.]+) ([\d.]+)", shape["d"]).groups()] for shape in shapes(chart, "path")]
        if kind == "columns":
            assert up[1] < float(ground["y1"]) == pytest.approx(down[1], abs=0.2)
        else:
            assert down[0] < float(ground["x1"]) == pytest.approx(up[0], abs=0.2)


def test_a_missing_number() -> None:
    path = shapes(drawn("Chart: line", "Day|Steps", "1x|5", "2x|6", "3x|", "4x|7", "5x|8"), "path")[0]["d"]
    assert re.sub(r"[\d.]+ [\d.]+", "", path).split() == ["M", "L", "M", "L"], "the line has a gap there"


def test_names_beside_the_bars() -> None:
    """There is more room for them than below the columns."""
    name, longer = "Thiruvananthapuram and around", "A shop with a name that is longer than anybody can remember"
    chart = drawn("Chart: bars", "Town|Visitors", f"{name}|7100", f"{longer}|6400")
    assert seen(chart)[1:3] == [name, longer[:35].rstrip() + "\u2026"] and name not in seen(drawn("Chart: columns", "Town|Visitors", f"{name}|7100", f"{longer}|6400"))
    left, = {float(text["x"]) for text in shapes(chart, "text") if text["text-anchor"] == "end"}
    assert left < 700 * 0.4, "the bars keep the larger part"


def test_far_from_zero() -> None:
    """A line shows how something changes, a column how much it is."""
    rows = ("Year|People", "2025|1,00,10,000", "2026|1,00,20,000")
    assert "0" not in seen(drawn("Chart: line", *rows)) and "1,00,10,000" in seen(drawn("Chart: line", *rows))
    flat = drawn("Chart: line", "Year|People", "2025|5", "2026|5")
    assert seen(flat)[:3] == ["People", "0", "1"]
    assert "0.2" in seen(drawn("Chart: line", "Year|People", "2025|0", "2026|0"))


@pytest.mark.parametrize("kind", ["columns", "bars", "lines"])
def test_eight_together(kind: str) -> None:
    chart = drawn(f"Chart: {kind}", "Month|" + "|".join(f"Town with a long name {n}" for n in range(8)), *(f"Month {m}|" + "|".join(str(m * 10 + n) for n in range(8)) for m in range(12)))
    drawing = as_drawing(chart)
    assert all(f"#{colour}" in drawing for colour in charts.COLOURS) and [text for text in seen(chart) if "Town" in text] == [f"Town with a long name {n}" for n in range(8)]
    wide, high = [float(n) for n in re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', drawing).groups()]
    places: list[tuple[float, float]] = [(float(text["x"]), float(text["y"])) for text in shapes(chart, "text")]
    assert all(0 <= x <= wide and 0 <= y <= high for x, y in places) and high == (pytest.approx(350 * 2.6) if kind == "bars" else 350)


def test_a_pie() -> None:
    chart = drawn("Chart: pie", "What|Rupees", "Rent|18,000", "Food|6,000", "Nothing|")
    assert seen(chart) == ["Rupees", "Rent: 18,000 (75%)", "Food: 6,000 (25%)", "Nothing: 0 (0%)"] and len(shapes(chart, "path")) == 2
    shares = drawn("Chart: pie", "What|Share", "Rent|60%", "Food|30%")
    assert seen(shares) == ["Share", "Rent: 60%", "Food: 30%"], "the numbers of the table, not new ones"
    whole = drawn("Chart: pie", "What|Rupees", "Rent|5")
    assert len(shapes(whole, "circle")) == 1 and seen(whole) == ["Rupees", "Rent: 5 (100%)"]


def test_a_thousand_points() -> None:
    chart = drawn("Chart: line", "Day|Steps", *(f"{n}. day|{n % 50}" for n in range(1000)))
    assert len(seen(chart)) < 60 and shapes(chart, "circle") == [], "names and dots would lie on top of each other"


def test_a_chart_in_a_file(real: Bench) -> None:
    """The whole way: the tool gets the markdown, and the file has the chart."""
    real.text("make_document", path="Desktop\\Sales.docx", content=SALES, show=False)
    assert "word/charts/chart1.xml" in ZipFile(real.paths.desktop / "Sales.docx").namelist()
    said = real.failure("make_document", path="Desktop\\Sales.pptx", content=SALES.replace("columns", "pie").replace("1,35,500", "-5"), show=False)
    assert said == charts.BELOW_ZERO and not (real.paths.desktop / "Sales.pptx").exists()
