"""Hindi in the window (check K17 and section 9 of docs/FEATURE-2-HINDI.md): no sign above or below a line is cut off, every letter has a font, and the words of the voice panel."""
from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from PIL import Image, ImageChops

from devtools import HeadlessEdge, Page
from fake_elevenlabs import FakeElevenLabs
from page_tools import SIZES, LivePage, card, new_page, send, settle, show, state
from talking import CHOSEN, Talker
from test_page import LAYOUT
from test_page_use import page, shown, text_of                                                                           # noqa: F401

pytestmark = pytest.mark.window

# Marks above and below the letters, as many as real words have, and the stacks that need the most room.
TALL = "र्कीं ऊँ ट्ठ्रू हुँकार ढूँढ़ूँगा कृपया हस्ताक्षर शृंखला ॐ"
FILE = "किराये_का_समझौता_जिस_पर_हस्ताक्षर_ज़रूरी_हैं_और_जिसका_नाम_बहुत_लंबा_है_कृपया_ध्यान_दें.pdf"
ANSWER = f"""{TALL}। आपके Downloads फ़ोल्डर में 3 PDF files हैं।

## ऊँची {TALL}
- **बिजली का बिल {TALL}** – `बिजली_{TALL}.pdf`, 1.2 MB
- ट्रेन का टिकट: कानपुर → दिल्ली, 6:15 बजे {FILE}

| फ़ाइल {TALL} | आकार |
|---|---|
| बिल {TALL} | 1.2 MB |

```python
print("नमस्ते, दुनिया!")  # {TALL}
```
Agar chahiye toh main inhe ek naye folder mein rakh sakta hoon. {TALL}"""
PANEL = {"type": "voice_panel", "open": True, "has_key": True, "hindi": True, "message": f"ElevenLabs says: {TALL}", "kind": "error", "chosen": "a",
         "voices": [{"id": "a", "name": f"अनन्या {TALL}", "about": "female, indian, soft, Hindi"}, {"id": "b", "name": "Arthur", "about": f"male, {TALL}"}]}
FIRST = "ElevenLabs can give Jarvis a more natural voice. That needs a key from your ElevenLabs account. Without one, Jarvis keeps its built-in voice."
AND_HINDI = ", and with it Jarvis also understands and speaks Hindi, Punjabi, Korean, German and many other languages"


def talk() -> list[dict[str, Any]]:
    """Devanagari wherever something of the owner's, of Claude's or of a file can stand."""
    return [
        {"type": "mic", "state": "on"}, {"type": "voice", "on": True}, {"type": "can_stop", "on": True}, {"type": "voice_used", "text": "Voice: अनन्या र्कीं ट्ठ्रू", "can_open": True},
        {"type": "status", "time": "14:32", "battery": "82%, charging", "cpu": "12%", "memory": "6.1 of 7.7 GB", "cost": "under $0.01"},
        {"type": "notice", "id": "skill", "text": f"The skill {TALL} is damaged.", "action": "", "action_label": "", "link": ""},
        {"type": "reminder", "id": "r1", "text": f"{TALL}: कल सुबह दूध लाना है और बिजली का बिल भरना है।"},
        {"type": "user", "text": f"मेरे डाउनलोड्स में कौन-कौन सी PDF हैं? {TALL}", "spoken": True, "time": "14:31"},
        {"type": "reply_open", "time": "14:31"}, {"type": "reply_note", "text": f"पहले Downloads फ़ोल्डर देखता हूँ। {TALL}"}, {"type": "reply_text", "text": ANSWER},
        {"type": "sources", "items": [{"title": f"रेल समय-सारणी {TALL}", "url": "https://trains.example/", "host": "trains.example"}]}, {"type": "reply_close", "note": ""},
        {"type": "user", "text": FILE, "spoken": False, "time": "14:33"},
        *[{"type": "step", "id": f"s{n}", "label": label, "detail": detail, "status": status, "seconds": 1.2} for n, (label, detail, status) in enumerate([
            ("Finding files", f"{FILE} {TALL}", "done"), ("Setting a reminder", f"{TALL} – कल 08:00", "failed"), ("Opening a file", TALL, "running")])],
        {"type": "agents", "skill": TALL, "round": 1, "agents": [{"name": name, "state": "idle", "note": TALL} for name in ("Architect", "Coder", "Tester", "Executor")]},
        {"type": "next", "text": f"और फिर बताना कि सबसे बड़ी फ़ाइल कौन सी है। {TALL}"},
    ]


