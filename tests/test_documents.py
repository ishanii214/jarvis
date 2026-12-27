"""Word, Excel, PowerPoint and PDF files that Jarvis makes. Everything is read back from the finished file."""
from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest

from bench import Bench, dry_bench, real_bench
from jarvis import office
from jarvis.errors import ToolFailed
from jarvis.markdown import blocks_of, pieces_of, plain_text

REPORT = """# Report for *Asha*

The first **line** with a [page](https://a.example/x_(y)) and my_file_name.txt.
कुल जमा अच्छा रहा।

1. one
2. two
   - inner
3. three

Then again:

1. first

## Costs

| Item | Price | Share | Phone | Double |
|---|---:|:-:|---|---|
| Tea \\| milk | 1,200 | 12% | 0987 | =B2*2 |
| Rent | 3.5 | 2.5% | +91 98 | =WEBSERVICE("https://a.example") |

> said so

```python
print("<b>*no*</b>")
```
"""


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return real_bench(tmp_path)


def shape(text: str) -> list[tuple[Any, ...]]:
    return [(b.kind, b.rows or b.text, b.level, b.number) for b in blocks_of(text)]


# Markdown

def test_blocks() -> None:
    assert shape("a\nb\n\nc") == [("text", "a b", 0, 0), ("text", "c", 0, 0)]
    assert shape("## Two ##\n- x\n  more\n    * y\n7) z") == [("heading", "Two", 2, 0), ("item", "x more", 0, 0), ("item", "y", 2, 0), ("item", "z", 0, 7)]
    assert shape("***\n- - -\n---") == [("line", "", 0, 0)] * 3
    assert shape("```\n# no\n\n- no\n") == [("code", "# no\n\n- no\n", 0, 0)], "code that never ends"
    assert shape("a | b\n--- | ---\n1\\|2 | 3 | 4\n5 |\nend") == [("table", (("a", "b"), ("1|2", "3"), ("5", "")), 0, 0), ("text", "end", 0, 0)]
    assert shape("a | b\n---") == [("text", "a | b", 0, 0), ("line", "", 0, 0)]
    assert blocks_of("\r\n \n") == []


def test_pieces() -> None:
    assert [(p.text, p.bold, p.italic) for p in pieces_of("a **b *c*** d")] == [("a ", False, False), ("b ", True, False), ("c", True, True), (" d", False, False)]
    assert plain_text(r"2 * 3 * 4, my_file_name, \*star\*, `**x**`") == "2 * 3 * 4, my_file_name, *star*, **x**"
    link, = [p for p in pieces_of("see [here](https://a.example/x_(y)).") if p.address]
    assert (link.text, link.address) == ("here", "https://a.example/x_(y)")
    assert not [p for p in pieces_of("[x](javascript:alert(1)) [y](file:///C:/a.exe)") if p.address]


def test_long_lines_dont_take_long() -> None:
    for nasty in ("*" * 20_000, "[" * 20_000, "_a" * 10_000, "|" * 5_000 + "\n" + "|-" * 5_000, "**a" * 5_000):
        blocks = blocks_of(nasty)
        for block in blocks:
            pieces_of(block.text)


# Files

def test_word() -> None:
    from docx import Document

    document = Document(BytesIO(office.make_word(REPORT, "report")))
    lines = [(p.style.name, p.text) for p in document.paragraphs if p.text]
    assert lines[:4] == [("Title", "Report for Asha"), ("Normal", "The first line with a page and my_file_name.txt. कुल जमा अच्छा रहा।"), ("List Number", "one"), ("List Number", "two")]
    assert ("List Bullet", "inner") in lines and ("Heading 2", "Costs") in lines and ("Normal", 'print("<b>*no*</b>")') in lines
    one, two, three, again = [p._p.pPr.numPr.numId.val for p in document.paragraphs if p.style.name == "List Number"]
    assert one == two == three != again, "the second list begins again"
    assert [cell.text for cell in document.tables[0].rows[1].cells] == ["Tea | milk", "1,200", "12%", "0987", "=B2*2"]
    assert [r.target_ref for r in document.part.rels.values() if r.is_external] == ["https://a.example/x_(y)"]
    letter = Document(BytesIO(office.make_word("Dear Asha,\n\nthank you.", "letter")))
    assert [p.text for p in letter.paragraphs] == ["Dear Asha,", "thank you."], "the name of the file isn't put on top"


