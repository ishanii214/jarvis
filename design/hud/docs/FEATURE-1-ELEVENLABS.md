# Feature 1: the ElevenLabs voice

This file adds to `docs\SPEC.md`; where the two differ, this one wins. "SPEC 7.2" is a section there, "section 3" one here. Words, `code`, "quotes" and `{braces}` are used as there, and every number is a named constant that is looked up when it is used.

- *Speaking* is text to speech, *listening* is speech to text. The *built-in voice* is Piper; Whisper is the recogniser on this PC.
- **[assumed]**: the ElevenLabs documentation doesn't say it, says it in two ways, or nobody could try it, because there is no key. Section 12 lists these by risk.
- Nobody asks for, reads or uses a real ElevenLabs key. Tests use the fake of section 9.

The rule above all others: **whatever ElevenLabs does, every sentence is heard and every recording is worked out, if need be by Piper and Whisper, and the owner is told why.**

## 1. What changes in SPEC.md

| SPEC | Change |
|---|---|
| 1.1 | New: `voice\elevenlabs.py`, `voice\choice.py`, `voice\service.py`, `voicepanel.py`, `tests\fake_elevenlabs.py`. `voice/elevenlabs.py` may use `httpx2` too, imported inside functions. `__version__` is `"1.1.0"`. |
| 1.2, 1.6 | Section 2. `Models.load()` loads `vad`, `wake`, `voice`, `whisper` in this order, so that listening starts sooner. In `--text`, `Silent` also stands in for the service and the panel. |
| 2.1, 2.3, 2.4 | Threads `elevenlabs-{n}` (one request), `voice-panel` (one job of the panel at a time), `voice-choice` (picks a voice). `begin_stop()` also stops the service and the panel. |
| 7.1, 7.2, 7.3, 7.7 | Section 4. "Whisper" becomes "ElevenLabs or Whisper", and the microphone needs the detector, the wake word and one of these two. |
| 7.5, last paragraph; 7.9 | Section 3. Piper or Whisper loading or missing only matters while ElevenLabs can't do the job. |
| 8.2, 8.5 to 8.8; 5.10, 9.2, 9.5, 9.7, 11.1, 11.3 | Section 7, with 18 methods in `PageApi` instead of 11; section 8 |
| 10.2; 10.5 and README; 11.4 | Section 6; section 11; section 9, a second fake server |
| 12 | Group H, section 10. Groups A to G run without `JARVIS_ELEVENLABS_URL`, which keeps ElevenLabs off, and stay as they are, except A13 (one more item), F1, F2 and F7 (also with the voice panel), F6 (18 names) and G7 (also `sk_` followed by 20 or more letters and digits). |

## 2. Files and interfaces

```python
# paths.py: one more field in Environment. None: this run must not use ElevenLabs (section 8)
voice_url: str | None
# key.py: NAME stays the Claude key; ELEVENLABS = "ELEVENLABS_API_KEY"
def find_key(paths: Paths, env_key: str | None, name: str = NAME) -> str | None
def save_key(paths: Paths, key: str, name: str = NAME) -> None          # changes only the line of this name
def clean_voice_key(text: str) -> str                   # raises KeyProblem, texts in 7.2
# log.py
def hide(secret: str) -> None                           # from now on redact() replaces this text wherever it turns up
# settings.py: four more fields (section 8)
def save_values(path: Path, values: dict[str, Any]) -> None     # save_switch() for several values in one write; save_switch() uses it
# voice/elevenlabs.py: sends one request and reads its answer; remembers no failures
LANGUAGE = "en"                                         # the only place that knows the language
class ServiceProblem(Exception):
    reason: str; words: str                             # section 6; ElevenLabs's own words: one line, redacted, at most 200 characters, or ""
class ElevenLabs:
    def __init__(self, key: str, url: str) -> None
    def speak(self, voice_id: str, body: dict[str, str], whole: bool, token: CancelToken) -> Iterator[np.ndarray]    # as it arrives
    def hear(self, samples: np.ndarray, modest: bool, token: CancelToken) -> Transcript      # text, mean, lowest (section 4)
    def voices(self, token: CancelToken) -> list[Any]   # all pages
    def close(self) -> None
def reason_of(use: Literal["speak", "hear", "voices"], status: int, body: bytes) -> ServiceProblem     # never raises
# voice/choice.py
def best_voices(found: list[Any], today: date) -> list[Candidate]       # Candidate: id, name, about. Best first (section 5).
# voice/service.py: decides, repeats, rests, picks voices, tells the owner; thread-safe
class VoiceService:
    can_speak: bool; can_hear: bool                     # right now
    def __init__(self, env: Environment, settings: Settings, save: Callable[[dict[str, Any]], None],
                 emit: Callable[[Event], None], on_change: Callable[[], None]) -> None
    def start(self, key: str | None) -> None            # returns at once; a thread imports httpx2, so that the first sentence needn't wait
    def set_key(self, key: str) -> None                 # forgets rests, forms and failed voices; voice_service becomes "auto"
    def use(self, voice: Candidate | None) -> None      # saves the choice and ends every rest. None: Piper and Whisper only.
    def speak(self, text: str, previous: str, token: CancelToken) -> Iterator[np.ndarray]    # raises ServiceProblem or Cancelled
    def too_slow(self) -> None                          # from the player (section 3)
    def hear(self, samples: np.ndarray, token: CancelToken) -> Heard | None      # None: Whisper has to do it
    def missed(self) -> None                            # Whisper found clear words where hear() didn't (section 4)
    def stop(self) -> None
    # for the panel, also during a rest
    def voices(self, token: CancelToken) -> list[Candidate]
    def pick(self, token: CancelToken) -> tuple[Candidate, np.ndarray]           # the voice it has chosen and its sample (section 5)
    def sample(self, voice_id: str, token: CancelToken) -> np.ndarray
    def may_hear(self, token: CancelToken) -> bool      # sends half a second of silence (7.2)
# voice/speech.py, voice/engine.py: Speaker and Voice get a last argument service: VoiceService | None = None. None: exactly as before.
# Heard (text, is_clear, is_sure) takes the place of engine._Heard, for both recognisers.
can_be_heard: bool                                      # Speaker: ElevenLabs or Piper is ready; App._show_speaking() uses it
def play(self, text: str, sound: np.ndarray) -> None    # Speaker: hush(), then this sound. `current` is text, so its own "Jarvis" doesn't wake it.
# voicepanel.py, beside keypanel.py. KeyPanel gets a last argument after: Callable[[], None] = lambda: None (7.2).
class VoicePanel:                                       # open, close, save(text), choose(voice_id), listen(voice_id), use_built_in, stop
    def __init__(self, env: Environment, service: VoiceService, speaker: Speaker, emit: Callable[[Event], None]) -> None
```

