# Feature 0b: hearing "Hey Jarvis" while Jarvis talks

Version 1.0.1. It comes after the first version has passed, before ElevenLabs, because it is small and changes nothing that the owner sees. Everything in `SPEC.md` stays as it is unless this file says otherwise.

**Why.** In a laptop the loudspeakers are closer to the microphone than the owner is, so Jarvis's own voice covers the name. The first version finds "Hey Jarvis" in 6 of 24 recordings when its voice arrives 8 dB louder than the owner's, and then the owner can only press Stop or Esc. And about once in a minute and a half it takes its own voice for the name, and interrupts itself. Now Jarvis takes its own voice out of what the microphone hears before anything else listens.

**What it doesn't do.** Other sounds stay: music, a video, somebody else talking. Without a loudspeaker (headphones) there is nothing to take out, and nothing changes.

## 1. Files

| File | What changes |
|---|---|
| `voice/echo.py` | new: `OwnVoice`, `EchoFilter`. Written and measured by the orchestrator, in `scratchpad\dev\prepared\jarvis\voice\echo.py`. Copy it; changes to its numbers need new measurements |
| `voice/devices.py` | both devices get the one `OwnVoice` (section 3) |
| `voice/call.py` | new: whether Whisper finds a call in the last 2 s (section 4) |
| `voice/engine.py` | the threshold over its own voice, and a second look at short recordings (section 4) |
| `app.py` | makes the `OwnVoice` and gives it to `make_microphone()` and `make_loudspeaker()` |
| `README.md` | the sentence about interrupting (section 6) |

## 2. How the voice is taken out

`EchoFilter` learns how what is played arrives in the microphone, and subtracts that. It is a Kalman filter in the frequency domain: 20 blocks of 16 ms, so it knows 0.32 s of the room. While somebody else speaks, the error is large compared with what it expects, so it hardly learns, and nothing of that voice is lost.

It only subtracts. The well-known canceller of WebRTC (in the package `livekit`, 10.9 MB) also suppresses what is left, and that takes away so much of the owner's voice that the name was found no more often than without it **[tested]**.

`OwnVoice` brings the two streams together:

- **Time.** The loudspeaker reports its samples with the time at which they will be heard, the microphone its frames with the time at which they were spoken. Each stream then goes by the count of its samples, because Windows' times jump about by some milliseconds.
- **Finding the place.** Each time that a stream is opened, the two are apart by another few milliseconds, and then all that the filter has learned would be wrong. So after 1 s with sound, `OwnVoice` looks for its voice in what was heard: near its place with the help of the room that it knows already, otherwise by the straight way from the loudspeaker to the microphone, from half a second too early to a whole second too late. When it finds nothing, it looks again after twice the time.
- **As long as the place isn't known, nothing is taken out.** With headphones it is never found, so the owner's voice isn't touched. The same holds for frames that would be louder afterwards, such as in the first second after the volume was turned down.
- **A changed volume** is noticed when what is left still resembles what was taken out. Learning alone would need ten seconds for that.
- When nothing has been played for 0.32 s, frames go through untouched and cost nothing.

**[tested]** all of this only in simulated rooms: an echo of 0.35 s, a small loudspeaker that distorts a little, noise of the microphone, 24 recordings of English and Indian English voices and 18 of Hindi ones. The first table is daily use: 14 replies of 5 to 9 s with a pause after each, streams that are apart by up to 15 ms more or less every time, and one call in each reply, by 8 English and 6 Hindi voices. "8 dB" means that Jarvis arrives 8 dB louder than the owner. Found at a threshold of 0.2 (in brackets: false hits):

| Room | Without the filter | With it |
|---|---|---|
| Jarvis as loud as the owner | 5 + 2 | 8 + 5 |
| 8 dB louder | 1 + 1 | 8 + 4 |
| 14 dB louder | 0 + 1 | 7 + 2 |
| 8 dB, times wrong by 150 ms | 1 + 1 | 8 + 4 |
| 8 dB, a long echo of 0.7 s | 2 + 1 | 8 + 3 (2) |
| 8 dB, a microphone that changes its gain by itself | 1 + 1 | 7 + 4 |
| 8 dB, clocks of their own, 50 ppm apart | 1 + 1 | 5 + 2 |
| headphones | 8 + 6 | 8 + 6, untouched |

Where no number stands in brackets, there was no false hit. The row with clocks of their own stands for a USB or Bluetooth loudspeaker: it moves away by 0.05 ms per second, which the filter can hardly follow. In a laptop, both usually have the same clock.

