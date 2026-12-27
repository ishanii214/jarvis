"""What is left of section 12: skills in a conversation (B12), reminders and a planned shutdown in the running app (G1, G3), the README (G6), forbidden words (G7)
and who imports what."""
from __future__ import annotations

import ast
import json
import re
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from helpers import PROGRAM, wait_until
from running import Jarvis, results_in

CODE = PROGRAM / "jarvis"


# ---------------------------------------------------------------------------------------------------------------------
# B12
# ---------------------------------------------------------------------------------------------------------------------

def test_b12_a_new_skill_in_the_same_conversation(jarvis: Callable[..., Jarvis]) -> None:
    j = jarvis()
    j.answer = "yes"
    turn = j.ask('call build_skill {"request": "Count words, please. build:ok"}', seconds=60)
    assert [status for _, status in turn.steps] == ["done"] and len(turn.of("card")) == 1 and turn.of("agents")
    ((text, bad),) = results_in(j.bodies[-1])
    assert not bad and text.startswith("The skill count_words was built, tested, run once and saved.")
    turn = j.ask('call run_skill {"name": "count_words", "inputs": [{"name": "text", "value": "one two three four"}]}', seconds=60)
    ((text, bad),) = results_in(j.bodies[-1])
    assert not bad and "4 words" in text and len(turn.of("card")) == 1
    own = [b for b in j.bodies if "output_config" in b and "format" not in b["output_config"]]
    assert len(own) == 4 and all(b["tools"] == own[0]["tools"] and b["system"] == own[0]["system"] for b in own)
    j.app.new_conversation()
    j.ask("say again")
    assert "- count_words(text: string): Counts the words in a text." in j.bodies[-1]["system"][0]["text"]


# ---------------------------------------------------------------------------------------------------------------------
# G1 in the running app
# ---------------------------------------------------------------------------------------------------------------------

def reminders_file(folder: Path, due: datetime) -> None:
    data = folder / "root" / "data"
    data.mkdir(parents=True)
    (data / "reminders.json").write_text(json.dumps({"format": 1, "next": 2, "fired": [], "reminders": [
        {"id": "r1", "text": "call the bank", "due": due.strftime("%Y-%m-%dT%H:%M"), "repeat": "none", "created": "2026-12-01T10:00"}]}))


@pytest.mark.parametrize("ago, words", [
    (timedelta(0), ""), (timedelta(minutes=5), "{0:%H:%M}"), (timedelta(days=1), "yesterday at {0:%H:%M}"), (timedelta(days=2), "{0:%A} at {0:%H:%M}"),
    (timedelta(days=6), "{0:%A} at {0:%H:%M}"), (timedelta(days=7), "{0.day} {0:%B} at {0:%H:%M}"), (timedelta(days=40), "{0.day} {0:%B} at {0:%H:%M}")])
def test_g01_a_reminder_from_before_the_start(jarvis: Callable[..., Jarvis], tmp_path: Path, ago: timedelta, words: str) -> None:
    now = datetime.now()
    if timedelta(0) < ago < timedelta(days=1) and now.date() != (now - ago).date():
        pytest.skip("just after midnight, five minutes ago was yesterday")
    due = now - ago
    reminders_file(tmp_path / "one", due)
    line = f"While I was away you had a reminder for {words.format(due)}: call the bank." if words else "A reminder: call the bank."
    j = jarvis()
    shown = j.events.all[j.events.until("reminder", 0, 10)]
    assert "call the bank" in shown["text"]
    wait_until(lambda: ("announce", line) in j.voices[0].log, 5)
    assert [entry for entry in j.voices[0].log if entry[0] == "announce"] == [("announce", line)]
    j.close()
    again = jarvis()
    again.ask("say hello")
    assert again.events.find("reminder") is None


# ---------------------------------------------------------------------------------------------------------------------
# G3 in the running app: a shutdown that is only planned
# ---------------------------------------------------------------------------------------------------------------------

def switched_off(j: Jarvis) -> bool:
    return j.paths.dry_run_log.exists() and '"action": "power"' in j.paths.dry_run_log.read_text(encoding="utf-8")


