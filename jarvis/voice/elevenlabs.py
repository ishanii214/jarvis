"""ElevenLabs: sends one request and reads its answer. What follows from a failure is decided elsewhere.

Reading from the network can't be interrupted on Windows. So a thread of its own does the reading and puts what it gets
on a queue; whoever waits for the answer waits on that queue, and a cancelled request is simply left behind.

A recording can go there while it is still being made. Then only the answer is left to wait for once the owner has
finished: half a second, instead of up to one and a half.
"""

from __future__ import annotations

import io
import itertools
import json
import queue
import re
import threading
import time
import wave
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal
from uuid import uuid4

import numpy as np

from jarvis import log
from jarvis.cancel import Cancelled, CancelToken
from jarvis.language import letters_of
from jarvis.tongues import ALL_VOICES_MODEL
from jarvis.voice.devices import HEARD_RATE, SPOKEN_RATE
from jarvis.voice.level import loudness_of

if TYPE_CHECKING:
    import httpx2

Use = Literal["speak", "hear", "voices"]

LISTENING_MODEL = "scribe_v3"
SOUND_FORMAT = f"pcm_{SPOKEN_RATE}"

# How long the beginning of a sentence may take: as it is made, and at the address that makes all of it first.
STREAM_SECONDS = 3.0
WHOLE_SECONDS = 6.0
# The model that speaks every language thinks for longer.
MORE_FOR_ALL_VOICES = 2.0
NEXT_PIECE_SECONDS = 2.0
HEARING_SECONDS = 4.0
MORE_FOR_THE_RECORDING = 0.25
VOICES_SECONDS = 10.0
# Ends the threads of requests that nobody waits for any more.
LONGEST_SILENCE = 30.0
# Of all recordings that are still being made. A window never lasts that long.
LONGEST_RECORDING = 60.0
KEPT_OPEN_SECONDS = 300.0
# How long it takes at most to pass on an answer that has arrived
A_MOMENT = 1.0

VOICES_ON_A_PAGE = 100
MOST_PAGES = 5
LONGEST_WORDS = 200
LONGEST_FACT = 60
MOST_OF_A_FAILURE = 65_536

LOOKED_AT_SECONDS = 0.25
# Compressed sound that is played as samples is a hiss of about 18,900. Speech stays far below.
LOUDEST_SPEECH = 14_000
NOT_SAMPLES = (
    b"data:", b"event:", b'{"', b"<!", b"<html", b"RIFF", b"ID3", b"OggS",
    b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xfa",
)  # fmt: skip

CODES = {
    "busy": ("rate_limit_exceeded", "concurrent_limit_exceeded", "too_many_concurrent_requests", "system_busy"),
    "bad_key": ("invalid_api_key", "missing_api_key"),
    "no_permission": ("insufficient_permissions", "missing_permissions"),
    "no_credit": ("insufficient_credits", "quota_exceeded"),
    "voice_gone": ("voice_not_found", "invalid_voice_id", "voice_access_denied"),
    "too_long": ("text_too_long",),
    "no_model": ("unsupported_model", "model_access_denied"),
}
REASONS = {code: reason for reason, codes in CODES.items() for code in codes}
STATUSES = {400: "refused", 402: "no_credit", 403: "refused", 413: "too_long", 422: "refused", 429: "busy"}
# These say no more than the status 401 itself.
ONLY_A_401 = {"unauthorized", "sign_in_required", "needs_authorization", "authentication_error"}
# The usual sentence. Then comes the name of the permission.
LACKS_PERMISSION = "missing the permission"