## 3. Speaking

**Which voice.** The `Speaker` uses ElevenLabs for a sentence when `can_speak` is true and no earlier sentence of the same reply went to Piper. A reply is over here when nothing is waiting or playing, or at `hush()`, so the voice changes at most once in a reply. `can_speak` needs an address, a key, `voice_service` = `"auto"`, a chosen voice, and no rest (section 6). While it is true, sentences don't wait for Piper to load. With the voice switched off (SPEC 7.9), no sentence is sent. Whatever this section doesn't mention stays as in SPEC 7.5.

**The request.** One per sentence and one at a time: the next starts when the last has arrived completely, still at most 2 sentences ahead. `POST {voice_url}/v1/text-to-speech/{voice_id}/stream?output_format=pcm_22050`, header `xi-api-key`, JSON:

| Field | Value | Modest form |
|---|---|---|
| `text` | the sentence, as Piper would get it | yes |
| `model_id` | `voice_model` from the settings | yes, but not after `no_model` |
| `previous_text` | the sentence before it in the same reply; left out for the first | no |
| `apply_text_normalization` | `"on"`: without it, Flash is said not to spell out numbers | no |

Nothing else is sent: no `language_code`, because the model finds the language of a text by itself **[assumed]**, and no `voice_settings`, because each voice has its own.