def a_card() -> dict[str, Any]:
    return card(title=f"Move {TALL}?", rows=[["Purpose", f"बड़ी फ़ाइलें ढूँढता है। {TALL}"], ["File", FILE]],
                blocks=[{"label": "Script", "kind": "code", "text": f'Get-ChildItem "C:\\Users\\Ann\\{TALL}" |\n  Sort-Object Length   # {TALL}'},
                        {"label": "Plan", "kind": "text", "text": f"{TALL}\n{TALL}"}, {"label": "What changed", "kind": "diff", "text": f"skill.py\n-{TALL}\n+{TALL}"}])


SCENES: dict[str, list[dict[str, Any]]] = {"conversation": [*talk(), state("idle")], "card": [*talk(), state("approval"), a_card()], "voice panel": [*talk(), state("idle"), PANEL]}

# Where the ink of every line of Devanagari begins and ends, and which box around it ends before that.
INK = r"""(() => {
  const bad = [], canvas = document.createElement("canvas").getContext("2d");
  let looked = 0;
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const node = texts.currentNode, e = node.parentElement;
    if (!/[\u0900-\u097F]/.test(node.data) || !e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) continue;
    const s = getComputedStyle(e);
    canvas.font = `${s.fontStyle} ${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
    const own = canvas.measureText("x"), ink = canvas.measureText(node.data.replace(/\s+/g, " "));
    const range = document.createRange(); range.selectNodeContents(node);
    for (const box of range.getClientRects()) {
      if (!box.width) continue;
      looked++;
      const line = box.top + Math.round(own.fontBoundingBoxAscent), top = line - ink.actualBoundingBoxAscent, bottom = line + ink.actualBoundingBoxDescent;
      let [high, low] = [top, bottom];
      for (let p = e; p !== document.body; p = p.parentElement) {
        const c = getComputedStyle(p);
        if (c.overflowX === "visible" && c.overflowY === "visible") continue;
        const scrolls = /auto|scroll/.test(c.overflowY), from = p.getBoundingClientRect().top + p.clientTop - (scrolls ? p.scrollTop : 0);
        const to = from + (scrolls ? p.scrollHeight : p.clientHeight);
        if (high < from - 0.5 || low > to + 0.5) bad.push(`${p.id || p.className || p.tagName}: "${node.data.trim().slice(0, 20)}" from ${(high - from).toFixed(1)} to ${(low - from).toFixed(1)} of ${(to - from).toFixed(1)}`);
        if (!scrolls) continue;
        // Of a text that scrolls, only the part that is in sight can be cut off by what stands around it.
        const seen = p.getBoundingClientRect();
        [high, low] = [Math.max(high, seen.top), Math.min(low, seen.bottom)];
        if (high >= low) break;
      }
    }
  }
  return {bad: [...new Set(bad)], looked};
})()"""


@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("name", SCENES)
def test_k17_nothing_is_cut_off(edge: HeadlessEdge, tmp_path: Path, size: str, name: str) -> None:
    page = new_page(edge, size)                                                                                          # noqa: F811
    show(page, tmp_path)
    send(page, *SCENES[name])
    settle(page, 0.4)
    layout, ink, errors = page.run(LAYOUT), page.run(INK), page.errors()
    page.close()
    assert (layout, ink["bad"], errors) == ([], [], []) and ink["looked"] > (15 if size == "small" else 25), "a small window has no room for the steps"


def test_k17_the_check_itself_sees_what_is_cut_off(page: Page) -> None:                                                  # noqa: F811
    send(page, *SCENES["conversation"])
    page.run('document.getElementById("next").style.lineHeight = "9px"')
    settle(page)
    assert [line for line in page.run(INK)["bad"] if line.startswith("next")] != []