class ServiceProblem(Exception):
    """Something that ElevenLabs didn't do. words is what it said about that itself, or "".

    unknown: what it called that, for the log, if Jarvis doesn't know any of these names.
    """

    def __init__(
        self,
        reason: str,
        words: str = "",
        use: Use = "speak",
        request_id: str = "",
        unknown: dict[str, str] | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.words = words
        self.use = use
        self.request_id = request_id
        self.unknown = unknown or {}


@dataclass(frozen=True)
class Transcript:
    """What was said. mean and lowest say how certain the words are, 0 at best, and None if nobody can tell.

    language: the code that ElevenLabs gives the language, or "".
    is_told: it had been told which language to expect, and then it only repeats that.
    language_certainty: how certain it is of the language, 1 at best.
    """

    text: str
    mean: float | None
    lowest: float | None
    language: str = ""
    is_told: bool = False
    language_certainty: float = 1.0


class ElevenLabs:
    """One connection for everything, which stays open for a while, so that an answer needn't wait for a new one."""

    def __init__(self, key: str, url: str) -> None:
        # A header takes no other characters. With one of them it can't be a key anyway, and ElevenLabs will say so.
        self._headers = {"xi-api-key": re.sub("[^!-~]", "?", key)}
        self._url = url
        self._lock = threading.Lock()
        self._link: _Link | None = None
        self._numbers = itertools.count(1)

    def prepare(self) -> None:
        """Does ahead of time what the first request would have to wait for. Loading the library takes a second."""
        self._leave(self._enter(), give_up=False)

    def speak(
        self, voice_id: str, body: dict[str, str], whole: bool, token: CancelToken, seconds: float | None = None
    ) -> Iterator[np.ndarray]:
        """Passes on the sound as it arrives. seconds: how long its beginning may take."""
        address = f"/v1/text-to-speech/{voice_id}{'' if whole else '/stream'}"
        limit = speaking_limit(whole) if seconds is None else seconds
        with self._ask("speak", token, "POST", address, params={"output_format": SOUND_FORMAT}, json=body) as request:
            request.facts |= {"form": _form_of(body), "whole": whole, "language": body.get("language_code", "")}
            request.facts |= about_words(body["text"])
            yield from _as_samples(_checked_sound(request, limit))

    def hear(
        self,
        samples: np.ndarray,
        modest: bool,
        token: CancelToken,
        seconds: float | None = None,
        languages: dict[str, str] | None = None,
    ) -> Transcript:
        """seconds: how long the answer may take. languages: the fields that say which ones to expect."""
        form = _listening_form(samples, modest, languages or {})
        limit = hearing_limit(samples) if seconds is None else seconds
        with self._ask("hear", token, "POST", "/v1/speech-to-text", **form) as request:
            request.facts["form"] = "modest" if modest else "full"
            transcript = _read_transcript(request.whole(limit), is_told=bool(languages) and not modest)
            request.facts |= _about_transcript(transcript)
        return transcript

    def record(self, token: CancelToken, languages: dict[str, str] | None = None) -> Recording:
        """Hears a recording that is still being made."""
        mark = uuid4().hex

        def send(body: Iterator[bytes]) -> _Request:
            headers = {"content-type": f"multipart/form-data; boundary={mark}"}
            request = self._begin("hear", token, "POST", "/v1/speech-to-text", headers, content=body)
            request.facts |= {"form": "full", "ahead": True}
            return request

        recording = Recording(send, *_form_around(mark, _listening_fields(languages or {})), is_told=bool(languages))
        # Or its thread would wait for more sound.
        token.on_cancel(recording.finish)
        return recording

    def voices(self, token: CancelToken) -> list[Any]:
        until = time.monotonic() + VOICES_SECONDS
        found: list[Any] = []
        page: dict[str, str | int] = {"page_size": VOICES_ON_A_PAGE}
        for _ in range(MOST_PAGES):
            with self._ask("voices", token, "GET", "/v2/voices", params=page) as request:
                answer = _json(request.whole(until - time.monotonic()))
                if not isinstance(answer, dict) or not isinstance(answer.get("voices"), list):
                    raise ServiceProblem("bad_answer", use="voices")
            found += answer["voices"]
            following = answer.get("next_page_token")
            if answer.get("has_more") is not True or not isinstance(following, str):
                break
            page["next_page_token"] = following
        return found

    def close(self) -> None:
        """Whoever is still reading an answer gets the rest of it. The next request makes a new connection."""
        with self._lock:
            link, self._link = self._link, None
            is_unused = link is not None and link.give_up()
        if is_unused:
            link.client.close()

    @contextmanager
    def _ask(self, use: Use, token: CancelToken, method: str, address: str, **content: Any) -> Iterator[_Request]:
        """Sends a request, lets go of it however it ends, and writes its line in the log."""
        request = self._begin(use, token, method, address, {}, **content)
        try:
            yield request
        except (ServiceProblem, Cancelled) as ending:
            request.end(ending)
            raise
        finally:
            request.end()

    def _begin(
        self, use: Use, token: CancelToken, method: str, address: str, headers: dict[str, str], **content: Any
    ) -> _Request:
        """Whoever gets the request has to end it."""
        token.check()
        link = self._enter()
        content["headers"] = self._headers | headers
        request = _Request(use, link.client, method, self._url + address, content)
        request.on_left = lambda: self._leave(link, give_up=not request.is_over)
        request.unregister = token.on_cancel(request.leave)
        request.start(f"elevenlabs-{next(self._numbers)}")
        return request

    def _enter(self) -> _Link:
        import httpx2

        with self._lock:
            if self._link is None:
                client = httpx2.Client(
                    # A redirect would take the key along.
                    follow_redirects=False,
                    timeout=LONGEST_SILENCE,
                    limits=httpx2.Limits(keepalive_expiry=KEPT_OPEN_SECONDS),
                )
                self._link = _Link(client)
            self._link.users += 1
            return self._link

    def _leave(self, link: _Link, give_up: bool) -> None:
        with self._lock:
            link.users -= 1
            if give_up and self._link is link:
                self._link = None
            is_unused = link.give_up() if give_up else link.is_unused
        if is_unused:
            link.client.close()


class _Link:
    """A client and those who wait for answers from it.

    Closing it is the only way to end a request, but it ends all of them. So one that has been given up is closed by
    the last who leaves it. All of this happens under the lock of its owner.
    """

    def __init__(self, client: httpx2.Client) -> None:
        self.client = client
        self.users = 0
        self._is_given_up = False

    @property
    def is_unused(self) -> bool:
        return self._is_given_up and not self.users

    def give_up(self) -> bool:
        """Returns whether it can be closed at once."""
        self._is_given_up = True
        return self.is_unused


class _Request:
    """One request and the thread that sends it and reads the answer."""

    def __init__(self, use: Use, client: httpx2.Client, method: str, address: str, content: dict[str, Any]) -> None:
        self.facts: dict[str, Any] = {}
        self.started = 0.0
        # The thread needs the connection no longer, since when.
        self.is_over = False
        self.over_at = 0.0
        self.on_left = lambda: None
        self.unregister = lambda: None
        self._use = use
        self._client = client
        self._method = method
        self._address = address
        self._content = content
        self._pieces: queue.SimpleQueue[bytes | Exception | None] = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._is_left = False
        self._is_forgotten = False
        self._is_ended = False

    def start(self, name: str) -> None:
        self.started = time.monotonic()
        threading.Thread(target=self._run, name=name, daemon=True).start()

    def next(self, seconds: float) -> bytes | None:
        """The next piece of the answer, or None at its end."""
        try:
            piece = self._pieces.get(timeout=max(0.0, seconds))
        except queue.Empty:
            raise ServiceProblem("timeout", use=self._use) from None
        if isinstance(piece, Exception):
            raise piece
        return piece

    def whole(self, seconds: float) -> bytes:
        until = time.monotonic() + seconds
        return b"".join(iter(lambda: self.next(until - time.monotonic()), None))

    def end(self, ending: Exception | None = None) -> None:
        """Lets go of it, and writes its line in the log. ending: why there is no answer."""
        if self._is_ended:
            return
        self._is_ended = True
        if isinstance(ending, ServiceProblem):
            self.facts |= {"reason": ending.reason, "request_id": ending.request_id} | ending.unknown
        elif ending:
            self.facts["reason"] = "stopped"
        self.unregister()
        self.leave()
        log.event("voice", use=self._use, **self.facts, seconds=time.monotonic() - self.started)

    def forget(self) -> None:
        """Nobody needs the answer, but it may still come, so that others can go on using the connection."""
        with self._lock:
            self._is_forgotten = not self.is_over
            self.facts.setdefault("reason", "not_needed")
        if not self._is_forgotten:
            self.end()

    @property
    def is_left(self) -> bool:
        return self._is_left

    def leave(self) -> None:
        """Nobody waits for the answer any more. Whoever does so at this moment is free at once."""
        with self._lock:
            if self._is_left:
                return
            self._is_left = True
        self._pieces.put(Cancelled())
        self.on_left()

    def _run(self) -> None:
        import httpx2

        ending: Exception | None = None
        try:
            self._read()
        except ServiceProblem as problem:
            ending = problem
        except httpx2.TimeoutException:
            ending = ServiceProblem("timeout", use=self._use)
        except httpx2.TransportError:
            ending = ServiceProblem("offline", use=self._use)
        except Exception:
            if not self._is_left:
                log.error("elevenlabs")
            ending = ServiceProblem("bad_answer", use=self._use)
        # Before the ending is passed on, or whoever gets it would give up a connection that can be used again.
        with self._lock:
            self.over_at = time.monotonic()
            self.is_over = True
        self._pieces.put(ending)
        if self._is_forgotten:
            self.end()

    def _read(self) -> None:
        with self._client.stream(
            self._method, self._address, extensions={"trace": self._watch}, **self._content
        ) as response:
            self.facts["status"] = response.status_code
            self.facts["content"] = response.headers.get("content-type", "")[:LONGEST_FACT]
            if not response.is_success:
                raise self._read_failure(response)
            for piece in response.iter_bytes():
                self.facts.setdefault("first", time.monotonic() - self.started)
                if self._is_left:
                    return
                self._pieces.put(piece)

    def _read_failure(self, response: httpx2.Response) -> ServiceProblem:
        body = b""
        for piece in response.iter_bytes():
            body += piece
            if len(body) > MOST_OF_A_FAILURE:
                break
        problem = reason_of(self._use, response.status_code, body)
        problem.request_id = problem.request_id or response.headers.get("request-id", "")[:LONGEST_FACT]
        return problem

    def _watch(self, step: str, info: dict[str, Any]) -> None:
        """Closing a client doesn't stop one that is still connecting. It would send the request all the same."""
        if self._is_left and step == "http11.send_request_headers.started":
            raise Cancelled


class Recording:
    """One that goes to ElevenLabs while it is still being made. It is made in one thread, which also gets the words."""

    def __init__(
        self, send: Callable[[Iterator[bytes]], _Request], before: bytes, after: bytes, is_told: bool = False
    ) -> None:
        self._is_told = is_told
        self._sound: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()
        self._finished_at = 0.0
        self._answer: Transcript | ServiceProblem | Cancelled | None = None
        self._request = send(self._body(before, after))

    def add(self, samples: np.ndarray) -> None:
        self._sound.put(samples.astype("<i2").tobytes())

    def finish(self) -> None:
        """There is no more to come."""
        if not self._finished_at:
            self._finished_at = time.monotonic()
            self._sound.put(None)

    @property
    def text(self) -> str | None:
        """What was said, as soon as that is known. None: not yet, or it has failed."""
        if self._answer is None and self._request.is_over:
            self._take_answer(A_MOMENT)
        return self._answer.text if isinstance(self._answer, Transcript) else None

    def transcript(self, seconds: float) -> Transcript:
        """seconds: how long the answer may take from now on."""
        self.finish()
        if self._answer is None:
            self._take_answer(seconds)
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer

    def forget(self) -> None:
        self.finish()
        self._request.forget()

    def _take_answer(self, seconds: float) -> None:
        request = self._request
        try:
            self._answer = _read_transcript(request.whole(seconds), self._is_told)
            request.facts |= _about_transcript(self._answer)
        except (ServiceProblem, Cancelled) as ending:
            self._answer = ending
        if self._finished_at and request.is_over:
            request.facts["after"] = request.over_at - self._finished_at
        request.end(self._answer if isinstance(self._answer, Exception) else None)

    def _body(self, before: bytes, after: bytes) -> Iterator[bytes]:
        yield before
        until = time.monotonic() + LONGEST_RECORDING
        try:
            while (piece := self._sound.get(timeout=max(0.0, until - time.monotonic()))) is not None:
                yield piece
        except queue.Empty:
            raise Cancelled from None
        if self._request.is_left:
            raise Cancelled
        yield after


def about_words(text: str) -> dict[str, Any]:
    """What the log may know of a text."""
    return {"letters": letters_of(text), "question": "?" in text}


def _about_transcript(transcript: Transcript) -> dict[str, Any]:
    certain = {"mean": transcript.mean, "lowest": transcript.lowest, "language": transcript.language}
    return certain | about_words(transcript.text)


def speaking_limit(whole: bool, model: str = "") -> float:
    """How many seconds a sentence has from its first request to its first sound."""
    seconds = WHOLE_SECONDS if whole else STREAM_SECONDS
    return seconds + MORE_FOR_ALL_VOICES if model == ALL_VOICES_MODEL else seconds


def hearing_limit(samples: np.ndarray) -> float:
    return HEARING_SECONDS + MORE_FOR_THE_RECORDING * len(samples) / HEARD_RATE


def reason_of(use: Use, status: int, body: bytes) -> ServiceProblem:
    """Finds the reason in a failed answer.

    ElevenLabs has put it in different places over the years. Today `code` can be a general one, while the exact one
    stands in `status`.
    """
    answer = _json(body)
    detail = answer.get("detail") if isinstance(answer, dict) else None
    code = older = kind = words = request_id = ""
    if isinstance(detail, dict):
        code, older, kind = (_text(detail, name) for name in ("code", "status", "type"))
        words = _text(detail, "message")
        request_id = _text(detail, "request_id")
    elif isinstance(detail, list) and detail and isinstance(detail[0], dict):
        words = _text(detail[0], "msg")
    elif isinstance(detail, str):
        words = detail
    reason = next((REASONS[name] for name in (code, older, kind) if name in REASONS), "")
    unknown = {}
    if not reason:
        reason = _likely_reason(use, status, {code, older} - {""} or {kind} - {""}, words)
        unknown = {"code": _for_log(code), "word": _for_log(older)}
    return ServiceProblem(reason, _one_line(words), use, request_id[:LONGEST_FACT], unknown)


def _likely_reason(use: Use, status: int, codes: set[str], words: str) -> str:
    """For an answer with no code that is known."""
    if LACKS_PERMISSION in words.lower():
        return "no_permission"
    if status == 401:
        # Any other code can be about something else than the key. Then the words of ElevenLabs help more.
        return "bad_key" if codes <= ONLY_A_401 else "refused"
    if status == 404 and use == "speak":
        return "voice_gone"
    return STATUSES.get(status, "server")


def _for_log(code: str) -> str:
    """What doesn't look like a code could be a sentence with something private in it."""
    return code if re.fullmatch("[a-z0-9_-]{0,40}", code) else "?"


def _text(found: dict[str, Any], name: str) -> str:
    text = found.get(name)
    return text if isinstance(text, str) else ""


def _one_line(text: str) -> str:
    """Makes what others have written fit to be shown. A key in it goes before half of one could be cut off."""
    printable = "".join(letter if letter.isprintable() else " " for letter in log.redact(text))
    line = " ".join(printable.split())
    return line if len(line) <= LONGEST_WORDS else f"{line[: LONGEST_WORDS - 1]}…"


def _json(body: bytes) -> Any:
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        return None


def _form_of(body: dict[str, str]) -> str:
    if "apply_text_normalization" in body:
        return "full"
    return "modest" if "model_id" in body else "text"


def _checked_sound(request: _Request, seconds: float) -> Iterator[bytes]:
    """The beginning as one piece, once it has turned out to be sound, and then every piece as it comes."""
    until = time.monotonic() + seconds
    beginning = b""
    piece: bytes | None = b""
    while piece is not None and len(beginning) < LOOKED_AT_SECONDS * SPOKEN_RATE * 2:
        piece = request.next(until - time.monotonic())
        beginning += piece or b""
    if not _is_sound(beginning):
        raise ServiceProblem("bad_answer")
    yield beginning
    while piece is not None:
        piece = request.next(NEXT_PIECE_SECONDS)
        if piece:
            yield piece


def _is_sound(beginning: bytes) -> bool:
    if len(beginning) < 2 or beginning.startswith(NOT_SAMPLES):
        return False
    return loudness_of(np.frombuffer(beginning, "<i2", len(beginning) // 2)) <= LOUDEST_SPEECH


def _as_samples(pieces: Iterable[bytes]) -> Iterator[np.ndarray]:
    """A piece can end in the middle of a sample. Its other half comes with the next one."""
    half = b""
    for piece in pieces:
        data = half + piece
        count = len(data) // 2
        half = data[count * 2 :]
        if count:
            yield np.frombuffer(data, "<i2", count)


def _listening_form(samples: np.ndarray, modest: bool, languages: dict[str, str]) -> dict[str, Any]:
    raw = samples.astype("<i2").tobytes()
    if modest:
        return {"data": {"model_id": LISTENING_MODEL}, "files": {"file": ("speech.wav", _as_wav(raw), "audio/wav")}}
    file = ("speech.pcm", raw, "application/octet-stream")
    return {"data": _listening_fields(languages), "files": {"file": file}}


def _listening_fields(languages: dict[str, str]) -> dict[str, str]:
    return {
        "model_id": LISTENING_MODEL,
        "file_format": "pcm_s16le_16",
        **languages,
        "tag_audio_events": "false",
    }


def _form_around(mark: str, fields: dict[str, str]) -> tuple[bytes, bytes]:
    """What comes before and after the sound in the same form, which has to be written by hand while its end isn't known."""
    parts = [f'--{mark}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n' for name, value in fields.items()]
    file = (
        f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="speech.pcm"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    )
    return "".join([*parts, file]).encode(), f"\r\n--{mark}--\r\n".encode()


def _as_wav(raw: bytes) -> bytes:
    file = io.BytesIO()
    with wave.open(file, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(2)
        sound.setframerate(HEARD_RATE)
        sound.writeframes(raw)
    return file.getvalue()


def _read_transcript(body: bytes, is_told: bool = False) -> Transcript:
    answer = _json(body)
    if not isinstance(answer, dict) or not isinstance(answer.get("text"), str):
        raise ServiceProblem("bad_answer", use="hear")
    entries = answer.get("words")
    words = [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else []
    text = answer["text"]
    if words:
        # The spaces are among them. What stands for a cough or a laugh isn't something the owner has said.
        text = "".join(_text(entry, "text") for entry in words if entry.get("type") != "audio_event")
    language = _text(answer, "language_code")[:LONGEST_FACT]
    sureness = answer.get("language_probability")
    sureness = float(sureness) if isinstance(sureness, (int, float)) and 0 <= sureness <= 1 else 1.0
    certainties = [entry.get("logprob") for entry in words if entry.get("type") == "word"]
    if not certainties or not all(_is_certainty(value) for value in certainties):
        return Transcript(text.strip(), None, None, language, is_told, sureness)
    return Transcript(text.strip(), sum(certainties) / len(certainties), min(certainties), language, is_told, sureness)


def _is_certainty(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value <= 0
