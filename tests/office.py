"""Word, Excel, PowerPoint and PDF files and pictures for the tests, written by hand: ordinary ones as the programs themselves write them, and some that nobody means
well with."""
from __future__ import annotations

import bz2
import re
import zipfile
import zlib
from collections.abc import Iterable, Sequence
from io import BytesIO
from pathlib import Path

from PIL import Image

XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
STRICT = "http://purl.oclc.org/ooxml"
WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NAMES = (f'xmlns:w="{WORD}" xmlns:r="{OFFICE}" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
         'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
         'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:v="urn:schemas-microsoft-com:vml" '
         'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"')

KINDS = {"header": "wordprocessingml.header", "footer": "wordprocessingml.footer", "footnotes": "wordprocessingml.footnotes", "comments": "wordprocessingml.comments",
         "slide": "presentationml.slide", "notesSlide": "presentationml.notesSlide"}              # by the letters with which the name of a part begins

# (what it is, where it is): the parts that a part of an Office file leads to. Their ids are rId1, rId2 and so on.
Links = Sequence[tuple[str, str]]


def relations(links: Links) -> str:
    each = "".join(f'<Relationship Id="rId{n}" Type="{OFFICE}/{kind}" Target="{target}"{" TargetMode=" + chr(34) + "External" + chr(34) if ":" in target else ""}/>'
                   for n, (kind, target) in enumerate(links, 1))
    return f'{XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{each}</Relationships>'


