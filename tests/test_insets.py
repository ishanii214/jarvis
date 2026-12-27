"""Pictures of the owner's in Word, PowerPoint and PDF files: how they are written, where they stand and what may go in."""
from __future__ import annotations

import base64
import re
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw

from bench import Bench, real_bench
from jarvis import office
from jarvis.cancel import CancelToken
from jarvis.errors import ToolFailed
from jarvis.insets import GAP, Inset, Shown, in_a_field, in_a_row
from jarvis.markdown import blocks_of
from jarvis.tools.reading import read_picture

INCH = 914_400
MM = 36_000


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return real_bench(tmp_path)


def photo(wide: int = 1200, high: int = 800, kind: str = "JPEG") -> bytes:
    """Something with as many shades as a real photo."""
    file = BytesIO()
    Image.effect_noise((wide, high), 60).convert("RGB").save(file, kind)
    return file.getvalue()


def drawing(wide: int = 900, high: int = 900, clear: bool = False) -> bytes:
    picture = Image.new("RGBA" if clear else "RGB", (wide, high), (0, 0, 0, 0) if clear else "white")
    ImageDraw.Draw(picture).ellipse((40, 40, wide - 40, high - 40), fill="navy", outline="red", width=9)
    file = BytesIO()
    picture.save(file, "PNG")
    return file.getvalue()