@pytest.mark.parametrize("which, words", [("next", "र्कीं ऊँ ट्ठ्रू हुँकार"), ("voice-name", "र्कीं ऊँ ट्ठ्रू हुँ")])
def test_k17_the_two_boxes_that_hide_something(page: Page, tmp_path: Path, which: str, words: str) -> None:              # noqa: F811
    """Both end in "…" when their words are too long. For that they hide what stands outside of them. With words that are short enough, the picture must be the same without that.
    What lies behind moves all the time, so it is hidden here, and the colour may change by a shade that nobody can see."""
    send(page, {"type": "voice_used", "text": f"Voice: {words}", "can_open": True} if which == "voice-name" else {"type": "next", "text": words}, state("idle"))
    page.run('document.head.append(Object.assign(document.createElement("style"), {textContent: "* { animation: none !important; transition: none !important } canvas { visibility: hidden !important }"}))')
    pictures = []
    for overflow in ("hidden", "visible"):
        page.run("(id, how) => { document.getElementById(id).style.overflow = how; }", which, overflow)
        settle(page, 0.3)
        page.screenshot(tmp_path / f"{overflow}.png")
        pictures.append(Image.open(tmp_path / f"{overflow}.png").convert("RGB"))
    left, top, right, bottom, cut = page.run("""id => { const e = document.getElementById(id), r = e.getBoundingClientRect();
      return [r.left - 12, r.top - 12, r.right + 12, r.bottom + 12, e.scrollWidth > e.clientWidth]; }""", which)
    area = (max(0, round(left)), round(top), round(right), min(pictures[0].height, round(bottom)))
    seen = ImageChops.difference(pictures[0].crop(area), pictures[1].crop(area)).point(lambda shade: shade if shade > 2 else 0)
    assert not cut and seen.getbbox() is None


def test_k17_every_letter_has_a_font(page: Page) -> None:                                                                # noqa: F811
    """A letter that no font of the list has would be drawn as an empty box, or with a font that is taller than the line."""
    fonts: dict[str, set[str]] = {}
    for name, scene in SCENES.items():
        send(page, *scene)
        settle(page, 0.2)
        page.call("DOM.enable")
        page.call("CSS.enable")
        root = page.call("DOM.getDocument", depth=0)["root"]["nodeId"]
        page.run("""for (const e of document.querySelectorAll("body *"))
          e.toggleAttribute("data-hindi", [...e.childNodes].some(n => n.nodeType === 3 && /[\\u0900-\\u097F]/.test(n.data)) && e.checkVisibility())""")
        for node in page.call("DOM.querySelectorAll", nodeId=root, selector="[data-hindi]")["nodeIds"]:
            fonts.setdefault(name, set()).update(font["familyName"] for font in page.call("CSS.getPlatformFontsForNode", nodeId=node)["fonts"] if font["glyphCount"])
    assert fonts.keys() == SCENES.keys()
    for name, found in fonts.items():
        assert "Nirmala UI" in found and found <= {"Nirmala UI", "Nirmala UI Semilight", "Segoe UI", "Segoe UI Semibold", "Segoe UI Symbol", "Rajdhani", "Cascadia Mono", "Consolas"}, (name, found)


def test_k17_hindi_in_the_input(page: Page) -> None:                                                                     # noqa: F811
    send(page, state("idle"))
    page.click("#input")
    one = page.run('document.getElementById("input").getBoundingClientRect().height')
    first = "र्कीं ऊँ ट्ठ्रू हुँकार"
    page.type(first)
    settle(page)
    measure = '(e => [e.getBoundingClientRect().height, e.clientHeight, e.scrollHeight])(document.getElementById("input"))'
    height, inner, all_of_it = page.run(measure)
    assert height == one and all_of_it <= inner, "one line stays as high as it is, and nothing has to be scrolled"
    page.type(TALL.removeprefix(first))
    settle(page)
    height, inner, all_of_it = page.run(measure)
    assert height > one and all_of_it <= inner, "more words make it grow"
    page.key("Enter")
    page.wait("window.taken.some(t => t.name === 'send_text')")
    assert [t["given"][0] for t in page.run("window.taken") if t["name"] == "send_text"] == [TALL], "not one sign is lost"


def test_k17_the_words_stay_as_they_were_written(page: Page) -> None:                                                    # noqa: F811
    """Shown as text: nothing is put together differently, taken away or run as a part of the page."""
    words = f"<b>ज़्यादा</b> {TALL} क़लम, क़लम, ‍र्‍या"                                                                        # two spellings of the same letter, and joiners
    send(page, {"type": "user", "text": words, "spoken": False, "time": "14:31"}, {"type": "reminder", "id": "r1", "text": words},
         {"type": "step", "id": "s1", "label": "Finding files", "detail": words, "status": "done", "seconds": 1.2}, state("idle"))
    assert page.run("words => ['log', 'notices', 'steps'].map(id => document.getElementById(id).textContent.includes(words))", words) == [True] * 3
    assert page.run("document.querySelectorAll('#log b, #notices b, #steps b').length") == 0