def test_hindi_in_word() -> None:
    """Word 2007, which the owner has, shows boxes for these letters unless they are marked and stand by themselves."""
    from docx import Document
    from docx.oxml.ns import qn

    text = "# घर for all\n\nकुल **जमा 2,500 रुपये** है. *बहुत* [अच्छा page](https://a.example) ગુજરાતી\n\n| घर | b |\n|---|---|\n| तीन | 3 |\n\n```\nx = 1  # हर\n```"
    document = Document(BytesIO(office.make_word(text, "x")))
    runs = [run for run in document.element.body.iter(qn("w:r")) if run.text]

    def has(run: Any, name: str) -> bool:
        return run.rPr is not None and run.rPr.find(qn(f"w:{name}")) is not None

    marked = {run.text: has(run, "cs") for run in runs}
    assert marked == {"घर": True, " for all": False, "कुल": True, " ": False, "जमा 2,500 रुपये": True, "है": True, ". ": False, "बहुत": True, "अच्छा": True, " page": False,
                      "ગુજરાતી": True, "b": False, "तीन": True, "3": False, "x = 1  # ": False, "हर": True}
    assert "".join(run.text for run in runs).startswith("घर for allकुल जमा 2,500 रुपये है. बहुत अच्छा page ગુજરાતી"), "nothing is lost or moved"
    look = {run.text: [has(run, name) for name in ("bCs", "iCs")] for run in runs}
    assert (look["जमा 2,500 रुपये"], look["बहुत"], look["कुल"]) == ([True, False], [False, True], [False, False])
    normal = document.styles["Normal"].element.rPr
    assert (normal.rFonts.get(qn("w:cs")), normal.find(qn("w:szCs")).get(qn("w:val"))) == ("Nirmala UI", "22")


def test_paper() -> None:
    from docx import Document
    from docx.oxml.ns import qn
    from openpyxl import load_workbook

    text = f"| n | What it is |\n|---|---|\n| 1 | {'long ' * 20}|\n| 2 | b |"
    document = Document(BytesIO(office.make_word(text, "x")))
    page, table = document.sections[0], document.tables[0]
    assert (round(page.page_width.mm), round(page.page_height.mm)) == (210, 297)
    narrow, wide = [cell.width.mm for cell in table.rows[1].cells]
    assert narrow < 30 < 120 < wide and round(narrow + wide) == 166
    rows = [[name for name in ("cantSplit", "tblHeader") if row._tr.trPr.find(qn(f"w:{name}")) is not None] for row in table.rows]
    assert rows == [["cantSplit", "tblHeader"], ["cantSplit"], ["cantSplit"]]
    for columns, across in ((2, "portrait"), (12, "landscape")):
        table = "|".join(["a long head"] * columns)
        sheet = load_workbook(BytesIO(office.make_excel(f"{table}\n{'|'.join(['---'] * columns)}\n{table}", "x"))).active
        assert (sheet.page_setup.orientation, sheet.page_setup.paperSize, sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight) == (across, 9, 1, 0)
        assert sheet.sheet_properties.pageSetUpPr.fitToPage and sheet.print_title_rows == "$1:$1"


def test_numbers_end_below_each_other() -> None:
    from docx import Document
    from openpyxl import load_workbook
    from pptx import Presentation

    text = "## Rain\n\n| Year | Rain | Town | Growth |\n|---|---|---|---|\n| 2025 | 1,200 | Pune | 4% |\n| 2026 | – | 5 | -2% |\n"
    wanted = [[False, True, False, True]] * 3               # the first column names the rows, and the third one holds a word
    table = Document(BytesIO(office.make_word(text, "x"))).tables[0]
    assert [[str(cell.paragraphs[0].alignment) == "RIGHT (2)" for cell in row.cells] for row in table.rows] == wanted
    slide, = Presentation(BytesIO(office.make_slides(text, "x"))).slides
    table = next(shape.table for shape in slide.shapes if shape.has_table)
    assert [[str(cell.text_frame.paragraphs[0].alignment) == "RIGHT (3)" for cell in row.cells] for row in table.rows] == wanted
    page = office.make_page(text, "x")
    assert re.findall("<t[hd]( class=number)?>", page) == ["", " class=number", "", " class=number"] * 3
    # Excel puts the years at the right too, and what a formula gives.
    sheet = load_workbook(BytesIO(office.make_excel(text.replace("4%", "=B2/100"), "x"))).active
    assert [[cell.alignment.horizontal == "right" for cell in row] for row in sheet["A1:D3"]] == [[True, True, False, True]] * 3


