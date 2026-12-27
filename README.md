# Jarvis

Jarvis is an assistant for this PC. You talk or type to it, and it answers out loud and on screen. It can look things up on the web, open apps and files, find and tidy files, set reminders, remember what you tell it, run scripts, and build new skills when something is missing. It thinks with Claude, the AI made by Anthropic.

## Start

1. Open the folder `C:\jarviss` and double-click **Start Jarvis** (Windows may show it as `Start Jarvis.bat`). The very first start takes about half a minute, later ones about ten seconds. For an icon on the desktop, right-click the file and choose Show more options, Send to, Desktop (create shortcut). Don't move the file itself, it only works in its folder.
2. The first time, Jarvis asks for a Claude key. Press "Open the key page" (https://platform.claude.com/keys/api-keys), sign in, or sign up if you have no account there, and create a key. Copy it straight away, because the page shows it only once. Then paste it into Jarvis and save. You only do this once.
3. Using Claude costs money, and a new account needs some credit before Jarvis can answer. You add it on the same site, under Billing. A Claude subscription doesn't pay for Jarvis by itself, but Max, Ultra and Team come with monthly API credit, which you claim on claude.ai, in the settings under Billing. The lower right corner of the window shows an estimate of what Claude has cost in this session. ElevenLabs isn't included.

Closing the window ends Jarvis. The conversation is then gone; reminders and what you asked Jarvis to remember stay. While it is minimised, it keeps listening.

Reminders sound only while Jarvis is open and the PC is awake. "Hey Jarvis, start with Windows" makes it open by itself, minimised, whenever you sign in; the same words with "don't" end that.

## What to say

Say "Hey Jarvis" and then what you want, in one breath or after the short chime. Or click the ring and talk: that also works with the microphone switched off, which then opens for this one sentence. After an answer you can carry on for six seconds without saying the name again, up to five times in a row. Typing works at any time. What you type while Jarvis is still busy waits its turn.

- "Hey Jarvis, what's using up my memory?"
- "Hey Jarvis, find the PDF about my lease and sum it up."
- "Hey Jarvis, remind me every weekday at nine to take my tablets."
- "Hey Jarvis, move the photos in Downloads to a new folder called Holiday."
- "Hey Jarvis, remember that I like short answers."
- "Hey Jarvis, write my sister a WhatsApp that I'm running late."
- "Hey Jarvis, build a skill that renames my photos by date."

When Jarvis sums up a document, it names the page, slide or sheet behind each point.

Jarvis can't send a message itself. It shows you the draft, and after your yes it opens WhatsApp or Gmail with the text. You choose the person and press Send.

It calls you "sir". If you'd like something else, say "Hey Jarvis, call me ..." and it remembers.

To interrupt or correct it, click the ring and say what you want instead, or say "Hey Jarvis" or "Hey Jarvis, stop". While Jarvis is speaking it hears you most of the time, better after its first sentences. The ring, the Stop button and the Esc key always work.

| Key | What it does |
|---|---|
| Enter, Shift+Enter | send, new line |
| Esc | "No" to an open question, otherwise Stop |
| Ctrl+Space | talk, like a click on the ring |
| Ctrl+N | new conversation |
| Ctrl+M | mic on or off |

## A better voice with ElevenLabs

Without it, Jarvis speaks with a voice that is built in. With a key from ElevenLabs it sounds more natural, and ElevenLabs also turns what you say into text. Click "Voice: built-in" at the bottom of the window, press "Open the key page", sign in and create a key. If you are asked what it may do, allow text to speech, speech to text and reading voices. Copy the key straight away, because the page shows it only once. Then paste it into Jarvis and save. Jarvis picks a voice and says hello. In the same place you can listen to other voices or go back to the built-in one.

- It uses the credit of your ElevenLabs account. By the price list of 24 December 2026, a minute of speech costs about 4 US cents and an hour of listening 20. The free plan may not be enough; the smallest paid one costs 6 dollars a month. You have to be 18 or older.
- What you say after "Hey Jarvis", or while Jarvis waits for your answer, goes to ElevenLabs as sound, and so does the text Jarvis reads aloud. ElevenLabs keeps both in the history of your account. On its site, under "Data use", you can forbid it to learn from them.
- Some voices stop working on 31 December 2026. If yours is one of them, Jarvis picks another and tells you.
- If Jarvis suddenly sounds different, ElevenLabs couldn't be used and the built-in voice has taken over. A message in the window says why.

## Hindi and Hinglish

Type in English, Hindi or Hinglish, mixed and in short spellings if you like. Jarvis answers in the same language and letters. To talk with it in Hindi you need ElevenLabs (see above), because what is built in knows only English. Without it, answers in Hindi are only on the screen.

Yes: "haan", "theek hai", "kar do". No: "nahi", "mat karo". Stop: "ruko", "bas", "rehne do". "Band karo" alone also stops Jarvis; to close something, say what: "Chrome band karo". If Jarvis isn't sure, it asks again. The window itself stays in English.

## When Jarvis asks first

Harmless things happen at once: opening apps and web pages, looking for files, setting the volume, making a new text file in your own folders. A web page that Jarvis makes for you needs your yes, and then it opens without another question. A draft for Gmail or WhatsApp needs your yes, too, because its text reaches Google or WhatsApp as soon as the page opens. When you ask about a file in your own folders, Jarvis reads it without asking first.

Anything that could do damage or give something away puts a card on the screen. It shows exactly what is about to happen.

- For most things you can click, type yes or no, or say it.
- Running a script, deleting a folder, building a skill and similar things need a click or a typed yes. A spoken yes isn't enough.
- No answer counts as no.
- Deleted files go to the Recycle Bin. When Jarvis replaces a file, the old version stays in `data\backups`.
- By itself, Jarvis never opens saved passwords, keys or browser data, and never changes anything in the folders of Windows, of your programs or of Jarvis itself.

**A yes is a real yes.** Scripts and skills don't run in a sandbox. Once you have agreed, they can do anything you can do on this PC. If a card doesn't make sense to you, say no and ask Jarvis what it is for.

## Skills

Ask for something Jarvis can't do yet, and it can build a skill for it. Four agents share the work: one plans, one writes the code, one tests it, and one runs it. You see the plan, the code and the tests before anything runs. A finished skill is kept in the `skills` folder, and Jarvis uses it whenever it fits. The first time, the card also offers to always allow it.

Jarvis can't click or type inside other programs.

## What leaves this PC

- The microphone is on from the first start. Until it hears "Hey Jarvis", sound is only checked in memory. What you say after that is turned into text here and only the text is sent, unless you use ElevenLabs (see above). Jarvis never saves sound.
- Anybody in the room can talk to Jarvis, also while the PC is locked: switch the mic off or close Jarvis if that matters.
- What you say and type goes to Anthropic, and so does whatever Jarvis needs for the answer: the text of files it reads, what it remembers about you, results of scripts, and a picture of the screen or the copied text if you agreed to that.
- Anthropic keeps these requests for 30 days. If a safety check declines one, another Claude model may answer it.
- Your keys are kept in the file `.env` in this folder. The Claude key is only ever sent to Anthropic, the ElevenLabs key only to ElevenLabs.

The Mic and Voice buttons switch listening and speaking off. With the mic off, the microphone is really closed.

## Settings

Close Jarvis, open `data\settings.json` with Notepad, change a value, save, and start Jarvis again.

| Name | What it does |
|---|---|
| `effort` | How hard Claude thinks: `low`, `medium`, `high`, `xhigh` or `max`. More takes longer and costs more. |
| `wake_threshold` | From 0.1 to 0.9. Lower it if Jarvis doesn't hear its name, raise it if it wakes up by itself. |
| `voice_speaker` | The built-in voice, a number from 0 to 108. 95 is the usual one, 23 is deeper. |
| `voice_model` | The ElevenLabs model that speaks. Leave this as it is. |
| `languages` | What Jarvis listens for: `both`, `en` or `hi`. Choose one if it often takes one language for the other. |
| `model` | The Claude model. Leave this as it is unless Jarvis tells you otherwise. |

The window sets the others.

## If something doesn't work

- **Jarvis doesn't hear you.** Look at the Mic button. In Windows, open Settings, Privacy & security, Microphone, and let desktop apps use it. If that is right, open Settings, System, Sound, and see whether the right microphone is chosen and its bar moves when you speak.
- **Jarvis says that the account has no credit.** Add some on the Anthropic site, under Billing.
- **You want to use another Claude key.** Delete the old one on the key page. At your next question Jarvis asks for a new one.
- **You want to know what is wrong.** Close Jarvis first. Open the Jarvis folder in File Explorer, click into the address bar, type `cmd` and press Enter. Then copy this line, paste it there and press Enter: `.venv\Scripts\python.exe -m jarvis --check`. It tries every part and prints a line about each.
- **Details for someone who helps you** are in `data\logs`. The key and your conversations are never written there.

## Credits and licences

- The "Hey Jarvis" wake word model comes from openWakeWord. Its licence is CC BY-NC-SA 4.0, so Jarvis is for personal, non-commercial use only.
- The voice is made with piper-tts, which is under the GPL-3.0. The recordings behind it: CSTR VCTK Corpus, University of Edinburgh, CC BY 4.0.
- Speech is understood by Whisper from OpenAI (MIT), through faster-whisper (MIT). Silero VAD (MIT) notices when you stop talking.