# ---------------------------------------------------------------------------------------------------------------------
# Section 9: the words of the voice panel
# ---------------------------------------------------------------------------------------------------------------------

def test_the_first_sentence_of_the_panel(page: Page) -> None:                                                            # noqa: F811
    for hindi, sentence in ((True, FIRST.replace("voice.", f"voice{AND_HINDI}.", 1)), (False, FIRST)):
        send(page, PANEL | {"has_key": False, "voices": [], "message": "", "kind": "info", "hindi": hindi})
        assert text_of(page, "#voice-form p") == sentence
        assert shown(page, "#voice-hindi") is hindi


@pytest.fixture
def live(edge: HeadlessEdge, talker: Callable[..., Talker], tmp_path: Path) -> Iterator[Callable[..., LivePage]]:
    made: list[LivePage] = []

    def make(**options: Any) -> LivePage:
        made.append(LivePage(new_page(edge), talker(start=False, **options), tmp_path))
        return made[-1]

    yield make
    errors = []
    for each in made:
        errors += each.page.errors()
        each.close()
        each.page.close()
    assert errors == []


@pytest.mark.parametrize("languages", ["both", "hi", "en"])
def test_k18_the_panel_follows_the_setting(live: Callable[..., LivePage], eleven: FakeElevenLabs, languages: str) -> None:
    """With only English chosen, everything stays as it was in feature 1."""
    p = live(voice_key=None, settings=CHOSEN | {"language": languages})
    page, j = p.page, p.jarvis                                                                                           # noqa: F811
    page.wait('document.body.dataset.state === "idle"', seconds=60)
    page.click("#voice-name")
    page.wait('document.getElementById("voice-panel").checkVisibility()')
    assert text_of(page, "#voice-form p") == (FIRST if languages == "en" else FIRST.replace("voice.", f"voice{AND_HINDI}.", 1))
    page.key("Escape")
    page.wait('!document.getElementById("voice-panel").checkVisibility()')
    # Hindi through the whole app and back: what is typed, what Claude gets, and what is shown.
    page.click("#input")
    page.type(f"say {TALL}")
    page.key("Enter")
    page.wait("words => [...document.querySelectorAll('#log *')].filter(e => !e.children.length && e.textContent.includes(words)).length >= 2", TALL, seconds=30)
    assert TALL in json.dumps(j.bodies[-1]["messages"][-1], ensure_ascii=False) and eleven.requests == []


def test_the_owner_chooses_a_language_in_the_window(live: Callable[..., LivePage], eleven: FakeElevenLabs) -> None:
    p = live(settings=CHOSEN | {"language": "auto"})
    page, j = p.page, p.jarvis                                                                                           # noqa: F811
    page.wait('document.body.dataset.state === "idle"', seconds=60)
    page.click("#voice-name")
    page.wait('document.getElementById("voice-language").checkVisibility() && document.getElementById("voice-language").options.length > 40', seconds=30)
    names = page.run('[...document.getElementById("voice-language").options].map(row => row.textContent)')
    assert page.run('document.getElementById("voice-language").value') == "auto" and names[0].startswith("Any language")
    assert page.run('[...document.querySelectorAll("#voice-language optgroup")].map(group => group.label)') == ["India", "World"]
    assert {"Punjabi – ਪੰਜਾਬੀ", "Haryanvi – हरियाणवी", "Korean – 한국어", "German – Deutsch", "Japanese – 日本語"} <= set(names)
    page.run('(() => { const list = document.getElementById("voice-language"); list.value = "ko"; list.dispatchEvent(new Event("change")); })()')
    page.wait('document.getElementById("voice-status").textContent.includes("Korean")', seconds=30)
    j.events.wait(lambda: json.loads(j.app._paths.settings_file.read_text(encoding="utf-8"))["language"] == "ko", 5, "the choice in the file")
    assert page.run('document.getElementById("voice-language").value') == "ko"