def test_text_below_a_table() -> None:
    from openpyxl import load_workbook

    text = f"| a |\n|---|\n| ज |\n\n{'word ' * 30}\n\n```\nif x_1 * 2:\n\n    y_1 = 2\n```"
    sheet = load_workbook(BytesIO(office.make_excel(text, "x"))).active
    column = [cell.value for cell in sheet["A"]]
    assert column[:3] == ["a", "ज", None] and column[-3:] == ["if x_1 * 2:", None, "    y_1 = 2"]
    assert all(len(line or "") <= 80 for line in column) and "".join(column[3:-3]).split() == ["word"] * 30
    assert (sheet["A1"].font.name, sheet["A2"].font.name) == ("Calibri", "Nirmala UI"), "so that a row is high enough for the signs above"


def test_excel() -> None:
    from openpyxl import load_workbook

    book = load_workbook(BytesIO(office.make_excel(REPORT + "\n## Costs\n\n| a |\n|---|\n| 1 |\n\n## Last words\n\nbye", "report")))
    assert book.sheetnames == ["Costs", "Costs 2"]
    sheet = book["Costs"]
    assert [[c.value for c in row] for row in sheet["A1:E3"]] == [
        ["Item", "Price", "Share", "Phone", "Double"], ["Tea | milk", 1200, 0.12, "0987", "=B2*2"], ["Rent", 3.5, 0.025, "+91 98", '=WEBSERVICE("https://a.example")']]
    assert (sheet["E2"].data_type, sheet["E3"].data_type) == ("f", "s"), "a formula that reaches out is only text"
    assert [sheet[f"{c}2"].number_format for c in "BC"] == ["#,##0", "0%"]
    below = [row[0].value for row in sheet.iter_rows(min_row=4)]
    assert below[:3] == [None, "Report for Asha", "The first line with a page and my_file_name.txt. कुल जमा अच्छा रहा।"] and below[-2] == "said so"
    assert [c.value for c in book["Costs 2"]["A"]] == ["a", 1, None, "Last words", "bye"]


def test_functions_that_an_old_excel_lacks() -> None:
    """The owner's Excel is from 2007. Without a mark that nobody sees, a new one shows an error for them, too."""
    from openpyxl import load_workbook

    for formula, name in (("=XLOOKUP(A2,A2:A3,B2:B3)", "XLOOKUP"), ('=IF(A2="(x","a",ifs(B2>1,2))', "IFS"), ('=TEXTJOIN(", ",TRUE,A2:A3)', "TEXTJOIN")):
        with pytest.raises(ToolFailed, match=rf"Not every Excel knows {name}\(\)\."):
            office.make_excel(f"| A | B |\n|---|---|\n| 1 | {formula} |", "x")
    known = ('=IFERROR(VLOOKUP(A2,A2:B3,2,FALSE),"IFS(1)")', "='North (A)'!B2+SUM (B2:B3)", '=DATEDIF(A2,TODAY(),"y")')
    for formula in known:
        assert load_workbook(BytesIO(office.make_excel(f"| A | B |\n|---|---|\n| 1 | {formula} |", "x"))).active["B2"].data_type == "f", formula


@pytest.mark.parametrize("formula", ["=HYPERLINK(\"https://a.example\")", "=[other.xlsx]S!A1", "=cmd|' /c calc'!A0", "='\\\\pc\\x'!A1", "=RTD(1)", "=IMAGE (\"x\")", "=dde(1)"])
def test_formulas_that_reach_out(formula: str) -> None:
    from openpyxl import Workbook

    cell = Workbook().active["A1"]
    office._put(cell, formula)
    assert (cell.value, cell.data_type) == (formula, "s")


