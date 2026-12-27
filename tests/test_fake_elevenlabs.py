"""Proof that tests/fake_elevenlabs.py does what docs/FEATURE-1-ELEVENLABS.md, section 9, says, and refuses what isn't in sections 3 to 5."""
from __future__ import annotations

import contextlib
import http.client
import json
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import fake_elevenlabs
from fake_elevenlabs import PLAYS, RATE, FakeElevenLabs, as_wav, tone
from helpers import wait_until

TEXT = "It is three."
VOICE = "voice000000000000003"
SPEAK = f"/v1/text-to-speech/{VOICE}/stream?output_format=pcm_22050"
HEAR, LIST = "/v1/speech-to-text", "/v2/voices?page_size=100"
FULL_FORM = {"model_id": "scribe_v3", "file_format": "pcm_s16le_16", "language_code": "en", "tag_audio_events": "false"}
SAMPLES = bytes(range(1, 251)) * 16


@pytest.fixture
def fake() -> Iterator[FakeElevenLabs]:
    with FakeElevenLabs() as server:
        yield server


class Client:
    def __init__(self, fake: FakeElevenLabs) -> None:
        self.key, self.link = fake.key, http.client.HTTPConnection(fake.url.removeprefix("http://"), timeout=20)

    def ask(self, method: str, path: str, data: bytes | None = None, kind: str = "", **headers: str) -> http.client.HTTPResponse:
        given = {"xi-api-key": self.key, **({"content-type": kind} if kind else {}), **{name.replace("_", "-"): value for name, value in headers.items()}}
        self.link.request(method, path, data, {name: value for name, value in given.items() if value})
        return self.link.getresponse()

    def speak(self, path: str = SPEAK, headers: dict[str, str] | None = None, **fields: Any) -> http.client.HTTPResponse:
        return self.ask("POST", path, json.dumps({"text": TEXT, "model_id": "eleven_flash_v2_5", "apply_text_normalization": "on", **fields}).encode(), "application/json", **headers or {})

    def hear(self, sound: bytes = SAMPLES, name: str = "speech.pcm", path: str = HEAR, **fields: str) -> http.client.HTTPResponse:
        given = fields or FULL_FORM
        parts = [f'--line\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode() for field, value in given.items()]
        parts.append(f'--line\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + sound + b"\r\n")
        return self.ask("POST", path, b"".join(parts) + b"--line--\r\n", "multipart/form-data; boundary=line")


@pytest.fixture
def client(fake: FakeElevenLabs) -> Iterator[Client]:
    made = Client(fake)
    yield made
    made.link.close()


def detail(answer: http.client.HTTPResponse) -> Any:
    return json.loads(answer.read())["detail"]


# ---------------------------------------------------------------------------------------------------------------------
# What is right
# ---------------------------------------------------------------------------------------------------------------------

def test_speaking(fake: FakeElevenLabs, client: Client) -> None:
    for number, more in enumerate(({}, {"previous_text": TEXT}, {})):
        began = time.monotonic()
        answer = client.speak(**more)
        assert answer.status == 200 and answer.getheader("content-type") is None
        sound = answer.read()
        assert sound == fake.sound(number) == tone(number, 0.05 * len(TEXT)) and len(sound) == 2 * round(0.05 * len(TEXT) * RATE)
        assert time.monotonic() - began >= 0.05 * len(TEXT) / 10 * 0.5
    assert fake.sound(0) != fake.sound(1)
    assert client.ask("POST", SPEAK.replace("/stream", ""), json.dumps({"text": TEXT}).encode(), "application/json").read() == fake.sound(3)
    first = fake.requests[0]
    assert {key: first[key] for key in ("use", "path", "query", "body", "file", "status")} == {
        "use": "speak", "path": f"/v1/text-to-speech/{VOICE}/stream", "query": {"output_format": "pcm_22050"}, "file": None, "status": 200,
        "body": {"text": TEXT, "model_id": "eleven_flash_v2_5", "apply_text_normalization": "on"}}
    assert first["headers"]["xi-api-key"] == fake.key and fake.key.startswith("sk_") and len(fake.key) == 51
    assert fake.violations == [] and fake.hung_up == 0 and fake.most_at_once == 1


def test_a_tone_can_be_told_from_the_others() -> None:
    import numpy as np
    for number in (0, 5, 11, 12):
        sound = np.frombuffer(tone(number, 1), np.int16)
        assert np.argmax(np.abs(np.fft.rfft(sound))) == 300 + 100 * (number % 12)
        assert np.sqrt(np.mean(sound.astype(float) ** 2)) == pytest.approx(0.2 * 32767 / 2**0.5, rel=0.01)


def test_listening(fake: FakeElevenLabs, client: Client) -> None:
    fake.hears("Hello, Jarvis.", "Yes.")
    answers = [json.loads(client.hear().read()) for _ in range(2)]
    fake.logprob = None
    answers.append(json.loads(client.hear(as_wav(SAMPLES, 16_000), "speech.wav", model_id="scribe_v3").read()))
    assert [a["text"] for a in answers] == ["Hello, Jarvis.", "Yes.", "What time is it?"]
    assert ["".join(w["text"] for w in a["words"]) for a in answers] == [a["text"] for a in answers]
    assert [(w["text"], w["type"], w["logprob"]) for w in answers[0]["words"]] == [("Hello,", "word", -0.05), (" ", "spacing", -0.05), ("Jarvis.", "word", -0.05)]
    assert all("logprob" not in w for w in answers[2]["words"])
    assert fake.requests[0]["body"] == FULL_FORM and fake.requests[0]["file"] == SAMPLES
    assert fake.requests[2]["body"] == {"model_id": "scribe_v3"} and fake.requests[2]["file"] == as_wav(SAMPLES, 16_000)
    assert fake.violations == []


def test_voices(fake: FakeElevenLabs, client: Client) -> None:
    whole = json.loads(client.ask("GET", LIST).read())
    assert [v["name"] for v in whole["voices"]] == ["Mum", "Grace", "Arthur - Calm Storyteller", "Frank", "Edgar", "Dev", "Colin", "Tom"] and whole["has_more"] is False
    fake.plan("voices", "none", "pages")
    assert json.loads(client.ask("GET", LIST).read())["voices"] == []
    found, page = [], json.loads(client.ask("GET", LIST).read())
    for _ in range(2):
        found += page["voices"]
        assert page["has_more"] is True and page["voices"]
        page = json.loads(client.ask("GET", f"{LIST}&next_page_token={page['next_page_token']}").read())
    assert found + page["voices"] == whole["voices"] and page["has_more"] is False and page["voices"]
    assert fake.violations == []


def test_a_voice_that_isnt_in_the_account(fake: FakeElevenLabs, client: Client) -> None:
    answer = client.speak(SPEAK.replace(VOICE, "Another-voice_1"))
    assert answer.status == 404 and detail(answer)["code"] == "voice_not_found"
    assert client.speak().read() == fake.sound(1) and fake.violations == []


# ---------------------------------------------------------------------------------------------------------------------
# What is refused
# ---------------------------------------------------------------------------------------------------------------------

KEY = fake_elevenlabs.DEFAULT_KEY
WAV = as_wav(SAMPLES, 16_000)
WRONG = {
    "no key": lambda c: c.speak(headers={"xi_api_key": ""}),
    "a wrong key": lambda c: c.speak(headers={"xi_api_key": "sk_" + "0" * 48}),
    "the key in another header as well": lambda c: c.speak(headers={"x_more": KEY}),
    "the key as a bearer": lambda c: c.speak(headers={"authorization": f"Bearer {KEY}"}),
    "the key in the address": lambda c: c.ask("GET", f"{LIST}&key={KEY}"),
    "the key in the text": lambda c: c.speak(text=f"My key is {KEY}."),
    "a key of Claude": lambda c: c.speak(headers={"xi_api_key": "sk-ant-api03-" + "a" * 40}),
    "another address": lambda c: c.ask("GET", "/v1/user"),
    "where a redirect leads": lambda c: c.ask("GET", "/elsewhere"),
    "another method": lambda c: c.ask("GET", SPEAK),
    "deleting a voice": lambda c: c.ask("DELETE", f"/v1/voices/{VOICE}"),
    "an id that is none": lambda c: c.speak("/v1/text-to-speech/a%20b/stream?output_format=pcm_22050"),
    "another output": lambda c: c.speak(SPEAK.replace("pcm_22050", "mp3_44100_128")),
    "no output": lambda c: c.speak(SPEAK.partition("?")[0]),
    "one more parameter": lambda c: c.speak(f"{SPEAK}&optimize_streaming_latency=3"),
    "one more field": lambda c: c.speak(voice_settings={}),
    "a language": lambda c: c.speak(language_code="en"),
    "another normalization": lambda c: c.speak(apply_text_normalization="auto"),
    "an empty text": lambda c: c.speak(text=" "),
    "a text of 1,001 characters": lambda c: c.speak(text="a" * 1001),
    "a number as the text": lambda c: c.speak(text=5),
    "a text that was never said before it": lambda c: c.speak(previous_text="Something else."),
    "its own text before it": lambda c: c.speak(previous_text=TEXT),
    "an odd name for a model": lambda c: c.speak(model_id="Eleven Flash"),
    "a form for speech": lambda c: c.ask("POST", SPEAK, b"text=a", "application/x-www-form-urlencoded"),
    "half a JSON": lambda c: c.ask("POST", SPEAK, b'{"text": "a', "application/json"),
    "samples and a half": lambda c: c.hear(SAMPLES + b"1"),
    "too few samples": lambda c: c.hear(SAMPLES[:3198]),
    "a wav file called samples": lambda c: c.hear(WAV),
    "another name": lambda c: c.hear(SAMPLES, "file"),
    "samples without their format": lambda c: c.hear(SAMPLES, model_id="scribe_v3"),
    "another format": lambda c: c.hear(**{**FULL_FORM, "file_format": "other"}),
    "another recogniser": lambda c: c.hear(**{**FULL_FORM, "model_id": "scribe_v1"}),
    "another language": lambda c: c.hear(**{**FULL_FORM, "language_code": "de"}),
    "a second language that isn't English": lambda c: c.hear(**{**FULL_FORM, "language_code": "hi", "secondary_language_codes": "de"}),
    "English first": lambda c: c.hear(**{**FULL_FORM, "language_code": "en", "secondary_language_codes": "hi"}),
    "a language that the fast model doesn't speak": lambda c: c.speak(text="ਠੀਕ ਹੈ।", language_code="pa"),
    "a language that nobody knows": lambda c: c.hear(**{**FULL_FORM, "language_code": "bgc", "secondary_language_codes": "en"}),
    "a language in the modest form": lambda c: c.hear(WAV, "speech.wav", model_id="scribe_v3", language_code="hi"),
    "Hindi without its language": lambda c: c.speak(text="हो गया।"),
    "a language when speaking in the modest form": lambda c: c.ask("POST", SPEAK, json.dumps({"text": "हो गया।", "language_code": "hi"}).encode(), "application/json"),
    "a number in Hindi": lambda c: c.speak(text="बैटरी 82 है।", language_code="hi"),
    "a number in Hindi digits": lambda c: c.speak(text="बैटरी ८२ है।", language_code="hi"),
    "audio events": lambda c: c.hear(**{**FULL_FORM, "tag_audio_events": "true"}),
    "one more field in the form": lambda c: c.hear(**{**FULL_FORM, "diarize": "true"}),
    "a parameter for listening": lambda c: c.hear(path=f"{HEAR}?enable_logging=false"),
    "no recogniser": lambda c: c.hear(**{name: value for name, value in FULL_FORM.items() if name != "model_id"}),
    "a wav file with another rate": lambda c: c.hear(as_wav(SAMPLES, 22_050), "speech.wav", model_id="scribe_v3"),
    "JSON for listening": lambda c: c.ask("POST", HEAR, b"{}", "application/json"),
    "a form without a file": lambda c: c.ask("POST", HEAR, b'--line\r\nContent-Disposition: form-data; name="model_id"\r\n\r\nscribe_v3\r\n--line--\r\n', "multipart/form-data; boundary=line"),
    "fewer voices on a page": lambda c: c.ask("GET", "/v2/voices?page_size=10"),
    "the older list": lambda c: c.ask("GET", "/v1/voices"),
    "a search": lambda c: c.ask("GET", f"{LIST}&search=calm"),
}


@pytest.mark.parametrize("what", WRONG)
def test_it_refuses(fake: FakeElevenLabs, client: Client, what: str) -> None:
    fake.plan("speak", "fine")
    answer = WRONG[what](client)
    assert 400 <= answer.status < 500 and detail(answer)["message"]
    assert len(fake.violations) == 1 and "fault" not in fake.violations[0], fake.violations
    assert fake.requests[-1]["status"] == answer.status
    assert client.speak().status == 200 and len(fake.violations) == 1


def test_a_crowd(fake: FakeElevenLabs) -> None:
    """Two at a time are fine, for as long as they like, and a third for a moment."""
    def ask() -> None:
        with contextlib.suppress(http.client.HTTPException, OSError):           # the server ends before it has answered
            Client(fake).speak()

    fake.plan("speak", *["late"] * 3)
    asking = [threading.Thread(target=ask, daemon=True) for _ in range(3)]
    for thread in asking[:2]:
        thread.start()
    time.sleep(1.5)
    assert fake.violations == [] and fake.most_at_once == 2
    asking[2].start()
    wait_until(lambda: fake.violations, 5, "a violation")
    assert "at the same time" in fake.violations[0] and fake.most_at_once == 3


# ---------------------------------------------------------------------------------------------------------------------
# What goes wrong on purpose
# ---------------------------------------------------------------------------------------------------------------------

CODED = {"bad_key": (401, "invalid_api_key"), "no_permission": (403, "insufficient_permissions"), "no_credit": (402, "insufficient_credits"),
         "voice_gone": (404, "voice_not_found"), "too_long": (400, "text_too_long"), "model": (400, "unsupported_model"), "busy": (429, "concurrent_limit_exceeded"),
         "unknown": (401, "unusual_activity")}


def test_plays_with_a_code(fake: FakeElevenLabs, client: Client) -> None:
    for ask, use in ((client.speak, "speak"), (client.hear, "hear"), (lambda: client.ask("GET", LIST), "voices")):
        fake.plan(use, *CODED)
        for status, code in CODED.values():
            answer = ask()
            assert (answer.status, detail(answer)["code"]) == (status, code)
        assert ask().read() and fake.requests[-1]["status"] == 200
    fake.plan("speak", "old_permission", "old_credit", "field", "broken", "moved", "unknown", "fine", "busy")
    answers = [client.speak() for _ in range(1)]
    assert answers[0].status == 401 and detail(answers[0])["status"] == "missing_permissions"
    answer = client.speak()
    assert answer.status == 401 and detail(answer)["status"] == "quota_exceeded"
    answer = client.speak()
    assert answer.status == 422 and detail(answer)[0]["msg"] == "Field required"
    answer = client.speak()
    assert answer.status == 500 and answer.read().startswith(b"<!DOCTYPE html>")
    answer = client.speak()
    assert answer.status == 307 and answer.getheader("location") == "/elsewhere" and answer.read() == b""
    assert detail(client.speak())["message"] == "Please contact us."
    assert client.speak().read() == fake.sound(len(fake.of("speak")) - 1)
    assert client.speak().status == 429
    assert fake.violations == []


def test_sound_that_is_wrong(fake: FakeElevenLabs, client: Client) -> None:
    fake.plan("speak", "empty", "sse", "mp3", "wav", "hiss", "page")
    empty, sse, mp3, wav, hiss, page = [client.speak().read() for _ in range(6)]
    assert empty == b"" and sse.startswith(b"data: {") and mp3.startswith(b"ID3") and wav == as_wav(fake.sound(3), RATE) and page.startswith(b"<!DOCTYPE")
    import numpy as np
    assert np.sqrt(np.mean(np.frombuffer(hiss, np.int16).astype(float) ** 2)) == pytest.approx(18_900, rel=0.02)


def test_sound_that_breaks_off(fake: FakeElevenLabs, client: Client) -> None:
    fake.plan("speak", "cut", "gone", "late", "stall", "drip")
    with pytest.raises(http.client.IncompleteRead) as cut:
        client.speak().read()
    assert cut.value.partial == fake.sound(0)[:len(fake.sound(0)) // 2]
    client.link.close()
    with pytest.raises((http.client.RemoteDisconnected, ConnectionError)):
        client.speak()
    client.link.close()
    began = time.monotonic()
    assert client.speak().read() == fake.sound(2) and 8 <= time.monotonic() - began < 10
    assert fake.hung_up == 0
    answer = client.speak()
    half = answer.read(len(fake.sound(3)) // 2)
    assert half == fake.sound(3)[:len(half)]
    client.link.close()
    answer.close()
    fake.wait(lambda: fake.hung_up == 1, 5)
    began = time.monotonic()
    assert client.speak().read() == fake.sound(4) and time.monotonic() - began >= 0.05 * len(TEXT) * 2 * 0.9
    assert fake.violations == []


def test_the_speed(fake: FakeElevenLabs, client: Client) -> None:
    fake.speed = 2
    client.speak(text="x" * 60).read()
    request = fake.requests[0]
    assert request["ended"] - request["began"] == pytest.approx(1.5, abs=0.15)


def test_answers_about_a_recording(fake: FakeElevenLabs, client: Client) -> None:
    fake.plan("hear", "silence", "laugh", "unsure", "bare", "page", "late", "gone")
    silence, laugh, unsure, bare = [json.loads(client.hear().read()) for _ in range(4)]
    assert (silence["text"], silence["words"]) == ("", [])
    assert [(w["text"], w["type"]) for w in laugh["words"]] == [("(laughter)", "audio_event")]
    assert unsure["text"] == "What time is it?" and {w["logprob"] for w in unsure["words"]} == {-2.0}
    assert bare == {"text": "What time is it?"}
    answer = client.hear()
    assert answer.status == 200 and answer.read().startswith(b"<!DOCTYPE html>")
    began = time.monotonic()
    assert client.hear().status == 200 and time.monotonic() - began >= 8
    assert fake.violations == []


def test_only_plays_that_exist(fake: FakeElevenLabs) -> None:
    for use, play in (("speak", "silence"), ("hear", "stall"), ("voices", "drip"), ("speak", "nothing")):
        with pytest.raises(ValueError):
            fake.plan(use, play)
    assert set(CODED) <= PLAYS["speak"] & PLAYS["hear"] & PLAYS["voices"]


def test_as_a_program(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=sk-ant-test\n", encoding="utf-8")
    program = subprocess.Popen([sys.executable, fake_elevenlabs.__file__, "--port", "0", "--write-env", str(tmp_path)], stdout=subprocess.PIPE, text=True)
    try:
        word, url = program.stdout.readline().split()
        name, key = (tmp_path / ".env").read_text(encoding="utf-8").splitlines()[1].split("=")
        assert word == "ready" and name == "ELEVENLABS_API_KEY" and key.startswith("sk_")
        link = http.client.HTTPConnection(url.removeprefix("http://"), timeout=10)
        link.request("POST", "/test/plan", json.dumps({"use": "speak", "plays": ["busy"]}))
        assert link.getresponse().read() == b"{}"
        link.request("POST", SPEAK, json.dumps({"text": TEXT}), {"xi-api-key": key, "content-type": "application/json"})
        answer = link.getresponse()
        assert answer.status == 429 and answer.read()
        link.request("GET", "/test/requests")
        (request,) = json.loads(link.getresponse().read())
        assert request["body"] == {"text": TEXT} and request["status"] == 429
        link.request("GET", "/nothing")
        link.getresponse().read()
        link.request("GET", "/test/violations")
        assert len(json.loads(link.getresponse().read())) == 1
    finally:
        program.kill()
        program.wait()
        program.stdout.close()
