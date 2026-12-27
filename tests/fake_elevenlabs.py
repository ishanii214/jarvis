r"""A stand-in for ElevenLabs, for tests and trial runs of Jarvis. It uses only the standard library.

    python tests\fake_elevenlabs.py --port 8766 --write-env C:\some\folder

It speaks, listens and lists voices as docs\FEATURE-1-ELEVENLABS.md, section 9, and docs\FEATURE-2-HINDI.md, section 10, say. A request
that isn't in these files is refused and noted in `violations`. Its speech is a tone, a different one for each of twelve requests, so a test can
tell it from Piper and one sentence from another. What should go wrong is planned beforehand: plan("speak", "busy").

As a program it also takes POST /test/plan with {"use": "speak", "plays": ["busy"]}, GET /test/requests and GET /test/violations.
"""
from __future__ import annotations

import argparse
import array
import json
import math
import random
import re
import socket
import threading
import time
import traceback
import wave
from collections import Counter, deque
from collections.abc import Callable, Iterable
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from fake_claude import ClientLeft, Handler, Server

DEFAULT_KEY = "sk_" + "0123456789abcdef" * 3
SPEAK, HEAR, VOICES = "speak", "hear", "voices"
RATE, HEARD_RATE = 22_050, 16_000
SECONDS_PER_CHARACTER = 0.05
LOUDNESS = 0.2
CHUNK = 1001                    # an odd number, so that chunks end in the middle of a sample
SILENCE = 60.0
LATE = 8.0
USUAL_WORDS = "What time is it?"
ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
DAY = 86_400

# The fields for each of the three ways to listen
# Any language that it is told comes with English. English and Hindi can also be alone, and without any it finds out by itself.
ALONE = ({}, {"language_code": "en"}, {"language_code": "hi"})
FAST = set("ja zh de hi fr ko pt it es id nl tr fil pl sv bg ro ar cs el fi hr ms sk da ta uk ru hu no vi".split())
OTHERS = set("pa bn mr gu te kn ml or as ur ne sd fa he th sw".split())        # only the model eleven_v3 speaks these
FOR_ALL = "eleven_v3"
DEVANAGARI = re.compile("[\u0900-\u097f]")
# One that touches a Latin letter, such as MP3 or 10GB, is part of a name. \d knows the digits of Hindi too.
LONE_NUMBER = re.compile(r"(?<![A-Za-z\d])(?<!\d[.,])\d+(?:[.,]\d+)*(?![A-Za-z\d])(?![.,]\d)")

# Status and body of what goes wrong with a code, in the present shape
CODES = {
    "bad_key": (401, "authentication_error", "invalid_api_key", "The API key you used isn't valid."),
    "no_permission": (403, "authorization_error", "insufficient_permissions", "The API key you used is missing a permission."),
    "no_credit": (402, "payment_required", "insufficient_credits", "You have no credits left."),
    "voice_gone": (404, "not_found", "voice_not_found", "A voice with that ID wasn't found."),
    "too_long": (400, "invalid_request", "text_too_long", "The text is too long."),
    "model": (400, "invalid_request", "unsupported_model", "That model isn't supported."),
    "busy": (429, "rate_limit_error", "concurrent_limit_exceeded", "Too many requests at the same time."),
    "unknown": (401, "authentication_error", "unusual_activity", "Please contact us."),
}
OLD_CODES = {"old_permission": "missing_permissions", "old_credit": "quota_exceeded"}
EVERY_USE = {"fine", "gone", "late", "broken", "moved", "field", "page", *CODES, *OLD_CODES}
PLAYS = {
    SPEAK: EVERY_USE | {"stall", "cut", "drip", "empty", "sse", "mp3", "wav", "hiss"},
    HEAR: EVERY_USE | {"silence", "laugh", "unsure", "bare", "hindi_silence", "hindi_unsure"},
    VOICES: EVERY_USE | {"none", "pages"},
}
PAGE = "<!DOCTYPE html><html><head><title>Error</title></head><body><h1>Something went wrong</h1></body></html>"