def inset(wide: int, high: int, name: str = "a.jpg") -> Inset:
    return Inset(name, photo(wide // 10 or 1, high // 10 or 1), wide, high)


WIDE, TALL, PANORAMA, SMALL = inset(3000, 2000), inset(1500, 2500), inset(4000, 800), inset(300, 200)
ALL = {"wide": WIDE, "tall": TALL, "panorama": PANORAMA, "small": SMALL}


def shown(*insets: Inset, caption: str = "", size: str = "") -> list[Shown]:
    return [Shown(one, caption, size) for one in insets]


def lines_of(text: str) -> list[Any]:
    return [[(p.path, p.caption) for p in b.pictures] if b.kind == "pictures" else (b.kind, b.text) for b in blocks_of(text)]


# How they are written

def test_a_line_with_pictures() -> None:
    assert lines_of("![At *home*](Pictures\\a.jpg)") == [[("Pictures\\a.jpg", "At home")]]
    assert lines_of("![](C:\\Users\\Asha\\My photos\\sea (1).jpg)") == [[("C:\\Users\\Asha\\My photos\\sea (1).jpg", "")]], "Windows numbers copies like this"
    assert lines_of('![a](<b (c.png>) ![d [e]](Pictures/f.png "title")') == [[("b (c.png", "a"), ("Pictures/f.png", "d [e]")]]
    assert lines_of("one\n![a](b.jpg)\ntwo\n- ![c](d.jpg)\n- e\n1. ![f](g.jpg)") == [
        ("text", "one"), [("b.jpg", "a")], ("text", "two"), [("d.jpg", "c")], ("item", "e"), [("g.jpg", "f")]]


def test_a_size_behind_the_path() -> None:
    [block] = blocks_of('![a](b.png "small") ![](c d.png  " Large " ) ![e](f.png "huge") ![](g.png "")')
    assert [(picture.path, picture.size) for picture in block.pictures] == [("b.png", "small"), ("c d.png", "large"), ("f.png", ""), ("g.png", "")]


def test_what_isnt_a_line_of_pictures() -> None:
    for text in ("see ![a](b.jpg)", "![a](b.jpg) there", "![a]()", "![a] (b.jpg)", "[a](b.jpg)", "![a](b.jpg", "```\n![a](b.jpg)\n```", "| ![a](b.jpg) |\n|---|"):
        assert not [block for block in blocks_of(text) if block.pictures], text


def test_long_lines_dont_take_long() -> None:
    for nasty in ("![" * 20_000, "![a](" + " " * 20_000, "![a](" + "(" * 20_000, "![a](b) " * 5_000 + "x", "![a](b \"" * 5_000, "![a](" + "(b)" * 9_000 + "x"):
        blocks_of(nasty)


# How large they come out

def test_a_row() -> None:
    [(wide, high)] = in_a_row(shown(WIDE), 166, 120)
    assert (round(wide), round(high)) == (166, 111), "as wide as the text"
    [(wide, high)] = in_a_row(shown(TALL), 166, 120)
    assert (round(wide), round(high)) == (72, 120), "not a whole page for one that is upright"
    [(wide, high)] = in_a_row(shown(SMALL), 166, 120)
    assert round(wide) == 79, "it would look coarse any larger"
    row = in_a_row(shown(WIDE, TALL, PANORAMA), 166, 120)
    assert len({high for _, high in row}) == 1 and round(sum(wide for wide, _ in row) + 2 * GAP) == 166
    small = in_a_row(shown(WIDE, inset(40, 40)), 166, 120)
    assert small[0][1] == 40, "an icon doesn't make the photo beside it tiny"


@pytest.mark.parametrize("insets", [[WIDE], [TALL], [PANORAMA], [SMALL], [WIDE, TALL], [WIDE] * 2, [TALL] * 3, [PANORAMA] * 2, [WIDE, TALL, PANORAMA, SMALL]])
@pytest.mark.parametrize("field", [(11.7, 5.35), (5.3, 5.35), (12.5, 6.7)])
@pytest.mark.parametrize("caption", ["", "Sea", "A long caption that needs more than one line " * 3])
def test_a_field_of_a_slide(insets: list[Inset], field: tuple[float, float], caption: str) -> None:
    wide, high = field
    spots = in_a_field(shown(*insets, caption=caption), wide, high)
    for one, spot in zip(insets, spots, strict=True):
        assert spot.width / spot.height == pytest.approx(one.width / one.height), "nothing is pulled out of shape"
        assert min(spot.left, spot.top) > -0.01 and spot.left + spot.width < wide + 0.01 and spot.top + spot.height + spot.words_height < high + 0.01
        assert spot.height <= max(1.5, one.height / 72) + 0.01, "it would look coarse"
        assert spot.height > 0.4 and (spot.caption == caption.strip() or spot.caption.endswith("…")), "and everything can be seen"
    assert spots[0].top == 0
    boxes = [(min(s.left, s.words_left), s.top, max(s.left + s.width, s.words_left + s.words_width), s.top + s.height + s.words_height) for s in spots]
    for n, (left, top, right, bottom) in enumerate(boxes):
        for left2, top2, right2, bottom2 in boxes[n + 1:]:
            assert right <= left2 + 0.01 or right2 <= left + 0.01 or bottom <= top2 + 0.01 or bottom2 <= top + 0.01, "one lies on another"


def test_the_better_way_on_a_slide() -> None:
    beside = in_a_field(shown(TALL, WIDE), 11.7, 5.35)
    below = in_a_field(shown(PANORAMA, PANORAMA), 5.3, 5.35)
    assert beside[0].top == beside[1].top and beside[0].height == beside[1].height, "whatever their shape, they are equally high"
    assert below[0].left == below[1].left and below[0].top < below[1].top
    [thin] = in_a_field(shown(inset(9000, 100), caption="words"), 5.3, 5.35)
    assert thin.width == pytest.approx(5.3, abs=0.2) and thin.caption == "words"
    [logo] = in_a_field(shown(TALL, size="small"), 5.3, 5.35)
    assert logo.height == 1.5
    [middle] = in_a_field(shown(PANORAMA), 10, 6, in_the_middle=True)
    assert middle.height == pytest.approx(2, abs=0.06) and middle.top + middle.height / 2 == pytest.approx(3)


# In Word

def test_in_word() -> None:
    from docx import Document
    from docx.oxml.ns import qn

    text = "# Trip\n\nWords.\n\n![The sea](wide)\n\n1. one\n\n![a](wide) ![b](tall) ![](small)\n\n1. again\n\n![](small)"
    document = Document(BytesIO(office.make_word(text, "x", ALL)))
    assert [(p.style.name, p.text) for p in document.paragraphs if p.text] == [
        ("Title", "Trip"), ("Normal", "Words."), ("Caption", "The sea"), ("List Number", "one"), ("List Number", "again")]
    sizes = [(shape.width / MM, shape.height / MM) for shape in document.inline_shapes]
    assert [tuple(map(round, size)) for size in (sizes[0], sizes[-1])] == [(150, 100), (79, 53)] and len(sizes) == 5
    [table] = document.tables
    assert [cell.text for cell in table.rows[0].cells] == ["\na", "\nb", ""] and table._tbl.tblPr.find(qn("w:tblBorders")) is None
    assert sum(column.width for column in table.columns) / MM < 166 + GAP + 0.1
    words = [found.get("descr") for found in document.element.body.iter(qn("wp:docPr"))]
    assert words == ["The sea", "a", "b", "", ""], "for people who have it read out"
    first, second = [p._p.pPr.numPr.numId.val for p in document.paragraphs if p.style.name == "List Number"]
    assert first != second, "a list ends at a picture"
    assert len(document.part.package.image_parts) == 3, "the same picture is in the file only once"


def test_small_and_large_in_word() -> None:
    from docx import Document

    document = Document(BytesIO(office.make_word('words\n\n![](wide "small")\n\n![](tall "large")\n\n![](wide) ![](tall "small")', "x", ALL)))
    heights = [round(shape.height / MM) for shape in document.inline_shapes]
    assert heights == [30, 238, 30, 30], "a logo, one with a whole page, and two beside each other"


def test_nothing_but_pictures_in_word() -> None:
    """One page each, such as for scans that are to become one file."""
    from docx import Document

    document = Document(BytesIO(office.make_word("# Scans\n\n![](tall)\n![Two](tall)\n![](wide)", "x", ALL)))
    assert [p.paragraph_format.page_break_before for p in document.paragraphs if p._p.xpath(".//pic:pic")] == [False, True, True]
    first, second, third = [(shape.width / MM, shape.height / MM) for shape in document.inline_shapes]
    assert round(first[1]) == 214 and round(second[1]) == 238 and round(third[0]) == 166


# On slides

def shapes_of(text: str) -> list[list[tuple[str, str, tuple[float, ...]]]]:
    """Of every slide: what it holds, its words, and where it is, in inches."""
    from pptx import Presentation

    show = Presentation(BytesIO(office.make_slides(text, "talk", ALL)))
    slides = []
    for slide in show.slides:
        found = []
        for shape in slide.shapes:
            kind = "title" if shape == slide.shapes.title else "picture" if hasattr(shape, "image") else "table" if shape.has_table else "text"
            place = tuple(round(value / INCH, 2) for value in (shape.left, shape.top, shape.left + shape.width, shape.top + shape.height))
            found.append((kind, shape.text_frame.text if shape.has_text_frame else "", place))
        slides.append(found)
    return slides


def kinds(slide: list[tuple[str, str, tuple[float, ...]]]) -> list[str]:
    return [kind for kind, _, _ in slide]


def apart(slide: list[tuple[str, str, tuple[float, ...]]]) -> bool:
    boxes = [box for _, _, box in slide]
    inside = all(left >= 0 and top >= 0 and right <= 13.34 and bottom <= 7.51 for left, top, right, bottom in boxes)
    pairs = [(a, b) for n, a in enumerate(boxes) for b in boxes[n + 1:]]
    return inside and all(a[2] <= b[0] + 0.02 or b[2] <= a[0] + 0.02 or a[3] <= b[1] + 0.02 or b[3] <= a[1] + 0.02 for a, b in pairs)


def test_beside_the_text_of_a_slide() -> None:
    [slide] = shapes_of("## Sea\n\n- warm\n- blue\n\n![The *sea*](wide)")
    assert kinds(slide) == ["title", "text", "picture", "text"] and apart(slide)
    assert slide[1][2][2] < slide[2][2][0] and slide[3][1] == "The sea"
    pages = shapes_of("## Sea\n\n" + "\n".join(f"- {n} and some more words that fill a line and a half here" for n in range(12)) + "\n\n![](wide)\n![](tall)\n![](small)")
    assert all(apart(slide) for slide in pages) and [kinds(slide).count("picture") for slide in pages] == [2, 1], "they go along with the text"


def test_slides_with_nothing_but_pictures_under_the_heading() -> None:
    slides = shapes_of("# Talk\n\nby Asha\n\n## Photos\n\n" + "\n".join("![a](wide)" for _ in range(6)) + "\n\nNotes: smile\n\n## End\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n![](tall)")
    assert [slide[0][1] for slide in slides] == ["Talk", "Photos", "Photos", "End", "End"]
    assert [kinds(slide).count("picture") for slide in slides] == [0, 4, 2, 0, 1] and all(apart(slide) for slide in slides)
    assert kinds(slides[3]) == ["title", "table"] and kinds(slides[4]) == ["title", "picture"], "and no empty box that asks for text"


def test_a_picture_on_the_title() -> None:
    title, _ = shapes_of("# A talk about the sea and all that lives in it\n\nby Asha\n\n![](tall)\n\n## More\n\nwords")
    assert kinds(title) == ["title", "text", "picture"] and apart(title) and title[2][2][3] - title[2][2][1] > 5
    alone, _ = shapes_of("# Sea\n\n![](wide)\n\n## More\n\nwords")
    assert kinds(alone) == ["title", "picture"] and apart(alone)


def test_a_slide_show_of_photos() -> None:
    slides = shapes_of("# Goa\n\n![Sea](wide)\n![](tall)\n![a](wide) ![b](tall)")
    assert [kinds(slide) for slide in slides] == [["title"], ["picture", "text"], ["picture"], ["picture", "text", "picture", "text"]] and all(map(apart, slides))
    left, top, right, bottom = slides[2][0][2]
    assert bottom - top > 6.4 and abs((left + right) / 2 - 13.333 / 2) < 0.02, "it fills the slide"


# In a PDF, and not in Excel

def test_on_a_page() -> None:
    page = office.make_page('# T\n\nx\n\n![<b>"sea"](wide) ![](tall)', "x", ALL)
    head, body = page.split("<body")
    assert "default-src 'none'; img-src data:; style-src 'unsafe-inline'" in head and body.startswith(" class=text>")
    pictures = re.findall(r'<div style="width: ([\d.]+)mm"><img src="data:image/jpeg;base64,([^"]+)" alt="([^"]*)" style="height: ([\d.]+)mm">', body)
    assert [base64.b64decode(data) for _, data, _, _ in pictures] == [WIDE.data, TALL.data] and pictures[0][3] == pictures[1][3]
    assert pictures[0][2] == "&lt;b&gt;&quot;sea&quot;" and "<figcaption>&lt;b&gt;&quot;sea&quot;</figcaption>" in body and body.count("<figcaption") == 1
    assert "<body class=album>" in office.make_page("# T\n\n![](wide)\n![](tall)", "x", ALL)


def test_excel_takes_none(bench: Bench) -> None:
    said = bench.failure("make_document", path="Documents\\a.xlsx", content="| a |\n|---|\n| 1 |\n\n![x](Pictures\\a.jpg)")
    assert said == office.NO_PICTURES_IN_EXCEL and not (bench.paths.documents / "a.xlsx").exists()


# The tool, with real files

def test_from_the_owners_folder(bench: Bench) -> None:
    from docx import Document

    (bench.paths.pictures / "sea (1).jpg").write_bytes(photo(3000, 2000))
    (bench.paths.pictures / "logo.png").write_bytes(drawing(clear=True))
    bench.text("make_document", path="Documents\\a.docx", content="![Sea](Pictures\\sea (1).jpg)\n\n![](Pictures\\logo.png)\n\nend\n\n![](Pictures\\sea (1).jpg)", show=False)
    assert bench.cards == []
    document = Document(bench.paths.documents / "a.docx")
    kinds = sorted(part.content_type for part in document.part.package.image_parts)
    assert kinds == ["image/jpeg", "image/png"] and len(document.inline_shapes) == 3


def test_what_cant_go_in(bench: Bench, tmp_path: Path) -> None:
    (bench.paths.documents / "words.txt").write_text("x", encoding="utf-8")
    (bench.paths.pictures / "broken.jpg").write_bytes(b"\xff\xd8 no")
    for path, why in (("https://a.example/b.jpg", "on this PC"), ("Pictures\\none.jpg", ""), ("Documents\\words.txt", "isn't a picture"), ("Pictures\\broken.jpg", "")):
        said = bench.failure("make_document", path="Documents\\a.docx", content=f"![x]({path})")
        assert why in said and not (bench.paths.documents / "a.docx").exists(), path
    many = "\n".join(f"![](Pictures\\{n}.jpg)" for n in range(61))
    assert "61 pictures. 60 is the most" in bench.failure("make_document", path="Documents\\a.docx", content=many)
    assert bench.run("make_document", path="Documents\\a.docx", content="![x](C:\\Windows\\System32\\config\\SAM)").status == "blocked"


def test_a_picture_from_elsewhere_is_asked_for(bench: Bench, tmp_path: Path) -> None:
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "a.jpg").write_bytes(photo())
    card = bench.card("make_document", path="Documents\\a.docx", content=f"![x]({tmp_path / 'elsewhere' / 'a.jpg'})")
    assert card and card.title == "Read this file?" and dict(card.rows)["What happens"] == "The picture goes into the document."


def test_many_are_made_smaller(bench: Bench) -> None:
    from pptx import Presentation

    for n in range(13):
        (bench.paths.pictures / f"{n}.jpg").write_bytes(photo(1800 + n, 1200))
    bench.text("make_document", path="Documents\\a.pptx", content="\n".join(f"![](Pictures\\{n}.jpg)" for n in range(13)), show=False)
    sizes = [shape.image.size for slide in Presentation(bench.paths.documents / "a.pptx").slides for shape in slide.shapes]
    assert len(sizes) == 13 and {wide for wide, _ in sizes} == {1400}


def test_what_is_drawn_stays_sharp(bench: Bench) -> None:
    for name, data, kind in (("logo.png", drawing(), b"\x89PNG"), ("photo.png", photo(kind="PNG"), b"\xff\xd8"), ("photo.jpg", photo(), b"\xff\xd8")):
        file = bench.paths.pictures / name
        file.write_bytes(data)
        made, size = read_picture(file, bench.paths, CancelToken(), stays_clear=True)
        assert made.startswith(kind), name
        assert read_picture(file, bench.paths, CancelToken())[0].startswith(b"\xff\xd8"), "Claude looks at a JPEG"


def test_an_error_in_the_way() -> None:
    assert office.pictures_in("![a](b.jpg)\n\n![c](b.jpg) ![d](e.jpg)") == ["b.jpg", "e.jpg"]
    with pytest.raises(ToolFailed, match="empty"):
        office.pictures_in(" \n")