**The connection.** One `httpx2.Client` for speaking and listening, kept open for 60 s between requests (`Limits(keepalive_expiry=60)`; the library's own 5 s are too short), so that the answer to a spoken request needs no new connection. It never follows a redirect, because the key would go along. Read with `iter_bytes()`; `iter_raw()` would pass on compressed bytes. Each request runs in a thread `elevenlabs-{n}` that puts what it gets on a queue. Cancelling works as in SPEC 2.3: whoever waits is free at once, the client is closed, and the next request makes a new one. `hush()` without a running request leaves the connection alone.

**The sound.** Samples of 16 bits, little-endian, mono, 22,050 Hz. A chunk can end in the middle of a sample: the odd byte is kept for the next chunk, and one left at the very end is dropped. The first 0.25 s, or all of it if it is shorter, is looked at before any of it is played. It is `bad_answer` when it is empty; when it begins with `data:`, `event:`, `{"`, `<!`, `<html`, `RIFF`, `ID3`, `OggS` or the bytes FF FB, FF F3, FF F2 or FF FA (FF FF is a quiet sample and fine); or when its RMS is above 14,000, because compressed sound played as samples is a hiss of about 18,900 and speech stays far below. The content type is only logged, because the documentation contradicts itself there.

**Playing.** The player begins a sentence when 0.25 s of it are there, or all of it. When it runs out, it waits for the next chunk. After more than 1 s of such waiting within one sentence, it plays that sentence to its end and calls `too_slow()`, which counts as a failure; the rest of the reply goes to Piper. **Limits:** 3 s from the first request for a sentence to its first sound, repeats included; 6 s once the address without `/stream` is in use. After that, 2 s without a new chunk.

**When it fails.** Before the first sound, section 6 says whether there is a repeat; then Piper makes the sentence. After the first sound there is no repeat. If the player hasn't begun the sentence, its sound is thrown away and Piper makes it. If it has, the rest of the sound isn't played, and after the usual 0.15 s Piper says the whole sentence from its first word: hearing its beginning twice is better than losing its end. No other sentence is repeated or left out. If Piper is still loading, the sentence waits for it; if Piper is missing, what has arrived is played.

## 4. Listening

`Voice._transcribe()` calls `service.hear()` when `can_hear` is true, and gives Whisper the same recording when that returns None. `can_hear` needs what `can_speak` needs, except a voice. Windows, recordings and frame counts stay as in SPEC 7, and only recordings from those windows are sent: what is said after "Hey Jarvis", and in a follow-up or `answer` window. Wake word, speech detector and the end of speech stay on the PC. `POST {voice_url}/v1/speech-to-text`, header `xi-api-key`, multipart form:

| Field | Value | Modest form |
|---|---|---|
| `model_id` | `scribe_v3` | yes |
| `file` | the samples as they are, named `speech.pcm` | the same as a wav file, named `speech.wav` |
| `file_format` | `pcm_s16le_16` | no |
| `language_code` | `LANGUAGE` | no |
| `tag_audio_events` | `false` | no |

**Reading the answer.** The text is that of all `words` whose type isn't `audio_event`, put together as they are, because the spaces are among them; without `words` it is `text`. `mean` and `lowest` are taken from the `logprob` of the entries of type `word`, and are None if one of them has none, or one above 0.

| | Clear | Sure enough for a yes |
|---|---|---|
| ElevenLabs | a letter or digit in the text, and `mean` is None or at least -1.0 **[assumed, not measured]** | clear, and `lowest` is at least -0.3 **[assumed, not measured]**; never when it is None |
| Whisper | as in SPEC 7.2 | at least -0.7, as in SPEC 7.7 |

A spoken yes still needs everything else in SPEC 7.7: the 6 skipped frames, 4 speech frames, the whole phrase. Otherwise Jarvis asks again, and a click always works. **Second opinion:** when ElevenLabs answers but nothing is clear, Whisper gets the same recording and its result counts, except that a yes found this way is never sure. If Whisper finds clear words in at least 4 speech frames, the engine calls `missed()`. There is no second opinion in a follow-up window, where perhaps nobody has spoken, and only a window after "Hey Jarvis" counts for `missed()`. Three times in a row, without a clear answer from ElevenLabs in between, is `bad_answer` for listening. So wrong limits or a wrong sound format can't make Jarvis deaf.

**Limits.** 4 s plus a quarter of the recording's length, repeats included; then Whisper. `stop_listening()`, `set_mic(False)` and `stop()` cancel a running request besides leaving their message, and Whisper isn't asked after that.

## 5. Voices

`GET {voice_url}/v2/voices?page_size=100`, and while `has_more` is true again with `next_page_token` **[assumed name]**; at most 5 pages and 10 s in all. `best_voices()` leaves out entries without an id of the form `^[A-Za-z0-9_-]{1,64}$` and those whose `sharing.disable_at_unix` has passed. It sorts by five questions, the first counting most; equal ones keep the order of the answer. (1) Male? `labels.gender` is exactly `male`; "female" contains "male". (2) Not `premade`? From 1 January 2027 on this isn't asked, because what is still listed then isn't one of the voices that have ended **[assumed]**. (3) British? `british`, `uk` or `gb` in `labels.accent`. (4) Calm or deep? One of the two words in `labels.description`, `description` or the whole name. (5) Conversational? `conversational` in `labels.use_case` or `description`.

Whole words are compared, in small letters, with `_` and `-` as spaces. A missing or odd value is a no, never an error. `name` is what stands before the first " - " or " – ", at most 40 printable characters, or "Unnamed voice". `about` is gender, accent and `labels.description`, as far as they are there, joined by ", " and cut to 60 characters; until 31 December 2026, a premade voice also gets ", may stop on 31 December".

| In the order of the answer | Category | Gender, accent, use | Description | Place now, in 2027 |
|---|---|---|---|---|
| `Mum` | cloned | none | | 7, 7 |
| `Grace` | professional | female, british, conversational | calm | 6, 6 |
| `Arthur - Calm Storyteller` | professional | male, en-british, conversational | | 1, 1; shown as "Arthur" |
| `Frank` | premade | male, american | | 5, 5 |
| `Edgar` | premade | male, british, conversational | calm | 4, 2 |
| `Dev` | professional | male, american, conversational | calm | 3, 4 |
| `Colin` | generated | male, British | a deep voice | 2, 3 |
| `Tom` | professional, ended yesterday | male, british | calm | left out |

**Picking.** `pick()` gets the list. The voice in use comes first in it, so that a new key keeps the voice as long as the account has it; then come the others, the best first. It asks the first for the sample of 7.2 without playing it, and if that voice is gone, the next, at most three. The first that works is saved with its name and used from the next reply on. Jarvis picks by itself in the thread `voice-choice` when its voice is gone, and when there are an address, a key and `"auto"` but no `voice_id`: at the start, and again with any sentence outside a rest, which Piper says. The panel does it after a new key. No voice id stands in the code, and nothing in the owner's account is ever changed.

**A voice is gone** when it fails with `voice_gone`, or with `refused` in the modest form too, whatever the code: many voices end on 31 December, and how ElevenLabs will put that isn't known. Piper takes over that reply, and `voice-choice` starts, leaving out every voice that has failed since the start. If three fail or none is left, it is `no_voice`, or `refused` if that was the last failure, and speaking rests until the next start. If the list or a sample fails for any other reason, that reason counts for speaking, and the first sentence after its rest starts `voice-choice` again. What the owner chooses meanwhile wins.

## 6. When something goes wrong

`reason_of()` looks at `detail.code`, `detail.status` and `detail.type` one after the other, as far as they are text, and takes the first that is in the table: today `code` can be a general `unauthorized`, while `status` holds the exact one. The words come from `detail.message`. `detail` can also be a list (words from the first `msg`) or a text, and the body may not be JSON at all. The code decides. Only when none is in the table, words with "missing the permission" mean `no_permission`, and otherwise the HTTP status counts. For a 401, `unauthorized`, `sign_in_required`, `needs_authorization` and the type `authentication_error` count as no code; `type` is only looked at when there is neither a `code` nor a `status`.

| Reason | Codes | Status | Repeat | Rest | Rests |
|---|---|---|---|---|---|
| `offline` | no connection, or it broke off | | once, after 0.3 s | 60 s | both |
| `timeout` | a limit of section 3 or 4 is over; `too_slow()` | | none | 60 s | that use |
| `busy` | `rate_limit_exceeded`, `concurrent_limit_exceeded`, `too_many_concurrent_requests`, `system_busy` | 429 | once, after 0.3 s | 60 s | that use |
| `server` | | 3xx, 5xx, any other | once, after 0.3 s | 60 s | that use |
| `bad_key` | `invalid_api_key`, `missing_api_key` | 401 without a code | none | until the next start | both |
| `no_permission` | `insufficient_permissions`, `missing_permissions` | | none | until the next start | that use |
| `no_credit` | `insufficient_credits`, `quota_exceeded` | 402 | none | 1 hour | both |
| `voice_gone` | `voice_not_found`, `invalid_voice_id`, `voice_access_denied` | 404 when speaking | none | section 5 | |
| `too_long` | `text_too_long` | 413 | none | none, and no notice: just the rest of this reply goes to Piper | |
| `no_model` | `unsupported_model`, `model_access_denied` | | speaking: once, with `text` only. When that brings it again, and for listening, it counts as `refused`. | none | |
| `bad_answer` | section 3; a listening answer that isn't JSON with a `text` | | once: speaking without `/stream`, listening in the modest form | until the next start | that use |
| `refused` | all others, also with a 401 | 400, 403, 422 | once, in the modest form | speaking: section 5. Listening: until the next start | that use |

- The three changes (modest form, `text` only, no `/stream`) then stay until Jarvis ends or a new key is saved. A sentence can need more than one of them, but never more time than section 3 allows. If the time runs out during a repeat, the reason before it counts.
- The 60 s double with every further failure in a row, up to 15 minutes; a success sets them back. A new key or a choice in the panel ends every rest. During a rest nothing is sent for that use.
- An *outage* lasts from a failure that causes a rest to the next success of that use. It has one notice, which appears at its start, isn't shown again for later sentences or a failed new try, and goes with it. Its id is `elevenlabs-speak`, `elevenlabs-hear`, or `elevenlabs` for both. The notices for `no_model` and a new voice have the id `elevenlabs-news` and stay until they are dismissed. None is spoken. What the panel's own requests bring causes rests as usual, but is told in the panel instead of a notice. SPEC 10.2's `voice`, and `listen` because of Whisper, only appear when ElevenLabs can't do the job either.

`{instead}` is "speaks with its built-in voice", "listens on this PC", or for both "speaks and listens without it". `{what}` is "turn text into speech", "turn speech into text" or "read your voices". The buttons "Open the voice panel" and "Choose a voice" have the new `action` `voice_panel`, which calls `open_voice_panel()`; the others are `link`.

| Reason | Text | Button |
|---|---|---|
| `offline`, `timeout`, `busy`, `server` | "ElevenLabs {can't be reached / is answering too slowly / is getting too many requests from your account / has a problem on its side}, so Jarvis {instead} for now. It tries again by itself." | |
| `bad_key` | "ElevenLabs no longer accepts your key, so Jarvis {instead}. Create a new key and paste it in the voice panel." | Open the voice panel |
| `no_permission` | "Your ElevenLabs key isn't allowed to {what}, so Jarvis {instead}. Allow it on the ElevenLabs key page and start Jarvis again, or paste another key in the voice panel." | Open the voice panel |
| `no_credit` | "Your ElevenLabs account has no credit left, or its plan doesn't include this, so Jarvis {instead}. Check your plan on the ElevenLabs site. Jarvis tries again every hour." | Open ElevenLabs: `https://elevenlabs.io/app` **[assumed]** |
| `bad_answer` | "Jarvis can't use what ElevenLabs sends back, so it {instead} until the next start." | |
| `refused` | "ElevenLabs turned Jarvis's request down, so Jarvis {instead} until the next start. ElevenLabs says: {words}" (without words, the last sentence is left out) | |
| `no_voice` | "Your ElevenLabs account has no voice that Jarvis can use, so Jarvis {instead}. Add one from the voice library, then open the voice panel." | Open the voice library |
| `no_model`, once `text` only has worked | "ElevenLabs doesn't offer your account the model {voice_model}, so it uses its standard one. You can change voice_model in data\settings.json." | |
| the voice was gone, and a new one works | "ElevenLabs no longer lets Jarvis use the voice {old}, so Jarvis has picked {new}." | Choose a voice |
| `voice_gone`, or `refused`, for a sample in the panel | "ElevenLabs doesn't let Jarvis use this voice. Choose another one. ElevenLabs says: {words}" (without words as above) | |

## 7. The window

### 7.1 Status line

Order: time, battery, CPU, memory, voice, cost. The new quiet button `#voice-name` (20 px high, at most 200 px wide, 130 px in the narrow layout, cut with "…") says "Voice: {voice_name}" when there are an address, a key, `voice_service` = `"auto"` and a voice, and no outage of speaking; "Voice: ElevenLabs" if the voice has no name; and otherwise "Voice: built-in". Its title is "Choose Jarvis's voice". It comes after Stop in the Tab order, and is disabled while a card is open or a countdown runs, because the panel would cover them; one that is only planned (SPEC 7.8) doesn't count. The cost is labelled "Claude, estimated", with the title "What Claude has cost since Jarvis started. ElevenLabs isn't included."

### 7.2 The voice panel

`#voice-panel` covers the window like the key panel, with the same measures, colours and behaviour, and it scrolls. Esc closes it, and so do a card and the key panel when they open, and a countdown when its 30 seconds begin. It opens from the status line, from notices, and by itself after the key panel has closed with a Claude key in place, if `voice_url` isn't None, there is no ElevenLabs key and `voice_service` is `"auto"`. Exact texts:

```text
Jarvis's voice
[without a key, or after "Use another key"]
ElevenLabs can give Jarvis a more natural voice. That needs a key from your ElevenLabs account. Without one, Jarvis keeps its built-in voice.
1. Open the key page, sign in and create a key. If you are asked what it may do, allow text to speech, speech to text and reading voices.
2. Copy it straight away. The page shows it only once.
3. Paste it here and save.
[Open the key page]   Your ElevenLabs key: [password field, "Press Ctrl+V to paste it"] [Save key]
[with a key]   Up to 8 rows: ( ) {name} {about} [Listen]     [Open the voice library] [Use another key]
[always, small]
With ElevenLabs, what you say after "Hey Jarvis" or while Jarvis waits for your answer goes to ElevenLabs as sound, and so does the text Jarvis reads aloud. ElevenLabs keeps both in the history of your account. Until "Hey Jarvis", nothing you say leaves this PC.
It uses the credit of that account, and a free account may not be enough. You have to be 18 or older. The key is kept in a file on this PC and is only ever sent to ElevenLabs.
[with a key: Use the built-in voice]  [Done, or without a key: Skip for now]
[without a key, small] You can also do this later: press "Voice: built-in" at the bottom of the window.
```

The rows are radio buttons with the best 8 voices; the voice in use takes the last place if it isn't among them. Names go through `textContent` inside `<bdi>`. Fixed ids: `voice-name voice-panel voice-title voice-open voice-key voice-save voice-status voice-list voice-library voice-change voice-built-in voice-done`.

`save()`: `clean_voice_key()` removes what `clean_key()` removes, and `ELEVENLABS_API_KEY=` at the front. Then the old `.env` is kept in memory, the key is written, the field is emptied, and the panel shows `busy` "Checking the key...". The job asks for the voices with a client of its own for the new key. Unless that brings `bad_key` or `no_permission`, `set_key()` puts the key in use. If the voices came, `pick()` and `may_hear()` follow. `may_hear()` is only false for `bad_key`, `no_permission` and `no_credit`, because what silence brings back otherwise isn't known; listening then rests as in section 6, without the notice.

| Result | `.env` | `kind` and message |
|---|---|---|
| begins with `sk-ant-` (it is sent nowhere) | unchanged | `error` "That's a Claude key. ElevenLabs has a key of its own. Copy it on the ElevenLabs key page and paste it here." |
| not `^[A-Za-z0-9_-]{20,200}$` | unchanged | `error` "That doesn't look like an ElevenLabs key. The key page shows a key only once, so if you can't see yours any more, create a new one there and paste it here." |
| `.env` can't be written | unchanged | `error` with the text of the `SaveError` |
| `bad_key` | as before | `error` "ElevenLabs didn't accept that key. Copy the whole key and try again, or create a new one." |
| `no_permission` for the voices | as before | `error` "That key isn't allowed to read your voices. On the key page, allow text to speech, speech to text and reading voices, then paste the key here again." |
| any other problem with the voices | new key, in use | `error` "The key is saved, but Jarvis couldn't check it. " and the text of section 6 |
| no voice | new key, in use | `error` "The key works, but your account has no voice that Jarvis can use. Add one from the voice library, then open this panel again." |
| `pick()` finds no voice that works | new key, in use | `error` "The key works, but Jarvis can't speak with it. " and the text of section 6 |
| all well | new key, in use | `ok` "The key works. Jarvis now speaks as {name}.", and the sample is played. If `may_hear()` is false, also " Listening stays on this PC, because ElevenLabs doesn't allow it with this key." |

| Action | What happens |
|---|---|
| open with a key | `busy` "Getting your voices...", then the rows; or `error` with the text of section 6 and no rows |
| Listen | `busy` "One moment...", then `Speaker.play()` with "Hello, I'm Jarvis. What can I do for you?" in that voice; `error` with the text of section 6. Kept in memory until the panel closes, so a second time costs nothing. With the voice switched off nothing is sent: `info` "The voice is switched off. Close this panel and press the Voice button first." |
| choose a row | used at once and saved, with `voice_service` `"auto"`: `ok` "Jarvis now speaks as {name}." |
| Use the built-in voice | `voice_service` becomes `"built-in"`, for speaking and listening; the key stays: `info` "Jarvis now speaks with its built-in voice and listens on this PC. Nothing goes to ElevenLabs." |
| Done, Skip for now, Esc | closes the panel, ends its jobs and a sample that is playing |

### 7.3 Messages

| Event | Fields | What the page does |
|---|---|---|
| `voice_used` | `text`, `can_open` | the text of `#voice-name`; without `can_open` it is disabled. Sent at the start and on every change. |
| `voice_panel` | `open`, `has_key`, `message`, `kind`, `voices`: list of `{id, name, about}`, `chosen` | shows 7.2. `kind` as in `key_panel`; while it is `busy`, Save key and Listen are disabled. `chosen` is "" with the built-in voice. |

| Method | Checked for | Leads to the `App` command of the same name |
|---|---|---|
| `open_voice_panel()`, `close_voice_panel()`, `use_built_in_voice()` | | |
| `open_voice_page(which)` | `key` or `library` | opens `https://elevenlabs.io/app/developers/api-keys` or `https://elevenlabs.io/app/voice-library` |
| `save_voice_key(key)` | text of at most 500 characters | |
| `choose_voice(id)`, `hear_voice(id)` | text of at most 64 characters | only an id among the rows shown counts |

## 8. Settings, key, switch, check, log

| Setting | Allowed | Default | Meaning |
|---|---|---|---|
| `voice_service` | `"auto"`, `"built-in"` | `"auto"` | `auto`: ElevenLabs when there is a key; `built-in`: never |
| `voice_id` | `^[A-Za-z0-9_-]{0,64}$` | `""` | the ElevenLabs voice; empty: Jarvis picks one |
| `voice_name` | text of at most 40 characters | `""` | its name, for the status line |
| `voice_model` | `^[a-z0-9_.-]{1,64}$` | `"eleven_flash_v2_5"` | the ElevenLabs model that speaks |

The panel sets the first three, and they count at once. For the two that are empty by default, the notice of SPEC 9.2 ends with "Jarvis picks one itself." `voice_speaker` stays the number of the built-in voice.

**Key.** `ELEVENLABS_API_KEY` has its own line in `.env` and is read only from there. A Windows variable of that name is ignored: sound mustn't leave the PC before the owner has seen the panel. `.env` is blocked for reading and children get only the listed variables (SPEC 5.4, 5.7), so nothing changes there. `find_key()` and `save_key()` pass every key they handle to `hide()`. `redact()` also turns `sk_` followed by 20 or more letters and digits, at the start of a word, into `sk_[removed]`, and `looks_secret()` knows the same form. That form is **[assumed]**; `hide()` doesn't depend on it.

**Switch.** `JARVIS_ELEVENLABS_URL`: an http or https address used instead of `https://api.elevenlabs.io`. When `JARVIS_BASE_URL` is set and this one isn't, `voice_url` is None: ElevenLabs is off as if there were no key, the panel doesn't open, and `can_open` is false. So no trial run can reach the real service.

**`--check`** gets the item `ElevenLabs` after `Key`. It only asks for the voices. `OK` "It accepts the key and offers {n} voices."; `PROBLEM` with the text of section 6; `NOT CHECKED` "No key, so Jarvis speaks and listens without it.", or "The built-in voice is chosen.", or "Switched off for this test run."

**Log.** One `voice` line per request: `use`, `status`, `reason`, `form` (`full`, `modest`, `text`), `whole`, `content` (the content type), `first` and `seconds`; for listening also `mean` and `lowest`; for a failure ElevenLabs's `request_id`, and if none of its codes is in the table of section 6, `code` and `word`: `detail.code` and `detail.status`, or `?` for what isn't made of `a-z0-9_-` or is longer than 40 characters. These answer most of section 12 at the owner's first use. Never the key, a text or a voice's name.

## 9. The fake ElevenLabs

`tests\fake_elevenlabs.py`: only the standard library, nothing from `jarvis`. As a program: `--port {n} --write-env {folder}` adds its key to the `.env` there (after the fake Claude has written its own), prints `ready {url}`, and takes `POST /test/plan` with `{"use": "speak", "plays": ["busy"]}`, `GET /test/requests` and `GET /test/violations`.

```python
class FakeElevenLabs:                                   # start() and stop() as in FakeClaude
    url: str; key: str                                  # "sk_" and 48 characters from 0-9 a-f
    requests: list[dict[str, Any]]                      # {"use", "path", "query", "headers", "body", "file", "status"}, in order
    violations: list[str]; hung_up: int; most_at_once: int      # hung_up: answers the client left before their end
    voices: list[dict[str, Any]]                        # to begin with, those of the table in section 5
    def plan(self, use: str, *plays: str) -> None       # one play per request, then normal again
    def hears(self, *texts: str) -> None                # what the next listening requests give; otherwise "What time is it?"
    def sound(self, number: int) -> bytes               # the whole sound of the speaking request with this number
```

A normal speaking answer for request n is a tone of 300 + 100 * (n % 12) Hz at a fifth of full loudness, 50 ms per character, in chunks of 1,001 bytes, ten times as fast as it plays, without a content type. So a test can tell ElevenLabs from Piper and one sentence from another. A normal listening answer has `words` with `spacing` between them and a `logprob` of -0.05.

It refuses with a 4xx and notes a violation when: the key is missing, wrong, or anywhere but in `xi-api-key`; the address, method, a parameter or a field isn't in sections 3 to 5; `text` is empty or over 1,000 characters; `previous_text` isn't the `text` of an earlier speaking request; raw samples have an odd number of bytes, fewer than 3,200, or begin with `RIFF`; a wav file isn't 16,000 Hz, mono, 16 bits. More than two speaking or two listening requests at the same time for over 1 s are a violation too.

| Play | Answer | Expected |
|---|---|---|
| `gone` / `late` / `stall` / `cut` | closed without an answer / first byte after 8 s / half the sound, then nothing / half the sound, then closed | `offline` / `timeout` / `timeout` / `offline` |
| `drip` | the sound at half the speed it plays at | `too_slow()` |
| `empty`, `sse`, `mp3`, `wav`, `hiss` | 200 and nothing; `data: {`...; `ID3`...; a wav file; random bytes | `bad_answer` |
| `busy` / `broken` / `moved` | 429 `concurrent_limit_exceeded` / 500 with an HTML page / 307 to `/elsewhere` | `busy` / `server` / `server`, and nobody asks for `/elsewhere` |
| `bad_key`, `no_permission`, `no_credit`, `voice_gone`, `too_long`, `model`; `old_permission`, `old_credit` | 401, 403, 402, 404, 400, 400 with the first code of section 6, in the present shape; 401 in the older one with `missing_permissions`, `quota_exceeded` | the reason |
| `field` / `unknown` | 422 with a list / 401 with `unusual_activity` and the message "Please contact us." | `refused` |
| listening: `silence`, `laugh`, `unsure`, `bare`, `page` | empty text; "(laughter)" as `audio_event`; `logprob` -2; only `text`; an HTML page with 200 | section 4; `page` is `bad_answer` |
| voices: `none`, `pages` | an empty list; three pages | `no_voice`; all of them |

## 10. Checks

Marks as in SPEC 12. After each check, `violations` of both fakes must be empty. Rests and limits may be shortened through their constants.

| No. | Do | Pass when |
|---|---|---|
| H1 | Only `JARVIS_BASE_URL` set, an ElevenLabs key in `.env` and one in Windows; start, save a Claude key, a spoken request | nothing connects to anything but the fake Claude; `#voice-name` says "Voice: built-in" and is disabled; no voice panel |
| H2 | `.env` with `OTHER=1`, a Claude key and Windows line ends: add, replace and restore the ElevenLabs key | only its own line changes, byte for byte |
| H3 | Search all logs, events, requests to the fake Claude and `child_environment()` for the key; log an error that contains it; `read_file` on `.env` | found nowhere; `[removed]`; blocked |
| H4 | `reason_of()` with every code and status of section 6 in the present shape, the older one, a list, a text, HTML and nothing | the reason of the table, never an exception |
| H5 | `best_voices()` with the table of section 5 on 24 December 2026 and 1 January 2027; `labels` null, a number as the name, an entry that is a text | the places of the table; no exception |
| H6 | A reply of four sentences | four requests in order, one at a time, with the right `previous_text`; the output is exactly the four sounds of the fake |
| H7 | A sentence of 3 s that takes 1.5 s to arrive | sound is in the output at most 0.5 s after the first 0.25 s of it were sent, and before the fake has finished |
| H8 | Stop during `late`, during `stall`, and in the middle of a sentence | silent within 0.5 s; `hung_up` rises within 1 s; Piper says nothing; no notice; the next reply speaks with ElevenLabs |
| H9 | Every play that fails, for sentence 2 of 3 (twice in a row where there is a repeat) | sentence 1 as a tone, 2 and 3 by Piper, each whole and in order; requests, notice and rest as in section 6. After `cut` and `stall` in a sentence being heard: its beginning as a tone, then all of it by Piper. After `drip`: 1 and 2 as tones, 3 by Piper. |
| H10 | The plays with a repeat, once each | all three sentences as tones, no notice (but that of `no_model`); the repeat goes without `/stream`, or in the modest form, or has only `text`, and so does everything after it; none of the wrong sound is in the output |
| H11 | `gone` for every request while ten sentences are spoken, then normal again | one notice, and the status line says built-in; nothing is sent during a rest; the second rest is twice as long; a reply in which a rest ends goes on with Piper; the one after it is ElevenLabs, the notice goes, and the status line has the name again |
| H12 | SPEC E1, E2, E4, E5 and E6 with both fakes | as there; one listening request per recording, holding exactly its samples; Whisper isn't asked |
| H13 | Listening: `late`, `busy` twice, `page` twice, `field` twice, `no_permission`, fake off; Stop and mic off during `late` | Whisper gets the same samples within the limit, the request is answered, notice as in section 6; after Stop and mic off no request follows and Whisper isn't asked |
| H14 | Listening: `bare`; `silence`, `laugh`, `unsure` | the text is used; Whisper's words are used, and after the third in a row `bad_answer` counts |
| H15 | A new ASK card each time, and "Yes." with a `logprob` of -0.05; -0.5; none; after `silence`; with 3 speech frames; "Yes, but wait"; the card of a script and "Yes." | approved; four times "Sorry, was that a yes or a no?"; declined; approved |
| H16 | With a key: 30 s of talk without "Hey Jarvis"; a reply with the voice switched off; a cough of 1 speech frame | no request at all |
| H17 | `voice_gone`, and `unknown` twice, during a reply; the same when the next voice fails too; when the next three do; when the list can't be had | Piper ends the reply; the next reply has the best voice that works, and settings, status line and notice show it; no notice names a voice that failed; `no_voice` or `refused`; tried again after the rest |
| H18 | Every row of the two tables in 7.2 | word for word; `.env` byte for byte; the Claude key never reached the fake; a second Listen sends nothing |
| H19 | First run: save the Claude key, skip; the same with an ElevenLabs key there; open from the status line; Esc; a card while it is open | opens by itself, and nothing was sent; stays closed; opens; closes; closes and the card can be answered |
| H20 | "Use the built-in voice", a spoken request, a restart, then choose a voice | nothing is sent until the choice, but for the list; still built-in after the restart |
| H21 | The panel with 8 names of 40 characters, one of them `<img src=x onerror=alert(1)>`, and the status line with "82%, charging", "100%", "under $0.01" and a long name, at the sizes of F1 | looked at; F1, F2, F4 and F7 hold; the name is only text |
| H22 | The 7 new methods with wrong arguments, and an id that isn't in the rows; wrong values for the 4 settings; the file edited by hand while Jarvis runs, then a voice chosen | nothing happens; notices; the edit is still there |
| H23 | `--check` without a key, with it, and with `bad_key`; `import jarvis.app` in a new process; close the window during `late`, speaking and listening | the texts of section 8, codes 0, 0, 1; `httpx2` isn't loaded; the process ends within 5 s |
| H24 | Copies of the models without Piper; without Whisper | with ElevenLabs both work and no notice shows; when it fails, the notices of SPEC 10.2 |
| H25 | **[owner] [key] [speakers]** Paste the key; listen to three voices; ask for something with a price, a time and a date | the panel says that it works; the numbers are read properly. Write down from the log: `status`, `form`, `whole`, `content`, `first`. |
| H26 | **[owner] [key] [mic] [speakers]** Five spoken requests; five "Yes.", five "No." and five coughs at a card; "Stop." while it works | no cough approves; write down `mean` and `lowest` of each, and the time from the last word to the first sound |
| H27 | **[owner] [key] [mic] [speakers]** Ten minutes of replies at normal volume, five interruptions with "Hey Jarvis"; Wi-Fi off in the middle of a long answer, and on again after a minute | its own voice never wakes it; the built-in voice says the rest; the notice comes and goes; write down how many interruptions work |

## 11. README (stays under 120 lines) and SPEC 10.5

New section after "What to say":

```markdown
## A better voice with ElevenLabs

Without it, Jarvis speaks with a voice that is built in. With a key from ElevenLabs it sounds more natural, and ElevenLabs also turns what you say into text. Click "built-in" beside "Voice" in the System box, press "Open the key page", sign in and create a key. If you are asked what it may do, allow text to speech, speech to text and reading voices. Copy the key straight away, because the page shows it only once. Then paste it into Jarvis and save. Jarvis picks a voice and says hello. In the same place you can listen to other voices or go back to the built-in one.

- It uses the credit of your ElevenLabs account. By the price list of 24 December 2026, a minute of speech costs about 4 US cents and an hour of listening 20. The free plan may not be enough; the smallest paid one costs 6 dollars a month. You have to be 18 or older.
- What you say after "Hey Jarvis", or while Jarvis waits for your answer, goes to ElevenLabs as sound, and so does the text Jarvis reads aloud. ElevenLabs keeps both in the history of your account. On its site, under "Data use", you can forbid it to learn from them.
- Some voices stop working on 31 December 2026. If yours is one of them, Jarvis picks another and tells you.
- If Jarvis suddenly sounds different, ElevenLabs couldn't be used and the built-in voice has taken over. A message in the window says why.
```

Changed, because they would be wrong now (the first also in SPEC 10.5):

- "Sound never leaves this PC and is never saved. The words you say after that are turned into text here, and only the text is sent." becomes "What you say after that is turned into text here and only the text is sent, unless you use ElevenLabs (see above). Jarvis never saves sound."
- "Your key is kept ... only ever sent to Anthropic." becomes "Your keys are kept in the file `.env` in this folder. The Claude key is only ever sent to Anthropic, the ElevenLabs key only to ElevenLabs."
- "... an estimate of what this session has cost." becomes "... an estimate of what Claude has cost in this session. ElevenLabs isn't included."
- Settings: `voice_speaker` is "The built-in voice, ..."; new row `voice_model`: "The ElevenLabs model that speaks. Leave this as it is." Below the table: "The window sets the others."

## 12. What is assumed, the riskiest first

| | Assumed | If it is wrong |
|---|---|---|
| 1 | The owner's plan may use the API | `refused` or `no_credit`: Piper and Whisper, with ElevenLabs's own words in the message |
| 2 | The limits -1.0 and -0.3 for Scribe's `logprob` fit | too strict: Whisper decides, or Jarvis asks again. Too loose for a yes: the frame count and the whole phrase still guard it. H26 measures them. |
| 3 | Scribe copes with a recording that begins in the middle of "Hey Jarvis" | an odd first word in the request, or Whisper decides |
| 4 | The loudspeaker playing an ElevenLabs voice wakes Jarvis no more often than Piper does | false interruptions; measured only for Piper. H27. |
| 5 | The first sound arrives within 3 s on the owner's connection | the built-in voice, and the notice `timeout` |
| 6 | `/stream` gives raw samples; `text` and `model_id` are enough for speaking, `model_id` and a wav file for listening | without `/stream`; then Piper or Whisper with a message |
| 7 | A new account has a voice that works through the API, and the labels use the words of section 5 | the notice with the voice library; a less fitting voice, which the owner can change |
| 8 | The voices that end are among the `premade` ones, and none of them is listed after 31 December | Jarvis picks another voice, up to three times |
| 9 | The older codes still exist; a key has 20 to 200 letters, digits, `_` or `-`; `https://elevenlabs.io/app` leads to the account | another message of section 6; the key can't be saved; the button doesn't help |