def the_voices(now: float) -> list[dict[str, Any]]:
    """The table of section 5, as ElevenLabs lists voices."""
    def voice(number: int, name: str, category: str, labels: dict[str, str], description: str | None = None, ends: float | None = None) -> dict[str, Any]:
        return {"voice_id": f"voice{number:015}", "name": name, "category": category, "labels": labels, "description": description, "preview_url": None,
                "sharing": {"status": "copied", "disable_at_unix": int(ends) if ends else None} if category == "professional" else None}

    talks, british = {"use_case": "conversational"}, {"accent": "british"}
    return [
        voice(1, "Mum", "cloned", {}),
        voice(2, "Grace", "professional", {"gender": "female", **british, **talks, "description": "calm"}),
        voice(3, "Arthur - Calm Storyteller", "professional", {"gender": "male", "accent": "en-british", **talks}, ends=now + 700 * DAY),
        voice(4, "Frank", "premade", {"gender": "male", "accent": "american"}),
        voice(5, "Edgar", "premade", {"gender": "male", **british, **talks, "description": "calm"}),
        voice(6, "Dev", "professional", {"gender": "male", "accent": "american", **talks, "description": "calm"}),
        voice(7, "Colin", "generated", {"gender": "male", "accent": "British"}, "a deep voice"),
        voice(8, "Tom", "professional", {"gender": "male", **british, "description": "calm"}, ends=now - DAY),
    ]