Jarvis talking for 215 s without a pause, a call every 5 s, at 0.2, English of 24 + Hindi of 18 (in brackets: false hits, most of them within 2.5 s after the owner's own words):

| Room | Without the filter | With it |
|---|---|---|
| 8 dB louder | 6 + 1 | 23 + 15 |
| 8 dB, the volume changes between 30% and 100% every 20 s | 10 + 6 | 23 + 12 (3) |

Its own voice alone, 169 s of other sentences: without the filter it was taken for the name twice (0.44 at "I can't open", 0.31 at "on Tuesday I write"), with it not once at 8 dB and once at 0 dB (0.37).

It needs 7 to 13% of one core while Jarvis talks, and 1.3 MB.

## 3. The devices

`make_microphone(env, own_voice)` and `make_loudspeaker(env, own_voice)`. The wav files of a trial run don't use it.

- `DeviceLoudspeaker._fill()` ends with `own_voice.played(out[:, 0], t)`. `t` is `when.outputBufferDacTime`, or `time.perf_counter()` when that is 0. Silence is reported too.
- `DeviceMicrophone._take()` keeps `time.perf_counter() - FRAME_SECONDS` next to each frame, and `read()` returns `own_voice.take_out(frame, that time)`. So the filter works on the thread `voice`, never on PortAudio's. PortAudio's own times don't help here: for a stream that only records, its MME part leaves them at 0.
- Both clocks are the same: PortAudio's was 0.00 ms away from `time.perf_counter()` **[tested on this laptop]**. What is missing in these times, such as the way through Windows, is found by the search.
- `own_voice.start_again()` is called whenever one of the two streams has been opened, and when `status` says `output_underflow` or `input_overflow`.
- `played()` copies what it is given. `out` belongs to PortAudio.

## 4. The engine

- While Jarvis speaks, the last four scores are added up. At 11 times `wake_threshold` together (3.3 with the default of 0.3) it was the name. Where they only reach the threshold, it may have been: then Whisper gets the last 2 s (`voice/call.py`), 3 frames later and, if it doesn't find the name, 6 frames later. It counts as a call when "Hey" has a probability of at least 0.03 as the first word, or "Jarvis" one of at least 0.0005 behind it or as the first word. While Whisper is missing, and while a window is open, 3.5 times the threshold has to do, as before.

  Whisper has to get its usual 30 s, most of them empty. With 2 to 4 s it no longer heard the name in what is left after the filter. A look takes about 1 s on one core, and the owner's words wait in the microphone's queue meanwhile.

  **[tested]** in the simulated room, Jarvis 8 dB louder, with the engine's own rule and the same Whisper model:

  | | 3.5 times the threshold | with Whisper |
  |---|---|---|
  | 195 calls, some of them used to choose the numbers | 138 found | 164 found |
  | of these, 91 new calls that weren't | 63 found | 76 found |
  | its own voice, 58 min | 10 false hits | none |

  Hindi voices gain the most, and are still missed most often. In 52 minutes of its own voice "Hey" stayed below 0.004 and "Jarvis" below 0.00003.
- After a hit over its own voice, the recording begins 4 frames before the hit, and by as many frames earlier as the look at the call has taken beyond the first. The window also keeps the 10 frames before that. If Whisper's text isn't a spoken stop and the recording has at most 15 speech frames (1.2 s), Whisper gets it once more, from the 14 frames on. If that is a spoken stop after `after_name()`, it counts. Otherwise the first text is used. But if its `avg_logprob` is below -0.5, it may have been a "stop" all the same, and sent to Claude it would begin a request that nobody has made: then the chime sounds and a new window opens, as after the name alone. By then Jarvis is silent, and what is said now counts as always. **[tested]** with 46 short calls over its own voice by 9 voices: of 7 "stops" that came out as something else 6 get the chime, and so do 4 of 5 commands that were misheard; 2 of 4 that were right have to be said again.

  **[tested]** the whole way, with Jarvis 8 dB louder: the name was found in 32 of 36 recordings of "stop", "stop it" and "cancel that"; the stop was understood in 20 of the 32 from 3 frames, in 14 from 14, in 25 from one of both.
- SPEC 7.1's rule for its own name stays: no hit while the sentence contains "jarvis", and 1 s after.

## 5. The log

When Jarvis has finished speaking, the engine writes one line, on its own thread, because `summary()` belongs to it: `own-voice left=-15 offset=38 found=yes`: the most by which the voice was reduced during 1 s, in dB, where the streams are apart, in ms, and whether the place was found. `OwnVoice.summary()` gives these three and begins again. So the first real use shows how well it works on this PC.

## 6. README

The README says: "To interrupt, say "Hey Jarvis" or "Hey Jarvis, stop". While Jarvis is speaking it doesn't always hear you. The Stop button and the Esc key always work." The middle sentence becomes: "While Jarvis is speaking it hears you most of the time, better after its first sentences."

## 7. Checks

Group P. A "room" is a stand-in for PortAudio that delivers both callbacks: what the loudspeaker gets comes back into the microphone through an echo of 0.35 s, 8 dB louder than the owner's recording, with the times off by a constant, a new error of up to 15 ms at every opening, and 3 ms of jitter.

| No. | Check | Expected |
|---|---|---|
| P1 | `EchoFilter`: 20 s of its voice through a room, nobody else | from second 10 on at most a fifth of the amplitude is left |
| P2 | `OwnVoice` with headphones (no echo) and the owner's recordings | what comes out is what came in; the place isn't found |
| P3 | `OwnVoice` with sound that is heard 0, 60, 200, 450, 900, -100 and -400 ms later than its times say | the place is found at the first search, within 1 ms |
| P4 | Six replies with pauses, the loudspeaker opened anew each time | the place is found in every one; from 1.2 s after its start on, at most half of the amplitude is left in the first one, while the filter still learns the room, and at most a third in every later one |
| P5 | Volume from 30% to 100% in the middle of a reply, and back | after 5 s at most a third of the amplitude is left; no frame is louder than it was |
| P6 | The room with real devices' classes and the real engine: 14 replies, the owner calls once in each | the name is found in at least 10, and without `OwnVoice` in at most 5; no hit without a call |
| P7 | "Hey Jarvis, stop." over a reply, 11 recordings | at least 6 stop it |
| P8 | `output_underflow` in the middle of a reply; 31 ms of sound lost without a word; callbacks up to 150 ms late in every third second; the microphone switched off and on; the PC asleep for an hour (times jump); a clock that goes back | the place is found again within 3 s with sound, or is kept; no exception; no frame is louder than it was |
| P9 | Nothing played, or only silence | frames come out as the same objects; the filter isn't called |
| P10 | Time and memory | under 20% of one core at 1 GHz while Jarvis talks, under 10 MB |
| P11 | **[owner] [mic] [speakers]** E18 again: 5 interruptions at normal volume | how many work is written down, with the line `own-voice` from the log |