def test_names_of_sheets() -> None:
    taken: list[str] = []
    for name in ("a/b:c?", "", "'x'", "L" * 40, "l" * 40, "History" * 9):
        taken.append(office._sheet_name(name, taken))
    assert taken[:4] == ["a b c", "Sheet", "x", "L" * 31] and taken[4] == "l" * 29 + " 2" and all(len(name) <= 31 for name in taken)


def test_excel_needs_a_table() -> None:
    with pytest.raises(ToolFailed, match="at least one markdown table"):
        office.make_excel("only words", "x")
    for make in (office.make_word, office.make_excel, office.make_slides, office.make_page):
        with pytest.raises(ToolFailed, match="content is empty"):
            make(" \n", "x")


def slides_of(text: str) -> list[tuple[str, list[str], str]]:
    from pptx import Presentation

    show = Presentation(BytesIO(office.make_slides(text, "talk")))
    return [(slide.shapes.title.text, [s.text_frame.text if s.has_text_frame else "table" for s in slide.shapes if s != slide.shapes.title],
             slide.notes_slide.notes_text_frame.text if slide.has_notes_slide else "") for slide in show.slides]


def test_slides() -> None:
    text = "# Tea\n\nA short talk\n\n## Why\n\n- warm\n  - very\n1. cheap\n\nNotes: smile\n\n## Prices\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nnot much"
    assert slides_of(text) == [("Tea", ["A short talk"], ""), ("Why", ["warm\nvery\n1. cheap"], "smile"), ("Prices", ["table"], ""), ("Prices", ["not much"], "")]
    assert slides_of("# Only") == [("Only", [], "")], "no empty box that asks for text"
    long = slides_of("## Many\n" + "\n".join(f"- {n}" for n in range(20)))
    assert [title for title, _, _ in long] == ["Many"] * 3 and sum(len(body[0].splitlines()) for _, body, _ in long) == 20
    assert slides_of("no heading") == [("talk", ["no heading"], "")]
    with pytest.raises(ToolFailed, match="80 is the most"):
        slides_of("\n".join(f"# {n}" for n in range(81)))


def test_what_is_too_long_for_one_slide() -> None:
    from pptx import Presentation
    from pptx.util import Pt

    rows = "\n".join(f"| {n} | {'long ' * (30 if n % 5 == 0 else 1)}| हिंदी |" for n in range(40))
    show = Presentation(BytesIO(office.make_slides(f"# Talk\n\n## Numbers\n\n| No. | What | c |\n|---|---|---|\n{rows}", "x")))
    tables = [shape.table for slide in show.slides for shape in slide.shapes if shape.has_table]
    seen = [[row.cells[0].text for row in table.rows] for table in tables]
    assert len(seen) > 1 and all(part[0] == "No." for part in seen) and [n for part in seen for n in part[1:]] == [str(n) for n in range(40)]
    assert {slide.shapes.title.text for slide in list(show.slides)[1:]} == {"Numbers"}
    for table in tables:
        few, many, some = [column.width for column in table.columns]
        assert few < some < many and sum(row.height for row in table.rows) <= Pt(385)
    points = "\n".join(f"- {n} " + "a rather long point " * 15 for n in range(8))
    show = Presentation(BytesIO(office.make_slides(f"## Points\n\n{points}\n\n## Code\n\n```\n" + "x = 1\n" * 30 + "```", "x")))
    texts = [slide.placeholders[1].text_frame.text for slide in show.slides]
    assert len(texts) == 3 and [line[0] for text in texts[:2] for line in text.splitlines()] == list("01234567")
    sizes = [slide.placeholders[1].text_frame.paragraphs[0].runs[0].font.size.pt for slide in show.slides]
    assert sizes[0] == 16 and sizes[2] < 11, "smaller, so that it stays on the slide"


def test_the_marks_belong_to_the_layouts() -> None:
    from pptx import Presentation

    show = Presentation(BytesIO(office.make_slides("# A\n\nb\n\n## C\n\n- d\n\n## E\n\n| f |\n|---|\n| g |", "x")))
    for number, layout in enumerate(show.slide_layouts):
        ids = layout.element.xpath("//p:cNvPr/@id")
        marks = [shape for shape in layout.shapes if not shape.is_placeholder]
        assert len(marks) == (number in (0, 1, 5)) and len(ids) == len(set(ids)), layout.name
    assert all(shape.is_placeholder or shape.has_table for slide in show.slides for shape in slide.shapes)