def tone(number: int, seconds: float) -> bytes:
    """The sound of the speaking request with this number: 16 bits, little-endian, mono, 22,050 Hz."""
    hertz = 300 + 100 * (number % 12)
    piece = array.array("h", (round(LOUDNESS * 32767 * math.sin(math.tau * hertz * n / RATE)) for n in range(441)))        # 20 ms, which are whole waves
    count = round(seconds * RATE)
    return (piece * (count // len(piece) + 1))[:count].tobytes()


def as_wav(samples: bytes, rate: int) -> bytes:
    file = BytesIO()
    with wave.open(file, "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", ""))
        out.writeframes(samples)
    return file.getvalue()


def form_fields(kind: str, data: bytes) -> tuple[dict[str, str], str, bytes | None]:
    """The fields of a multipart form, and the name and the content of its file."""
    fields: dict[str, str] = {}
    name, content = "", None
    boundary = re.search(r'boundary="?([^";]+)', kind)
    if not kind.startswith("multipart/form-data") or not boundary:
        raise Refused("this address takes a multipart form")
    for part in data.split(b"--" + boundary[1].encode())[1:-1]:
        head, _, value = part.removeprefix(b"\r\n").partition(b"\r\n\r\n")
        value = value.removesuffix(b"\r\n")
        words = head.decode("utf-8", "replace")
        field, file = re.search(r'\bname="([^"]*)"', words), re.search(r'\bfilename="([^"]*)"', words)
        if file:
            name, content = file[1], value
        if not field or field[1] in fields or file and field[1] != "file":
            raise Refused("a field without a name, or one that is there twice")
        if not file:
            fields[field[1]] = value.decode("utf-8", "replace")
    return fields, name, content


class Refused(Exception):
    """A request that isn't in sections 3 to 5."""

    def __init__(self, text: str, status: int = 400, code: str = "invalid_request") -> None:
        super().__init__(text)
        self.status, self.code = status, code


class Teller(Handler):
    """Answers the requests of one connection."""

    def do_GET(self) -> None:
        if self.path in ("/test/requests", "/test/violations"):
            self.send_json(200, json.loads(json.dumps(getattr(self.server.fake, self.path.removeprefix("/test/")), default=len)))
            return
        self._answer(b"")

    def do_POST(self) -> None:
        data = self._read_all()
        if self.path == "/test/plan":
            given = json.loads(data)
            self.server.fake.plan(given["use"], *given["plays"])
            self.send_json(200, {})
            return
        self._answer(data)

    do_PUT = do_PATCH = do_DELETE = do_POST

    def _read_all(self) -> bytes:
        if self.headers.get("transfer-encoding", "").lower() != "chunked":
            return self.rfile.read(int(self.headers.get("content-length", 0)))
        data = b""
        while size := int(self.rfile.readline().split(b";")[0], 16):
            data += self.rfile.read(size)
            self.rfile.readline()
        self.rfile.readline()
        return data

    def _answer(self, data: bytes) -> None:
        fake = self.server.fake
        entry = fake._arrived(self, data)
        try:
            try:
                fake._check(entry, data)
            except Refused as wrong:
                fake._note(f"{self.command} {self.path}: {wrong}")
                self._fail(entry, wrong.status, "invalid_request", wrong.code, str(wrong))
                return
            except Exception:
                # A fault in this file must not look like a fault in Jarvis.
                fake._note(f"fault in fake_elevenlabs.py: {traceback.format_exc()}")
                self._fail(entry, 500, "api_error", "internal", "fault in fake_elevenlabs.py")
                return
            self._play(entry, fake._next_play(entry["use"]))
        except (ConnectionError, ClientLeft):
            self.close_connection = True
            if not self.server.stopping.is_set():
                fake._count_hang_up()
        finally:
            fake._ended(entry)

    def _play(self, entry: dict[str, Any], play: str) -> None:
        entry["play"] = play
        if play == "late":
            self.rest(LATE)
        if play == "gone":
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
        elif play in CODES:
            self._fail(entry, *CODES[play])
        elif play in OLD_CODES:
            self._send(entry, 401, {"detail": {"status": OLD_CODES[play], "message": "This is the older shape."}})
        elif play == "field":
            self._send(entry, 422, {"detail": [{"type": "missing", "loc": ["body", "text"], "msg": "Field required", "input": {}}]})
        elif play == "broken":
            self._send(entry, 500, PAGE)
        elif play == "page":
            self._send(entry, 200, PAGE)
        elif play == "moved":
            entry["status"] = 307
            self.send_response(307)
            self.send_header("location", "/elsewhere")
            self.send_header("content-length", "0")
            self.end_headers()
        elif entry["use"] == VOICES:
            self._send(entry, 200, self.server.fake._list_voices(entry["query"], play))
        elif entry["use"] == HEAR:
            self._send(entry, 200, self.server.fake._what_was_said(play))
        else:
            self._speak(entry, play)

    def _fail(self, entry: dict[str, Any], status: int, kind: str, code: str, words: str) -> None:
        self._send(entry, status, {"detail": {"type": kind, "code": code, "message": words, "status": status, "request_id": f"request-{len(self.server.fake.requests)}"}})

    def _send(self, entry: dict[str, Any], status: int, body: Any) -> None:
        entry["status"] = status
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "text/html" if isinstance(body, str) else "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _speak(self, entry: dict[str, Any], play: str) -> None:
        fake = self.server.fake
        whole = fake.sound(entry["number"])
        wrong = {"empty": b"", "sse": b'data: {"audio_base64": "AAAA"}\n\n' * 400, "mp3": b"ID3\x04" + random.Random(1).randbytes(60_000),
                 "wav": as_wav(whole, RATE), "hiss": random.Random(2).randbytes(len(whole))}
        data = wrong.get(play, whole)
        speed = 0.5 if play == "drip" else fake.speed
        entry["status"] = 200
        self.send_response(200)
        self.send_header("transfer-encoding", "chunked")
        self.end_headers()
        self.wfile.flush()
        entry["began"] = time.monotonic()
        if play in ("stall", "cut"):
            data = data[:len(data) // 2]
        for first in range(0, len(data), CHUNK):
            piece = data[first:first + CHUNK]
            # As fast as the sound plays, times the speed. Waiting for less than a few ms isn't possible, so some go out together.
            ahead = entry["began"] + first / 2 / RATE / speed - time.monotonic()
            if ahead > 0.01:
                self.rest(ahead)
            is_last = first + CHUNK >= len(data) and play not in ("stall", "cut")
            entry["ended"] = time.monotonic()
            self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece) + (b"0\r\n\r\n" if is_last else b""))
        if not data:
            self.wfile.write(b"0\r\n\r\n")
        if play == "stall":
            self.rest(SILENCE)
        if play in ("stall", "cut"):
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)


