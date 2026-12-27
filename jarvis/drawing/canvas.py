"""Turns a page that Claude has written into a picture or a PDF, in the hidden Edge. The page can't run anything, and
gets nothing from elsewhere: not from the web, and not from this PC."""

from __future__ import annotations

import base64
import math
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from jarvis.drawing.sizes import Size
    from jarvis.sites.edge import Browser

# How large Claude sees it: so many points, but at most twice as large as the page.
POINTS_TO_SEE = 2_000_000
QUALITY_TO_SEE, QUALITY = 82, 93
SECONDS = 90.0
MOST_TOLD = 12

# A typeface is only loaded once the page has been laid out with it.
ALL_THERE = """(async () => {
  document.documentElement.getBoundingClientRect();
  await document.fonts.ready;
  await Promise.all([...document.images].map((picture) => picture.decode().catch(() => {})));
  return true;
})()"""

# Finds words that stick out of the page or of their box, lie on others or are too small to read. The box of a line is
# higher than its letters, so a part above and below doesn't count.
MEASURE = r"""(width, height, smallest) => {
  const told = [], lines = [];
  const name = (text) => `"${text.length > 40 ? `${text.slice(0, 39)}…` : text}"`;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode() && lines.length < 500) {
    const node = walker.currentNode, owner = node.parentElement, text = node.data.replace(/\s+/g, " ").trim();
    if (!text || owner.closest("style, title, desc, defs, metadata, script, template")) continue;
    if (!owner.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const boxes = [...range.getClientRects()].filter((box) => box.width > 1 && box.height > 1).map((box) => ({
      left: box.left, right: box.right, top: box.top + box.height * 0.2, bottom: box.bottom - box.height * 0.18,
    }));
    if (!boxes.length) continue;
    const edges = [["left", 0], ["top", 0], ["right", width], ["bottom", height]];
    const over = (side, edge, by) => Math.round(Math.max(...boxes.map(
      (box) => side === "left" || side === "top" ? edge - box[side] : box[side] - edge)) - by);
    const out = edges.map(([side, edge]) => [side, over(side, edge, 1)]).filter(([, by]) => by > 0);
    for (const [side, by] of out) told.push(`${name(text)} sticks out of the page by ${by} pixels (${side}).`);
    for (let one = owner; !out.length && one && one !== document.body; one = one.parentElement) {
      const style = getComputedStyle(one);
      if (style.overflowX === "visible" && style.overflowY === "visible") continue;
      const own = one.getBoundingClientRect();
      const cut = edges.map(([side]) => over(side, own[side], 1)).some((by) => by > 0);
      if (cut) { told.push(`${name(text)} is cut off by the box it stands in.`); break; }
    }
    const matrix = owner instanceof SVGElement && owner.getScreenCTM ? owner.getScreenCTM() : null;
    const scale = matrix ? Math.hypot(matrix.b, matrix.d) : 1;
    const size = Math.round(parseFloat(getComputedStyle(owner).fontSize) * scale * 10) / 10;
    if (size < smallest) told.push(`${name(text)} is ${size} pixels high. Below ${smallest} it can't be read.`);
    for (const box of boxes) lines.push({ box, text, node });
  }
  const seen = new Set();
  lines.forEach((one, at) => {
    for (const other of lines.slice(at + 1)) {
      if (one.node === other.node || one.text === other.text) continue;
      const across = Math.min(one.box.right, other.box.right) - Math.max(one.box.left, other.box.left);
      const down = Math.min(one.box.bottom, other.box.bottom) - Math.max(one.box.top, other.box.top);
      const area = (box) => (box.right - box.left) * (box.bottom - box.top);
      if (across < 2 || down < 2 || across * down < 0.1 * Math.min(area(one.box), area(other.box))) continue;
      const pair = `${name(one.text)} and ${name(other.text)} lie on top of each other.`;
      if (!seen.has(pair)) { seen.add(pair); told.push(pair); }
    }
  });
  return told;
}"""


class Canvas:
    """The hidden browser with one page in it, which is as large as the drawing."""

    def __init__(self, browser: Browser, size: Size) -> None:
        self._browser = browser
        self._size = size
        browser.call("Emulation.setScriptExecutionDisabled", value=True)
        # The page itself says that nothing may be loaded, and without a network nothing could be. Blocking addresses as
        # well would take away the typefaces and pictures that are inside the page.
        browser.call(
            "Network.emulateNetworkConditions", offline=True, latency=0, downloadThroughput=0, uploadThroughput=0
        )
        # Where Windows is dark, Edge would be, too.
        light = {"name": "prefers-color-scheme", "value": "light"}
        browser.call("Emulation.setEmulatedMedia", features=[light])
        self._frame = browser.call("Page.getFrameTree")["frameTree"]["frame"]["id"]

    def show(self, page: str) -> list[str]:
        """Shows a page, and tells what is wrong with its words, a sentence for each."""
        size = self._size
        self._scale(1)
        self._browser.call("Page.setDocumentContent", SECONDS, frameId=self._frame, html=page)
        self._browser.run(ALL_THERE, seconds=SECONDS)
        told: list[str] = self._browser.run(MEASURE, size.width, size.height, size.smallest)
        return told[:MOST_TOLD]

    def look(self) -> bytes:
        """What Claude gets to see of it, as a JPEG. What one can look through is white there."""
        points = self._size.width * self._size.height
        self._put_behind(255, 1)
        return self._picture(min(2.0, math.sqrt(POINTS_TO_SEE / points)), "jpeg", quality=QUALITY_TO_SEE)

    def save(self, ending: str) -> bytes:
        """The finished drawing as a .png, .jpg or .pdf."""
        self._put_behind(255, 1)
        if ending == ".pdf":
            return self._paper()
        if ending != ".png":
            return self._picture(self._size.factor, "jpeg", quality=QUALITY)
        if self._size.is_clear:
            self._put_behind(0, 0)
        return self._picture(self._size.factor, "png")

    def _put_behind(self, shade: int, opacity: float) -> None:
        """What one sees where the page has nothing."""
        colour = {"r": shade, "g": shade, "b": shade, "a": opacity}
        self._browser.call("Emulation.setDefaultBackgroundColorOverride", color=colour)

    def _scale(self, factor: float) -> None:
        self._browser.call(
            "Emulation.setDeviceMetricsOverride",
            width=self._size.width, height=self._size.height, deviceScaleFactor=factor, mobile=False,
        )

    def _picture(self, factor: float, form: str, **more: Any) -> bytes:
        size = self._size
        self._scale(factor)
        # A size of the owner's own may end in the middle of a pixel of the page.
        clip = {"x": 0, "y": 0, "width": size.across / size.factor, "height": size.down / size.factor, "scale": 1}
        answer = self._browser.call("Page.captureScreenshot", SECONDS, format=form, clip=clip, **more)
        return base64.b64decode(answer["data"])

    def _paper(self) -> bytes:
        width, height = self._size.paper
        answer = self._browser.call(
            "Page.printToPDF", SECONDS,
            paperWidth=width, paperHeight=height, scale=min(2.0, max(0.1, width * 96 / self._size.width)),
            marginTop=0, marginBottom=0, marginLeft=0, marginRight=0, printBackground=True, pageRanges="1",
        )
        return base64.b64decode(answer["data"])