def package(file: Path, main: str, kind: str, parts: dict[str, str | Iterable[bytes]], links: dict[str, Links]) -> Path:
    """An Office file. `main` is its first part, and `kind` says what that is. A long part can come in pieces."""
    file.parent.mkdir(parents=True, exist_ok=True)
    known = {main: f"{kind}.main", **{name: KINDS[re.match("[A-Za-z]+", Path(name).name)[0]] for name in parts if name != main}}
    types = "".join(f'<Override PartName="/{name}" ContentType="application/vnd.openxmlformats-officedocument.{each}+xml"/>' for name, each in known.items())
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("[Content_Types].xml", f'{XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     f'<Default Extension="xml" ContentType="application/xml"/>{types}</Types>')
        out.writestr("_rels/.rels", relations([("officeDocument", main)]))
        for owner, those in links.items():
            folder, _, name = owner.rpartition("/")
            out.writestr(f"{folder}/_rels/{name}.rels", relations(those))
        for name, content in parts.items():
            with out.open(name, "w") as part:
                for piece in [content.encode()] if isinstance(content, str) else content:
                    part.write(piece)
    return file


# Word

def run(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def para(*inner: str, about: str = "") -> str:
    """A paragraph. What isn't XML yet is ordinary text."""
    return f"<w:p>{about}{''.join(i if i.startswith('<') else run(i) for i in inner)}</w:p>"


def cell(*inner: str, about: str = "") -> str:
    return f"<w:tc><w:tcPr>{about}</w:tcPr>{''.join(i if i.startswith('<') else para(i) for i in inner)}</w:tc>"


def table(*rows: Iterable[str]) -> str:
    return "<w:tbl><w:tblPr/><w:tblGrid/>" + "".join(f"<w:tr>{''.join(row)}</w:tr>" for row in rows) + "</w:tbl>"


def word_xml(body: str) -> str:
    return f"{XML}<w:document {NAMES}><w:body>{body}</w:body></w:document>"


def word(file: Path, body: str, *, main: str = "word/document.xml", heads: Sequence[str] = (), feet: Sequence[str] = (), notes: Sequence[str] = (),
         comments: Sequence[tuple[str, str]] = (), pieces: Iterable[bytes] = ()) -> Path:
    """`heads`, `feet` and `notes` are the texts above and below the pages, and those of the footnotes, whose ids begin with 1. `comments` are author and text, with ids
    from 0 on. `pieces` take the place of all the XML around `body`."""
    parts: dict[str, str | Iterable[bytes]] = {}
    links, refer = [], ""
    for kind, texts, root in (("header", heads, "hdr"), ("footer", feet, "ftr")):
        for text, pages in zip(texts, ("default", "first", "even")):
            name = f"{kind}{len(links) + 1}.xml"
            links.append((kind, name))
            parts[f"word/{name}"] = f"{XML}<w:{root} {NAMES}>{para(text)}</w:{root}>"
            refer += f'<w:{kind}Reference w:type="{pages}" r:id="rId{len(links)}"/>'
    if notes:
        links.append(("footnotes", "footnotes.xml"))
        own = "".join(f'<w:footnote w:type="{kind}" w:id="{n}"><w:p><w:r><w:{kind}/></w:r></w:p></w:footnote>' for n, kind in ((-1, "separator"), (0, "continuationSeparator")))
        for n, text in enumerate(notes, 1):
            own += f'<w:footnote w:id="{n}">{para("<w:r><w:footnoteRef/></w:r>", " " + text)}</w:footnote>'
        parts["word/footnotes.xml"] = f"{XML}<w:footnotes {NAMES}>{own}</w:footnotes>"
    if comments:
        links.append(("comments", "comments.xml"))
        own = "".join(f'<w:comment w:id="{n}" w:author="{author}" w:date="2026-12-01T10:00:00Z" w:initials="X">{para("<w:r><w:annotationRef/></w:r>", text)}</w:comment>'
                      for n, (author, text) in enumerate(comments))
        parts["word/comments.xml"] = f"{XML}<w:comments {NAMES}>{own}</w:comments>"
    parts[main] = pieces or word_xml(f"{body}<w:sectPr>{refer}</w:sectPr>")
    return package(file, main, "wordprocessingml.document", parts, {main: links})


def strict(file: Path, new: Path) -> Path:
    """The same file as Word saves it as a "Strict Open XML Document": other names for the same things."""
    with zipfile.ZipFile(file) as old, zipfile.ZipFile(new, "w", zipfile.ZIP_DEFLATED) as out:
        for name in old.namelist():
            content = old.read(name).decode("utf-8")
            for here, there in ((WORD, f"{STRICT}/wordprocessingml/main"), (OFFICE, f"{STRICT}/officeDocument/relationships")):
                content = content.replace(here, there)
            out.writestr(name, content)
    return new


# PowerPoint

def slide(*shapes: str) -> str:
    """What isn't XML yet is the text of a box, with a line for each paragraph."""
    boxes = "".join(s if s.startswith("<") else f"<p:sp><p:nvSpPr/><p:spPr/><p:txBody><a:bodyPr/>{drawn(s)}</p:txBody></p:sp>" for s in shapes)
    return f"<p:cSld><p:spTree><p:nvGrpSpPr/><p:grpSpPr/>{boxes}</p:spTree></p:cSld>"


def drawn(text: str) -> str:
    return "".join(f'<a:p><a:r><a:rPr lang="en-GB"/><a:t>{line}</a:t></a:r></a:p>' for line in text.split("\n"))


def slide_table(*rows: Iterable[str]) -> str:
    inner = "".join(f"<a:tr h=\"1\">{''.join(f'<a:tc><a:txBody><a:bodyPr/>{drawn(c)}</a:txBody><a:tcPr/></a:tc>' for c in row)}</a:tr>" for row in rows)
    return f'<p:graphicFrame><p:nvGraphicFramePr/><a:graphic><a:graphicData uri="{WORD}"><a:tbl><a:tblPr/><a:tblGrid/>{inner}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>'


def powerpoint(file: Path, slides: Sequence[str], order: Sequence[int], notes: dict[int, str]) -> Path:
    """`slides` are ppt/slides/slide1.xml and so on, `order` is how they are shown, and `notes` belong to a file's number."""
    main, links = "ppt/presentation.xml", {}
    shown = "".join(f'<p:sldId id="{255 + n}" r:id="rId{n}"/>' for n in order)
    parts: dict[str, str | Iterable[bytes]] = {main: f"{XML}<p:presentation {NAMES}><p:sldIdLst>{shown}</p:sldIdLst></p:presentation>"}
    links[main] = [("slide", f"slides/slide{n}.xml") for n in range(1, len(slides) + 1)]
    for n, content in enumerate(slides, 1):
        parts[f"ppt/slides/slide{n}.xml"] = f"{XML}<p:sld {NAMES}>{content}</p:sld>"
        if n in notes:
            links[f"ppt/slides/slide{n}.xml"] = [("notesSlide", f"../notesSlides/notesSlide{n}.xml")]
            parts[f"ppt/notesSlides/notesSlide{n}.xml"] = f"{XML}<p:notes {NAMES}>{slide(notes[n])}</p:notes>"
    return package(file, main, "presentationml.presentation", parts, links)


# Excel

def with_size(book: bytes, size: str) -> bytes:
    """The workbook with another word about how large its first sheet is, or with none."""
    old, new = zipfile.ZipFile(BytesIO(book)), BytesIO()
    with zipfile.ZipFile(new, "w", zipfile.ZIP_DEFLATED) as out:
        for name in old.namelist():
            content = old.read(name)
            if name == "xl/worksheets/sheet1.xml":
                content, count = re.subn(rb'<dimension ref="[^"]*"\s*/>', f'<dimension ref="{size}"/>'.encode() if size else b"", content)
                assert count == 1
            out.writestr(name, content)
    return new.getvalue()


# PDF

def pdf(*pages: bytes | str, form: bytes = b"", letters: bytes = b"", added: Sequence[bytes] = (), on: Sequence[Sequence[int]] = ()) -> bytes:
    """One page for each: its content as it is, or a line of text. A page can draw `form` with "/F Do". `letters` says what a letter of the font stands for.
    `added` are fields, comments and what belongs to them, which can point at each other with @0, @1 and so on. `on` says for each page which of them lie on it."""
    first = 6                               # catalogue, pages, font, form and letters come before
    kids = " ".join(f"{first + 2 * n} 0 R" for n in range(len(pages)))
    more = first + 2 * len(pages)
    fields = b" ".join(b"@%d" % n for n, each in enumerate(added) if b"/T (" in each and b"/Parent" not in each and b"/Contents" not in each)
    objects = [b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [" + fields + b"] >> >>" if added else b"<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(), b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica %s>>" % (b"/ToUnicode 5 0 R " if letters else b""),
               packed(form, b"/Type /XObject /Subtype /Form /BBox [0 0 600 800] /Resources << /Font << /F1 3 0 R >> >> "),
               packed(b"/CIDInit /ProcSet findresource begin begincmap 1 begincodespacerange <00> <FF> endcodespacerange 1 beginbfchar " + letters + b" endbfchar endcmap end")]
    for n, page in enumerate(pages):
        content = page if isinstance(page, bytes) else f"BT /F1 12 Tf 50 700 Td ({page}) Tj ET".encode() if page else b""
        lie = " ".join(f"@{each}" for each in (on[n] if n < len(on) else ()))
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F1 3 0 R >> /XObject << /F 4 0 R >> >> /Annots [{lie}] "
                       f"/Contents {first + 2 * n + 1} 0 R >>".encode())
        objects.append(packed(content))
    objects = [each if b"stream" in each else re.sub(rb"@(\d+)", lambda m: b"%d 0 R" % (more + int(m[1])), each) for each in [*objects, *added]]
    out, places = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    lines = b"".join(b"%010d 00000 n \n" % place for place in places)
    return out + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + lines + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, len(out))