class FakeElevenLabs:
    """`requests` holds for each one: use, path, query, headers, body, file, status, and number (of this use, from 0 on), play, at (when it came), and for speech
    began and ended (when the first and the last piece of it went out). hung_up: answers that the client left before their end. most_at_once: of one use.

    speed: how many times faster than it plays the sound arrives. logprob: of the words that it hears; None leaves it out. language_code: what it says the language of
    the words is, instead of `hi` or `en` by their letters; "" leaves it out. Without a play, everything goes well."""

    def __init__(self, port: int = 0, key: str = DEFAULT_KEY) -> None:
        self.key = key
        self.requests: list[dict[str, Any]] = []
        self.violations: list[str] = []
        self.hung_up = self.most_at_once = 0
        self.voices = the_voices(time.time())
        self.speed = 10.0
        self.logprob: float | None = -0.05
        self.language_code: str | None = None
        self._words: deque[str] = deque()
        self._plans: dict[str, deque[str]] = {use: deque() for use in PLAYS}
        self._running: Counter[str] = Counter()
        self._crowds: dict[str, threading.Timer] = {}
        self._changed = threading.Condition()
        self._server = Server(port, self, Teller)
        self._thread = threading.Thread(target=self._server.serve_forever, args=(0.05,), name="fake-elevenlabs", daemon=True)
        self.url = f"http://127.0.0.1:{self._server.server_port}"

    def start(self) -> FakeElevenLabs:
        self._thread.start()
        return self

    def stop(self) -> None:
        for timer in list(self._crowds.values()):
            timer.cancel()
        self._server.end(self._thread)

    def __enter__(self) -> FakeElevenLabs:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def wait(self, until: Callable[[], bool], seconds: float = 10.0) -> None:
        with self._changed:
            if not self._changed.wait_for(until, seconds):
                raise TimeoutError(f"Not within {seconds} s. {[(r['use'], r.get('play')) for r in self.requests]}, {self.hung_up} hang-ups, {self.violations}")

    def plan(self, use: str, *plays: str) -> None:
        """One play for each of the next requests of this use, then normal again. "fine" is a normal one. Without a play: normal again from now on."""
        unknown = set(plays) - PLAYS[use]
        if unknown:
            raise ValueError(f"no such play for {use}: {unknown}")
        with self._changed:
            if not plays:
                self._plans[use].clear()
            self._plans[use].extend(plays)

    def hears(self, *texts: str) -> None:
        with self._changed:
            self._words.extend(texts)

    def of(self, use: str) -> list[dict[str, Any]]:
        return [request for request in list(self.requests) if request["use"] == use]

    def sound(self, number: int) -> bytes:
        body = self.of(SPEAK)[number]["body"]
        return tone(number, SECONDS_PER_CHARACTER * len(body["text"]))

    # What the server asks for

    def _arrived(self, handler: Teller, data: bytes) -> dict[str, Any]:
        address = urlsplit(handler.path)
        path = address.path
        use = SPEAK if path.startswith("/v1/text-to-speech/") else HEAR if path == "/v1/speech-to-text" else VOICES if path == "/v2/voices" else ""
        entry = {"use": use, "path": path, "query": dict(parse_qsl(address.query, keep_blank_values=True)), "headers": {k.lower(): v for k, v in handler.headers.items()},
                 "body": None, "file": None, "status": None, "method": handler.command, "at": time.monotonic()}
        with self._changed:
            entry["number"] = len(self.of(use))
            self.requests.append(entry)
            self._running[use] += 1
            self.most_at_once = max(self.most_at_once, *self._running.values())
            if self._running[use] == 3:
                self._crowds[use] = threading.Timer(1.0, self._note, [f"more than two requests at the same time for over 1 s: {use}"])
                self._crowds[use].daemon = True
                self._crowds[use].start()
            self._changed.notify_all()
        return entry

    def _ended(self, entry: dict[str, Any]) -> None:
        with self._changed:
            use = entry["use"]
            self._running[use] -= 1
            if self._running[use] == 2 and use in self._crowds:
                self._crowds.pop(use).cancel()
            self._changed.notify_all()

    def _note(self, violation: str) -> None:
        with self._changed:
            self.violations.append(violation)
            self._changed.notify_all()

    def _count_hang_up(self) -> None:
        with self._changed:
            self.hung_up += 1
            self._changed.notify_all()

    def _next_play(self, use: str) -> str:
        with self._changed:
            return self._plans[use].popleft() if self._plans[use] else "fine"

    def _check(self, entry: dict[str, Any], data: bytes) -> None:
        """Raises Refused at the first thing that isn't in sections 3 to 5."""
        headers, query = entry["headers"], entry["query"]
        elsewhere = [entry["path"], *query, *query.values(), *(value for name, value in headers.items() if name != "xi-api-key")]
        if any(self.key in text for text in elsewhere) or self.key.encode() in data:
            raise Refused("the key belongs in xi-api-key and nowhere else", 401)
        if b"sk-ant-" in data or any("sk-ant-" in text for text in [*elsewhere, headers.get("xi-api-key", "")]):
            raise Refused("this is a key of Claude", 401)
        if headers.get("xi-api-key") != self.key or "authorization" in headers:
            raise Refused("the key is missing or wrong", 401, "invalid_api_key")
        checks = {("POST", SPEAK): self._check_speaking, ("POST", HEAR): self._check_hearing, ("GET", VOICES): self._check_voices}
        if (entry["method"], entry["use"]) not in checks:
            raise Refused("there is nothing at this address", 404)
        checks[entry["method"], entry["use"]](entry, data)

    def _check_speaking(self, entry: dict[str, Any], data: bytes) -> None:
        voice_id = entry["path"].removeprefix("/v1/text-to-speech/").removesuffix("/stream")
        if not ID.fullmatch(voice_id):
            raise Refused("this isn't the id of a voice")
        _only(entry["query"], {"output_format": "pcm_22050"}, needed={"output_format"})
        if not entry["headers"].get("content-type", "").startswith("application/json"):
            raise Refused("this address takes JSON")
        try:
            body = entry["body"] = json.loads(data)
        except ValueError:
            raise Refused("that isn't JSON") from None
        _only(body, {"text": None, "model_id": None, "previous_text": None, "apply_text_normalization": "on", "language_code": None}, needed={"text"})
        if not all(isinstance(value, str) for value in body.values()):
            raise Refused("all fields are texts")
        if not 0 < len(body["text"].strip()) <= len(body["text"]) <= 1000:
            raise Refused("text is empty or too long")
        if not re.fullmatch(r"[a-z0-9_.-]{1,64}", body.get("model_id", "a")):
            raise Refused("this isn't the name of a model")
        if "previous_text" in body and body["previous_text"] not in [request["body"]["text"] for request in self.of(SPEAK)[:entry["number"]] if request["body"]]:
            raise Refused("previous_text isn't what was said before")
        is_full, language, text = "apply_text_normalization" in body, body.get("language_code"), body["text"]
        is_hindi = language == "hi"
        if language and language not in (FAST | OTHERS if body.get("model_id") == FOR_ALL else FAST):
            raise Refused(f"this model doesn't speak {language}")
        if "previous_text" in body and body.get("model_id") == FOR_ALL:
            raise Refused("Providing previous_text or next_text is not yet supported with the 'eleven_v3' model.", 400, "unsupported_model")
        if language and not is_full:
            raise Refused("the modest form names no language")
        if is_full and not language and len(DEVANAGARI.findall(text)) > len(re.findall("[A-Za-z]", text)):
            raise Refused("Hindi without its language_code")
        if is_hindi and LONE_NUMBER.search(text):
            raise Refused("a number in Hindi that isn't written as words")
        if voice_id not in [voice.get("voice_id") for voice in self.voices if isinstance(voice, dict)]:
            self._plans[SPEAK].appendleft("voice_gone")

    def _check_hearing(self, entry: dict[str, Any], data: bytes) -> None:
        _only(entry["query"], {})
        fields, name, sound = form_fields(entry["headers"].get("content-type", ""), data)
        entry["body"], entry["file"] = fields, sound
        languages = {name: fields[name] for name in ("language_code", "secondary_language_codes") if name in fields}
        _only({name: value for name, value in fields.items() if name not in languages},
              {"model_id": "scribe_v3", "file_format": "pcm_s16le_16", "tag_audio_events": "false"}, needed={"model_id"})
        is_told = languages.get("language_code") in FAST | OTHERS and languages.get("secondary_language_codes") == "en"
        if not (languages in ALONE or is_told if "file_format" in fields else languages == {}):
            raise Refused(f"{languages} isn't one of the ways to listen", 422)
        if sound is None:
            raise Refused("there is no file")
        if "file_format" in fields:
            if name != "speech.pcm" or len(sound) % 2 or len(sound) < 3200 or sound.startswith(b"RIFF"):
                raise Refused(f"{name} doesn't hold samples of 16 bits, or too few of them ({len(sound)} bytes)")
            return
        try:
            with wave.open(BytesIO(sound)) as file:
                found = (name, file.getnchannels(), file.getsampwidth(), file.getframerate())
        except (wave.Error, EOFError):
            found = (name, "no wav file")
        if found != ("speech.wav", 1, 2, HEARD_RATE):
            raise Refused(f"a wav file with 16,000 Hz, mono and 16 bits belongs here, not {found}")

    def _check_voices(self, entry: dict[str, Any], data: bytes) -> None:
        _only(entry["query"], {"page_size": "100", "next_page_token": None}, needed={"page_size"})
        if data:
            raise Refused("there is nothing to send here")

    def _list_voices(self, query: dict[str, str], play: str) -> dict[str, Any]:
        """Three pages have the voices one after the other. The pages after the first are asked for by their tokens, whatever is planned."""
        voices, page = [] if play == "none" else self.voices, query.get("next_page_token", "")
        if play != "pages" and not page:
            return {"voices": voices, "has_more": False, "total_count": len(voices), "next_page_token": None}
        size, number = len(voices) // 3 + 1, int(page.removeprefix("page-") or 0)
        more = number < 2
        return {"voices": voices[number * size:(number + 1) * size], "has_more": more, "total_count": len(voices), "next_page_token": f"page-{number + 1}" if more else None}

    def _what_was_said(self, play: str) -> dict[str, Any]:
        with self._changed:
            text = "" if play in ("silence", "hindi_silence") else "क्या हुआ" if play == "hindi_unsure" else self._words.popleft() if self._words else USUAL_WORDS
        if play == "bare":
            return {"text": text}
        logprob, words = -2.0 if play in ("unsure", "hindi_unsure") else self.logprob, []
        for n, part in enumerate(re.findall(r"\s+|\S+", text)):
            words.append({"text": part, "type": "spacing" if part.isspace() else "word", "start": n / 4, "end": (n + 1) / 4, "speaker_id": None,
                          **({} if logprob is None else {"logprob": logprob})})
        if play == "laugh":
            text, words = "(laughter)", [{"text": "(laughter)", "type": "audio_event", "start": 0.1, "end": 0.9, "logprob": -0.05}]
        code = "hi" if play == "hindi_silence" or DEVANAGARI.search(text) else "en"
        code = code if self.language_code is None else self.language_code
        return {**({"language_code": code} if code else {}), "language_probability": 0.98, "text": text, "words": words, "transcription_id": "one"}


def _only(given: Any, allowed: dict[str, str | None], needed: Iterable[str] = ()) -> None:
    """Fields and their values. None allows any."""
    if not isinstance(given, dict):
        raise Refused("that isn't an object")
    for name, value in given.items():
        if name not in allowed or allowed[name] not in (None, value):
            raise Refused(f"{name}={value!r:.80} isn't in the feature", 422)
    missing = set(needed) - set(given)
    if missing:
        raise Refused(f"these are missing: {missing}", 422)


def main() -> None:
    parser = argparse.ArgumentParser(description="A stand-in for ElevenLabs, for trial runs of Jarvis.")
    parser.add_argument("--port", type=int, default=0, help="0 picks a free one")
    parser.add_argument("--write-env", type=Path, metavar="FOLDER", help="add the key of this server to the .env file in this folder")
    given = parser.parse_args()
    fake = FakeElevenLabs(given.port).start()
    if given.write_env:
        given.write_env.mkdir(parents=True, exist_ok=True)
        with open(given.write_env / ".env", "a", encoding="utf-8") as file:
            file.write(f"ELEVENLABS_API_KEY={fake.key}\n")
    print(f"ready {fake.url}", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        fake.stop()


if __name__ == "__main__":
    main()