def said_aloud(j: Jarvis, line: str) -> bool:
    return line in j.speaker.said or ("announce", line) in j.voices[-1].log


@pytest.mark.slow
def test_g03_in_two_minutes(jarvis: Callable[..., Jarvis]) -> None:
    j = jarvis()
    j.answer = "yes"
    asked = time.monotonic()
    ((event),) = j.ask('call power {"action": "shut_down", "minutes": 2}').of("countdown")
    assert event["text"] == "Shutting down" and re.fullmatch(r"\d\d:\d\d", event["at"])
    mark = len(j.events)
    j.app.stop_everything()
    assert j.ask("say hello").shown == ["hello"], "nothing counts as busy until then"
    j.app.stop_everything()
    begins = j.events.until("countdown", mark, 120)
    assert j.events.find("countdown_close", mark) is None and j.events.find("hint", mark) is None, "Stop has no effect on a plan"
    last = j.events.all[begins]
    assert (last["text"], last["seconds"], last["at"]) == ("Shutting down", 30, "") and 88 < j.events.times[begins] - asked < 94
    wait_until(lambda: said_aloud(j, "Shutting down in thirty seconds."), 2, "the spoken line")
    assert not switched_off(j)
    wait_until(lambda: switched_off(j), 40, "the end")
    assert 118 < time.monotonic() - asked < 126


@pytest.mark.slow
def test_g03_the_button_and_the_last_half_minute(jarvis: Callable[..., Jarvis]) -> None:
    j = jarvis()
    j.answer = "yes"
    plan = 'call power {"action": "restart", "minutes": 1}'
    j.ask(plan)
    mark = len(j.events)
    j.app.stop_power()
    j.events.until("countdown_close", mark)
    j.ask(plan)
    mark = len(j.events)
    j.ask('call power {"action": "cancel"}')
    j.events.until("countdown_close", mark)
    j.ask(plan)
    mark = len(j.events)
    j.events.until("countdown", mark, 50, at="")
    wait_until(lambda: said_aloud(j, "Restarting in thirty seconds."), 2, "the spoken line")
    j.app.stop_everything()
    j.events.until("countdown_close", mark)
    j.events.until("hint", mark, text="Stopped. The PC stays on.")
    j.ask('call power {"action": "sleep"}')
    mark = len(j.events)
    j.app.stop_power()
    j.events.until("countdown_close", mark)
    j.events.until("hint", mark, text="Stopped. The PC stays on.")
    time.sleep(1)
    assert not switched_off(j) and not said_aloud(j, "Going to sleep in thirty seconds."), "the reply has just said that"


# ---------------------------------------------------------------------------------------------------------------------
# A notice of 10.2 in the running app
# ---------------------------------------------------------------------------------------------------------------------

def test_the_notice_about_the_loudspeaker_goes(jarvis: Callable[..., Jarvis]) -> None:
    j = jarvis()
    j.app._speaker.on_trouble("No sound.")
    j.app._speaker.on_trouble("")
    told = [(e["type"], e.get("text")) for e in j.events.all if e.get("id") == "speaker"]
    assert told == [("notice", "No sound."), ("notice_clear", None)]


# ---------------------------------------------------------------------------------------------------------------------
# G6: the README. Whether it reads well is for a person to judge.
# ---------------------------------------------------------------------------------------------------------------------