def test_nothing_in_a_page_runs() -> None:
    page = office.make_page("# <script>x</script>\n\n<img src=x onerror=y> [a](https://a.example/\"onclick=z)\n\n| <b> |\n|---|\n| <i> |\n\n```\n</pre><script>\n```", "a</title><script>")
    assert "<script" not in page and "<img" not in page and '"onclick' not in page and "default-src 'none'" in page
    assert re.search(r'href="https://a.example/&quot;onclick=z"', page)


def test_lists_in_a_page() -> None:
    page = re.split(r"<body[^>]*>", office.make_page("- a\n  - b\n    - c\n- d\n\n3. e", "x"))[1]
    assert re.sub(r"\s", "", page).startswith("<ul><li>a</li><ul><li>b</li><ul><li>c</li></ul></ul><li>d</li></ul><olstart=3><li>e</li></ol>")


def test_signs_that_office_cant_store() -> None:
    for make in (office.make_word, office.make_slides):
        assert make("a\x00b\x0b\uffff c", "x")
    assert office.make_excel("| a\x00 |\n|---|\n| b\x1f |", "x")


def test_nothing_that_can_run_is_inside() -> None:
    for make in (office.make_word, office.make_excel, office.make_slides):
        names = ZipFile(BytesIO(make(REPORT, "x"))).namelist()
        assert not [n for n in names if re.search(r"vba|activex|embed|externalLink", n, re.I)]


# The tool

@pytest.mark.parametrize("ending", ["docx", "xlsx", "pptx"])
def test_a_new_document_needs_no_question(bench: Bench, ending: str) -> None:
    path = bench.paths.documents / "New" / f"report.{ending}"
    assert bench.text("make_document", path=str(path), content=REPORT) == f"Created {path}. It is open now."
    assert path.read_bytes()[:2] == b"PK" and bench.cards == [] and bench.pc.calls == [("open_path", str(path))]
    failure = bench.failure("make_document", path=str(path), content=REPORT)
    assert "already exists, so nothing was written. Set replace to true" in failure
    # Jarvis made it, so nothing of the owner's is lost.
    assert "The old version is kept at" in bench.text("make_document", path=str(path), content=REPORT, replace=True, show=False)
    assert bench.cards == [] and len(bench.pc.calls) == 1 and len(list(bench.paths.backups.iterdir())) == 1


def test_replacing_a_file_of_the_owner(bench: Bench) -> None:
    path = bench.paths.documents / "mine.docx"
    path.write_bytes(b"old")
    card = bench.card("make_document", path=str(path), content="new", replace=True)
    assert card and card.title == "Replace this Word file?" and path.read_bytes() == b"old"
    assert dict(card.rows)["Why you're asked"] == "This replaces a file you already have."
    assert "Replaced" in bench.text("make_document", path=str(path), content="new", replace=True)
    backup, = bench.paths.backups.iterdir()
    assert backup.read_bytes() == b"old"


def test_places_and_endings(bench: Bench, tmp_path: Path) -> None:
    card = bench.card("make_document", path=str(tmp_path / "elsewhere" / "a.xlsx"), content=REPORT)
    assert card and card.title == "Create this Excel file?"
    for name in ("a.docm", "a.txt", "a", "a.exe"):
        assert "has to end in" in bench.failure("make_document", path=str(bench.paths.documents / name), content="x")
    assert bench.run("make_document", path=str(bench.paths.program / "jarvis" / "a.docx"), content="x").status == "blocked"
    assert "table" in bench.failure("make_document", path=str(bench.paths.documents / "a.xlsx"), content="x")
    assert not (bench.paths.documents / "a.xlsx").exists()
    assert bench.toolbox.label("make_document", {"path": str(bench.paths.documents / "a.docx")}) == ("Making a document", "Documents\\a.docx")


def test_a_pdf(tmp_path: Path) -> None:
    from pypdf import PdfReader

    bench = dry_bench(tmp_path)
    path = bench.paths.documents / "report.pdf"
    bench.text("make_document", path=str(path), content=REPORT)
    text = " ".join(page.extract_text() for page in PdfReader(path).pages)
    assert "Report for Asha" in text and "Tea | milk" in text and "file://" not in text
    assert list(bench.paths.work.iterdir()) == [], "nothing is left of Edge"
