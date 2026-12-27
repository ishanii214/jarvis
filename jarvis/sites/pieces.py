"""What a writer has written: taken apart while it comes in, and put right where one mistake would harm the others."""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser

KINDS = ("css", "html", "js")
MARK = re.compile(r"^[ \t]*@@@[ \t]*(css|html|js|end)[ \t]*$", re.MULTILINE)
FENCE = re.compile(r"^[ \t]*```[a-z]*[ \t]*\n?", re.MULTILINE)
HALF_MARK = re.compile(r"\n[ \t]*@{1,3}[^\n]*$")

VOID = frozenset("area base br col embed hr img input link meta source track wbr".split())
# These end by themselves when the next one begins.
OPTIONAL = frozenset("li p dt dd option tr td th thead tbody tfoot".split())
# In a drawing, an element may close itself.
IN_DRAWING = frozenset("path circle rect line polyline polygon ellipse use stop image animate animatetransform".split())


@dataclass(frozen=True)
class Piece:
    """The code of one part. is_whole: the writer has said that it is finished."""

    css: str = ""
    html: str = ""
    js: str = ""
    is_whole: bool = False

    @property
    def is_empty(self) -> bool:
        return not (self.css or self.html or self.js)

    def sound(self) -> Piece:
        """Without loose ends that would reach into the parts after it."""
        return Piece(closed_css(self.css), closed_html(self.html), self.js.strip(), self.is_whole)


def read_piece(text: str, is_whole: bool = True) -> Piece:
    """Reads an answer, also half of one."""
    if not is_whole:
        text = HALF_MARK.sub("", text)
    marks = list(MARK.finditer(text))
    found = dict.fromkeys(KINDS, "")
    for index, mark in enumerate(marks):
        if mark[1] in found:
            until = marks[index + 1].start() if index + 1 < len(marks) else len(text)
            found[mark[1]] += _without_fences(text[mark.end() : until])
    return Piece(**found, is_whole=bool(marks) and marks[-1][1] == "end")


def _without_fences(text: str) -> str:
    return FENCE.sub("", text).strip()


def closed_css(css: str) -> str:
    """Closes blocks that are still open, and leaves out what closes more than was opened."""
    depth, kept, start = 0, [], 0
    for token in re.finditer(r"/\*.*?(?:\*/|$)|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|[{}]", css, re.DOTALL):
        if token[0].startswith("/*") and not token[0].endswith("*/"):
            css = css[: token.start()]
            break
        if token[0] == "{":
            depth += 1
        elif token[0] == "}" and depth:
            depth -= 1
        elif token[0] == "}":
            kept.append(css[start : token.start()])
            start = token.end()
    return ("".join([*kept, css[start:]]).rstrip() + "\n}" * depth).strip()


@dataclass(frozen=True)
class Outer:
    """An element that isn't inside of another one. start and end are its tags."""

    tag: str
    start: str
    inside: str
    end: str

    @property
    def whole(self) -> str:
        return f"{self.start}{self.inside}{self.end}"


class _Tags(HTMLParser):
    """Follows which elements are open. stray: where something is closed that isn't open. outer: the elements that
    aren't inside of others."""

    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=False)
        self.open: list[str] = []
        self.stray: list[tuple[int, int]] = []
        self.outer: list[Outer] = []
        self._html = html
        self._begin = (0, 0)
        self._starts = [0]
        for line in html.split("\n"):
            self._starts.append(self._starts[-1] + len(line) + 1)
        self.feed(html)
        self.close()

    def _at(self) -> int:
        line, column = self.getpos()
        return self._starts[line - 1] + column

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        text = self.get_starttag_text() or ""
        if tag in VOID or (tag in IN_DRAWING and text.endswith("/>")):
            if not self.open:
                self.outer.append(Outer(tag, text, "", ""))
            return
        if tag in OPTIONAL and self.open and self.open[-1] == tag:
            self.open.pop()
        if not self.open:
            self._begin = (self._at(), self._at() + len(text))
        self.open.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # Outside of drawings, a browser takes <div/> for <div>.
        if "svg" not in self.open and tag not in VOID and tag != "svg":
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.open:
            while self.open.pop() != tag:
                pass
            if not self.open:
                start, inside = self._begin
                end = self._html.find(">", self._at()) + 1
                html = self._html
                self.outer.append(Outer(tag, html[start:inside], html[inside : self._at()], html[self._at() : end]))
        elif tag not in VOID:
            self.stray.append((self._at(), self._at() + len(tag) + 3))


def outer_elements(html: str) -> list[Outer]:
    """The elements of sound HTML that aren't inside of others."""
    return _Tags(html).outer


def closed_html(html: str) -> str:
    """Closes elements that are still open, and leaves out ends of elements that were never opened."""
    if html.rfind("<") > html.rfind(">"):
        html = html[: html.rfind("<")]
    tags = _Tags(html)
    for start, end in reversed(tags.stray):
        if html[end - 1 : end] == ">":
            html = html[:start] + html[end:]
    ends = "".join(f"</{tag}>" for tag in reversed(tags.open) if tag not in OPTIONAL)
    return (html.rstrip() + ends).strip()