def test_g06_readme() -> None:
    text = (PROGRAM / "README.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) < 150
    flat = " ".join(text.lower().replace("\u2019", "'").split())
    wanted = {
        "start": r"start jarvis\.bat", "the key": r"\bkey\b", "the key page": r"platform\.claude\.com/keys/api-keys", "examples of what to say": r"hey jarvis",
        "credit": r"\bcredit\b", "a click for some things": r"\bclick", "yes by voice": r"\byes\b", "not a sandbox": r"sandbox", "what leaves the PC": r"anthropic",
        "settings": r"settings\.json", "the wake threshold": r"wake_threshold", "the voice": r"voice_speaker", "the effort": r"\beffort\b", "the check": r"--check",
        "the logs": r"data\\logs|data/logs", "licence of the wake word": r"cc by-nc-sa 4\.0", "only for personal use": r"non-commercial", "piper": r"gpl-3\.0|gpl 3\.0|gplv3",
        "licence of the voice": r"cc by 4\.0", "credit for the voice": r"cstr vctk corpus, university of edinburgh", "30 days": r"30 days",
        "another model may answer": r"another (claude )?model", "the microphone is on from the start": r"microphone is on", "stop and esc": r"\besc\b",
        "reading files without asking": r"without asking", "working in other apps": r"jarvis can work in another app", "the choice of the model": r"choose another claude", "closing ends it": r"clos.{0,60}(ends|stops)",
        "minimised it listens": r"minimi[sz]ed", "the recycle bin": r"recycle bin", "reminders only while it is open": r"reminders sound only while",
        "starting with Windows": r"start with windows", "ending that": r"don't",
        "the window": r"everything around the conversation is live", "who gets to know the city": r"open-meteo and the headlines from google news",
        "interrupting": r"while jarvis is speaking it hears you most of the time, better after its first sentences\."}
    assert [name for name, pattern in wanted.items() if not re.search(pattern, flat)] == []


def test_the_readme_about_elevenlabs() -> None:
    """Section 11 of docs/FEATURE-1-ELEVENLABS.md: the new part word for word, and what would be wrong now."""
    text = (PROGRAM / "README.md").read_text(encoding="utf-8")
    plan = (Path(__file__).parents[1] / "docs" / "FEATURE-1-ELEVENLABS.md").read_text(encoding="utf-8")
    part = plan.partition("\n## 11. ")[2].partition("```markdown\n")[2].partition("```")[0].strip()
    assert part.startswith("## A better voice with ElevenLabs") and part in text
    assert text.index("What to say") < text.index("## A better voice") < text.index("settings.json")
    for new in ("What you say after that is turned into text here and only the text is sent, unless you use ElevenLabs (see above). Jarvis never saves sound.",
                "Your keys are kept in the file `.env` in this folder. The Claude key is only ever sent to Anthropic, the ElevenLabs key only to ElevenLabs.",
                "an estimate of what Claude has cost in this session. ElevenLabs isn't included.", "`voice_model`", "The ElevenLabs model that speaks. Leave this as it is.",
                "The built-in voice, ", "The window sets the others."):
        assert new in text, new
    for old in ("Sound never leaves this PC", "an estimate of what this session has cost", "Your key is kept"):
        assert old not in text, old


# ---------------------------------------------------------------------------------------------------------------------
# G7: words that mustn't be left behind
# ---------------------------------------------------------------------------------------------------------------------

def texts(*folders: Path) -> list[Path]:
    return [f for folder in folders for f in folder.rglob("*") if f.is_file() and "__pycache__" not in f.parts and f.suffix in (
        ".py", ".js", ".css", ".html", ".md", ".bat", ".json", ".ini", ".txt", ".toml", ".cfg", "")]


def test_g07_no_leftovers() -> None:
    found = []
    for file in [*texts(CODE), *[f for f in PROGRAM.iterdir() if f.is_file()]]:
        text = file.read_text(encoding="utf-8", errors="replace")
        found += [f"{file.name}: {m[0][:30]}" for m in re.finditer(r"\bTODO\b|\bFIXME\b|\bXXX\b|sk-ant-[A-Za-z0-9_-]{20,}|\bsk_[A-Za-z0-9]{20,}", text)]
    assert found == []


def test_g07_only_made_up_keys_in_the_tests() -> None:
    """Every key here says that it is one for tests, so that a real one would stand out."""
    keys = {m[0] for file in texts(PROGRAM / "tests", PROGRAM / "docs") for m in re.finditer(r"sk-ant-[A-Za-z0-9_-]{20,}|\bsk_[A-Za-z0-9]{20,}", file.read_text(encoding="utf-8", errors="replace"))}
    assert [k for k in keys if not re.search(r"test|wrong|dummy|another|abc|not-a-real|x{8}|0{8}|A{8}|a{8}", k)] == []


# ---------------------------------------------------------------------------------------------------------------------
# Who may import what (1.1)
# ---------------------------------------------------------------------------------------------------------------------

def imports(file: Path) -> tuple[set[str], set[str]]:
    """What a module imports at its top, and what anywhere. Names for type hints only don't count."""
    tree = ast.parse(file.read_text(encoding="utf-8"))
    hints = [n for n in ast.walk(tree) if isinstance(n, ast.If) and "TYPE_CHECKING" in ast.unparse(n.test)]
    skip = {id(x) for h in hints for part in h.body for x in ast.walk(part)}

    def names(nodes: list[ast.AST]) -> set[str]:
        found = set()
        for n in nodes:
            if id(n) in skip:
                continue
            if isinstance(n, ast.Import):
                found |= {a.name for a in n.names}
            elif isinstance(n, ast.ImportFrom) and n.module:
                found |= {f"{n.module}.{a.name}" for a in n.names}
        return found

    def top(body: list[ast.stmt]) -> list[ast.AST]:
        out: list[ast.AST] = []
        for n in body:
            out.append(n)
            for part in ("body", "orelse", "finalbody"):
                if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    out += top(getattr(n, part, []))
        return out
    return names(top(tree.body)), names(list(ast.walk(tree)))


def users(*libraries: str) -> set[str]:
    return {f.relative_to(CODE).as_posix() for f in CODE.rglob("*.py") if any(n.split(".")[0] in libraries for n in imports(f)[1])}


def test_who_imports_what() -> None:
    maker = {f"brain/claude/{name}.py" for name in ("client", "errors", "prices", "wire")}
    assert users("anthropic") <= {"brain/tool.py", *maker}
    assert users("httpx2") <= {"voice/elevenlabs.py", "sites/web.py", *maker}
    assert users("sounddevice") <= {"voice/devices.py"}
    assert users("piper_tts", "faster_whisper", "openwakeword") <= {"voice/models.py", "voice/speech.py", "check.py"}
    assert users("webview") <= {"ui/window.py"}
    assert users("send2trash") <= {"pc/windows.py"}
    # The second one to know whether the owner is in a call
    assert users("pycaw") <= {"pc/windows.py", "pc/engaged.py"}
    # The second one for the shortcut in the startup folder (4.6), the third one for the pictures of the apps
    assert users("comtypes") <= {"pc/windows.py", "pc/startup.py", "pc/icons.py", "pc/engaged.py", "hands/automation.py"}
    assert users("openpyxl", "pypdf", "docx", "pptx") <= {"tools/extract.py", "office.py", "insets.py", "charts.py"}
    apps = {f.relative_to(CODE).as_posix() for f in CODE.rglob("*.py") if any(n.startswith("jarvis.app") and n.split(".")[1] == "app" for n in imports(f)[1])}
    assert apps <= {"__main__.py"}
    for part, others in (("brain", ("voice", "ui")), ("voice", ("brain", "ui")), ("ui", ("brain", "voice"))):
        for file in (CODE / part).rglob("*.py"):
            assert not [n for n in imports(file)[1] if n.startswith(tuple(f"jarvis.{o}" for o in others))], file.name
    for file in (CODE / "skills").rglob("*.py"):
        used = {n.split(".")[2] for n in imports(file)[1] if n.startswith("jarvis.brain.")}
        assert used <= {"mind", "problems", "cost"}, file.name


def test_slow_libraries_only_inside_functions() -> None:
    slow = ("anthropic", "httpx2", "sounddevice", "pycaw", "PIL", "openpyxl", "pypdf", "docx", "pptx", "piper_tts", "faster_whisper", "openwakeword")
    found = {f.relative_to(CODE).as_posix(): sorted(n for n in imports(f)[0] if n.split(".")[0] in slow) for f in CODE.rglob("*.py")}
    assert {name: used for name, used in found.items() if used} == {}


def test_no_other_program_is_called_by_a_shell() -> None:
    """A command line put together from text is where a file name could turn into a command."""
    found = []
    for file in CODE.rglob("*.py"):
        for n in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call):
                called = ast.unparse(n.func)
                if called in ("os.system", "os.popen", "eval", "exec", "pickle.load", "pickle.loads") or any(
                        k.arg == "shell" and not (isinstance(k.value, ast.Constant) and k.value.value is False) for k in n.keywords):
                    found.append(f"{file.name}:{n.lineno} {called}")
    assert found == [] or all("host.py" in f for f in found)