def packed(content: bytes, about: bytes = b"") -> bytes:
    small = zlib.compress(content, 9)
    return b"<< " + about + b"/Length %d /Filter /FlateDecode >>\nstream\n" % len(small) + small + b"\nendstream"


# Pictures of one colour. However many points they have, the file is small, and nothing large is ever made here.

def jpeg(width: int, height: int) -> bytes:
    """Grey, as cameras write it, with a byte for every 64 points."""
    out = BytesIO()
    Image.new("RGB", (16, 16), (128, 128, 128)).save(out, "JPEG", subsampling=2)
    whole, square = out.getvalue(), b"\x28\xa2\x8a\x00"         # four of light and two of colour, all of them "as before" and "nothing else"
    assert whole.endswith(square + b"\xff\xd9")
    size = whole.index(b"\xff\xc0") + 5
    head = whole[:size] + height.to_bytes(2, "big") + width.to_bytes(2, "big") + whole[size + 4:-6]
    return head + square * (-(-width // 16) * -(-height // 16)) + b"\xff\xd9"


def png(width: int, height: int) -> bytes:
    """Transparent, with four bytes for each point when it is unpacked."""
    def part(kind: bytes, content: bytes) -> bytes:
        return len(content).to_bytes(4, "big") + kind + content + zlib.crc32(kind + content).to_bytes(4, "big")

    zeros = height * (1 + 4 * width)
    pack = zlib.compressobj(9, zlib.DEFLATED, -15)
    megabyte = pack.compress(bytes(1 << 20)) + pack.flush(zlib.Z_FULL_FLUSH)            # after this it knows nothing of what came before, so it can stand there again
    data = b"\x78\xda" + megabyte * (zeros >> 20) + deflated(bytes(zeros % (1 << 20)), 0) + (zeros % 65521 << 16 | 1).to_bytes(4, "big")
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\x08\x06\0\0\0") + part(b"IDAT", data) + part(b"IEND", b"")


def webp(width: int, height: int) -> bytes:
    """Red. Its five alphabets have one letter each, so no point needs a single bit, and the whole file has 32 bytes."""
    bits = count = 0
    alphabet = ((1, 1), (0, 1), (1, 1))                                                 # a simple one, with one letter, of 8 bits
    for value, length in ((0x2F, 8), (width - 1, 14), (height - 1, 14), (0, 1), (0, 3), (0, 3), *(b for letter in (0, 255, 0, 255) for b in (*alphabet, (letter, 8))),
                          (1, 1), (0, 1), (0, 1), (0, 1)):
        bits |= value << count
        count += length
    data = bits.to_bytes((count + 7) // 8, "little")
    chunk = b"VP8L" + len(data).to_bytes(4, "little") + data + b"\0" * (len(data) % 2)
    return b"RIFF" + (4 + len(chunk)).to_bytes(4, "little") + b"WEBP" + chunk


def gif(width: int, height: int) -> bytes:
    size = width.to_bytes(2, "little") + height.to_bytes(2, "little")
    return b"GIF89a" + size + b"\x80\0\0" + bytes(3) + b"\xff\0\0" + b"," + bytes(4) + size + b"\0" + b"\x02\x02\x4c\x01\0;"


# Files that say something else than they hold

def much(gigabytes: float) -> bytes:
    """So many gigabytes of blanks as bzip2 packs them, in some 40 bytes for every 46 MB. It is put together from one block, so nothing large is ever made here."""
    block = (899_981 // 5 - 10) * 255                           # nearly what fits into one block: 255 equal bytes become 5
    whole = bz2.compress(b" " * block, 9)
    bits = bin(int.from_bytes(b"\1" + whole, "big"))[3:]        # as digits, because blocks don't end where a byte does
    end = bits.rindex(f"{0x177245385090:048b}")
    one, check = bits[32:end], int(bits[80:112], 2)
    times, total = round(gigabytes * 1024**3 / block), 0
    for _ in range(times):
        total = ((total << 1 | total >> 31) & 0xFFFFFFFF) ^ check
    all_bits = bits[:32] + one * times + f"{0x177245385090:048b}{total:032b}"
    all_bits += "0" * (-len(all_bits) % 8)
    return int(all_bits, 2).to_bytes(len(all_bits) // 8, "big")


def lying(file: Path, content: bytes, method: int, words: str) -> Path:
    """A Word file whose text is `content`, already packed by `method`. Its directory says that this is only as long as a file with `words` would be."""
    said = word_xml(para(words)).encode()
    word(file, "")
    with zipfile.ZipFile(file) as old:
        others = {name: old.read(name) for name in old.namelist() if name != "word/document.xml"}
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as out:
        for name, other in others.items():
            out.writestr(name, other)
        out.writestr("word/document.xml", content, zipfile.ZIP_STORED)
        info = out.getinfo("word/document.xml")
        info.compress_type, info.file_size, info.CRC = method, len(said), zlib.crc32(said)
    return file


def deflated(beginning: bytes, megabytes: int) -> bytes:
    """Some bytes, and so many megabytes of blanks after them."""
    pack = zlib.compressobj(9, zlib.DEFLATED, -15)
    return b"".join([pack.compress(beginning), *(pack.compress(b" " * 1024 * 1024) for _ in range(megabytes)), pack.flush()])
