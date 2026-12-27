# Feature 2: Hindi and Hinglish

This file adds to `docs\SPEC.md` and `docs\FEATURE-1-ELEVENLABS.md`; where they differ, this one wins. "SPEC 7.2" and "FEATURE-1 4" are sections there, "section 4" is one here. Everything is written as there, `<!-- exact: NAME -->` blocks and **[assumed]** included.

- *Hinglish* is Hindi in Latin letters, mostly mixed with English. "Hindi" means both, unless the letters matter.
- ElevenLabs understands and speaks Hindi. What is built in, Whisper `base.en` and Piper, knows only English.

**The first version already has part of this** (see the top of SPEC), because the owner writes Hinglish from the first day: sections 3, 5 and 6, "Its name" and case 1 of "Words from Whisper" in section 4, "The built-in voice" in section 7, and of section 2 what these need: `language_of()`, `has_devanagari()`, `Speaker.say()` with `english`, and `on_left_out`. None of it is built again, but three things there were temporary:

- All spoken words were `Input: spoken, English only`. Now that depends on who heard them (section 6).
- The notice `hindi` had a text of its own. Now it gets the text and the button of section 9.
- What Jarvis says by itself was English. Now it follows the last language (section 8).

**Left to build:** `LastLanguage`, `lines.py` and `numbers.py`; ElevenLabs in Hindi, and what happens to Whisper's words (the rest of sections 4 and 7); the Hindi lines (section 8); the notice, `languages` and everything else in section 9; the fake, K3 to K21 and the README (sections 10 to 12). K1 and K2 have counted since the first version.

The rule above all others: **Hindi that Jarvis can't hear or say never turns into invented English, into noise or into a yes. Jarvis says what it can't do, and typing always works.**

## 1. What changes

| Where | Change |
|---|---|
| SPEC 1.1 to 1.6; FEATURE-1 2 | New: `language.py`, `lines.py`, `voice\numbers.py`. `__version__` is `"1.2.0"`. Section 2. |
| SPEC 3.1, 4.1, 4.2 | Section 6 |
| SPEC 7.1 (own name), 7.2, 7.3, 7.7; FEATURE-1 4 | Section 4 |
| SPEC 7.6 | Section 5: the normalising, the lists, and a question is never a yes |
| SPEC 7.5; FEATURE-1 3 | Section 7 |
| SPEC 3.3, 3.4, 3.5, 5.8, 7.3, 7.7, 7.8, 10.1: what Jarvis says by itself | Section 8 |
| SPEC 5.10, 8.2, 9.2, 9.7, 10.2; FEATURE-1 5, 6, 7.2, 8 | Section 9 |
| SPEC 10.5 and README; FEATURE-1 9 | Section 12; section 10 |
| SPEC 12; FEATURE-1 10 | Group K, section 11. Changed elsewhere: B2 (section 6); H9, H13, H17 and H18 (texts of section 9). The rest of groups A to H stays as it is, with the last language English, as at every start. |

## 2. Files and interfaces

```python
# language.py: the only place that decides which language a text is in
Language = Literal["en", "hi"]
def language_of(text: str) -> Language | None           # section 3
def has_devanagari(text: str) -> bool
class LastLanguage:                                     # the language the owner used last; asked from any thread
    now: Language                                       # "en" at the start. With `languages` "hi" it is "hi" and never changes.
    def __init__(self, languages: str) -> None
    def follow(self, text: str) -> None                 # what the owner typed, or ElevenLabs heard. None from language_of() changes nothing.
# lines.py: what Jarvis says by itself (section 8)
@dataclass(frozen=True)
class Line:
    en: str; hi: str
    def filled(self, **values) -> Line                  # fills {gaps}; a value that is a Line too gives each language its own words
def say_line(line: Line, language: Language, say: Callable[..., None]) -> None     # through speakable(). "en": say(en). "hi": say(hi, en).
def when_due(due: datetime, now: datetime) -> Line      # {when} of a late reminder
def reminder_line(text: str, when: Line | None = None) -> Line       # its English is what the window shows; `when` only if it is late
def spoken_reminder(text: str, when: Line | None = None) -> Line     # the same for say_line(): English that the built-in voice can say
# voice/speech.py, Speaker
def say(self, text: str, english: str | None = None) -> None     # english: what the built-in voice says instead; "": nothing; None: the text itself
on_left_out: Callable[[], None]                         # like on_trouble: the built-in voice has left out a Hindi sentence
# voice/engine.py, Voice
def announce(self, text: str, english: str | None = None) -> None                  # as in Speaker.say()
# voice/service.py: Heard gets by: Literal["elevenlabs", "whisper"] and is_english: bool (section 4)
# voice/elevenlabs.py: LANGUAGE goes; ElevenLabs gets a last argument languages: str = "en", and Transcript the field language: str
# voice/choice.py: best_voices() gets a last argument hindi: bool = False (section 9)
# voice/text.py: SpeechFeed.say_line(line) is new; the functions keep their signatures
# voice/numbers.py: def in_hindi_words(sentence: str) -> str, which speakable() calls for a Hindi sentence (section 7)
# safety/approvals.py: Card and make_card() get spoken_hindi: str = ""; `spoken` stays the English line
```

- `SpeechFeed`, `Voice` and `Brain` get a last argument `language: LastLanguage | None = None`. With None, Jarvis's own lines are English and Whisper's words are taken as before. That is what `App` passes with `languages` `en`. What Piper may not say (section 7) doesn't depend on it.
- `App.send_text`, `Brain.submit`, `Conversation.start_request` and `context_block` get a last argument `english_only: bool = False` (section 6).
- New arguments are only passed when they matter: `say()` and `announce()` get one argument as long as nothing is Hindi, and `Voice` calls its `send_text` with `english_only=True` only when it is true. So the tests of groups A to H and their stand-ins stay valid, but for what section 1 names.
- `\w`, `\b` and `isalnum()` don't know the Hindi vowel signs: for them `कितना` is the two words `क` and `तन`. Wherever words or characters are looked at, a *letter* is Unicode category L or M, and a *word* is a run of letters, digits and `'`.

## 3. Which language

`language_of()` looks at the words that have a letter. The first of these that fits counts:

1. Hindi, if one is in Devanagari and there are at most twice as many others.
2. Hindi, if two different ones are in `HINDI_WORDS`, or if one with at least two letters is, in a text of at most four words.
3. None, "can't tell", if one is in `HINDI_WORDS`, or if there are at most two words. For speaking this counts as English.
4. English.

`HINDI_WORDS` has only words that hardly ever stand in an English text. So "main", "me", "to", "so", "par", "the", "is", "in", "are", "do", "hi", "mat", "band", "use" and "ho" are missing on purpose, and so are words that are common in names and titles, such as "tum", "kal" and "zara".

<!-- exact: HINDI_WORDS -->
```text
aaj aana aao aap aapka aapke aapki aapko aaya abhi accha acha achha agar aisa aisi apna apne apni aur awaaz awaz baad baat badal badha badhao badlo bahut baje baki bana banao bas bata batao bhai bhej bhejo bhi bhot bna bnao
bohot bol bola bolna bolo bta btao chahie chahiye chal chala chalana chalao chalo chalu chla chup dekh dekho dhanyavaad dhoondo dhundho dhundo dikha dikhana dikhao dikhe dila dilana dilao dobara dono dubara ek gaana gaane
galat gana gane gaya gaye gayi gya gye gyi h haan hai hain hamara hata hatao hme hoga hogaya hogi hogya hona hoon htao hua hui hume humein iska iske iski isko isliye jaana jaise jaldi jao jaruri jawab jayega jod joda ka kaam
kab kaha kahan kaisa kaise kaisi kar kare karega karegi karenge karke karna karo karta karte karti kaun ke khol khola kholna kholo khud khul ki kidhar kisi kisko kitna kitne kitni kiya ko kr krdo kre krke krna krni kro krte
kuch kya kyon kyu kyun kyunki laga lagao lekin lgao likh likha likhna likho liye mausam meeko mein meko mera meri milega milta mujhe mujhko naam nahi nahin namaste naya naye nayi nhi ni nikal nikalo padhna padho paisa paise
pata pehle phir pichla pichle puchna pucho raat raha rahe rahi rakh rakhna rakho rha rhe rhi rkho roko ruko saare saari saath sab sabhi sabko sahi sakta sakte sakti samajh samjha samjhao sare sath shaam shayad shukriya sirf
skta skte subah subha suna sunao tha theek thik thoda thodi tk toh tumhara tumhari tumhe unka uska uske uski usko uthana uthao wahan wala wale wali wapas woh yaad yaar yad yahan yahi ye yeh zaroor
```

| Text | Language |
|---|---|
| `kitna hogya?`; `spotify band kr do`; `ye calls and meetings join kr skta h?`; `haan`; `Volume 40 par set hai.`; `आपकी Downloads फ़ोल्डर में 3 PDF files हैं।` | Hindi |
| `make a best ai which can do anything`; `Give it to me on the main screen.`; `The word नमस्ते means hello.` | English |
| `ok`; `open chrome`; `42`; `net slow h`; `What does "kya" mean in English?` | None |

## 4. Listening

**With ElevenLabs.** The new setting `languages` decides the fields of the full form (FEATURE-1 4): with `both`, the default, `language_code` is `hi` and `secondary_language_codes` is `en`; with `en` or `hi`, `language_code` is just that. The modest form names no language.

`is_english` is always true with `languages` `en`, and otherwise when the answer's `language_code` is `en` or `eng` and its text has no Devanagari. An English answer is treated as in FEATURE-1 4, second opinion included. For every other answer:

- **Whisper never gets the recording.**
- One letter or digit makes it clear. As in English, `mean` has to be at least -1.0: of a noise Scribe makes words in any language, with -1.6 to -2.7 **[measured]**, while what somebody had said gave at least -0.35. A no or a stop of at most four words always counts. For a yes, `lowest` has to be at least -0.3, as in English.
- Without any word it is not understood. If the recording had at least 4 speech frames, the engine calls `missed()`: after three of these in a row the modest form is used from then on, after three more it is `bad_answer`. So a wrong form can't make Jarvis deaf.

**Words from Whisper** (no key, built-in chosen, a rest, a second opinion; none of this with `languages` `en`). It turns Hindi into English words that nobody said, and this model can't tell which language it hears. Jarvis notices in three ways:

1. The words are Hindi by section 3, or a Hindi yes ("Han."). Then they count as not understood.
2. While the last language is Hindi, words are only clear if the lowest `avg_logprob` is at least -0.7 instead of -1.0. **[measured]** 11 Hindi and Hinglish recordings gave -0.70 to -1.54, 24 English ones -0.07 to -0.75.
3. Claude judges whether the words make sense. It is told `Input: spoken, English only` (section 6).

A stop or a no, in either language, counts as before, whatever 1 and 2 say. Whisper's words never change the last language.

**What the owner notices** in cases 1 and 2: after the usual "Sorry, I didn't catch that." or "Sorry, was that a yes or a no?", Jarvis adds "I only understand spoken English right now.", unless ElevenLabs can hear. The notice `hindi` appears (section 9). A follow-up window still closes without a word.

**Its name.** `strip_wake_words()` also knows `arre`, `हे`, `हेय`, `हाय`, `अरे` and `ओके` in front, and `jarvish`, `jarwis`, `जार्विस`, `जारविस`, `जर्विस`, `जार्वीस`, `जाविस` and `जार्विश` as the name, also without a word in front. `after_name()` takes them too, and in Devanagari any word that begins with `ज` and ends with `स`. SPEC 7.1's guard against its own voice looks for all of these names.

## 5. Words that mean something

This extends SPEC 7.6, for typed and spoken words alike. Normalising, in this order:

1. `strip_wake_words()`; small letters; `’` to `'`.
2. NFC, then without the dot below (U+093C), U+200C and U+200D, and with `ँ` as `ं`. So `हाँ` equals `हां`, and `छोड़ो` equals `छोडो`. The lists below go through the same step.
3. Everything but letters, digits and `'` becomes a space.
4. Every word takes its usual form. This also turns casual and formal commands into one form.

| Usual | Also written |
|---|---|
| `haan`; `theek`; `hai` | `han`, `hann`, `haann`, `haanji`, `hanji`, `jihaan`, `jihan`; `thik`, `thk`, `teek`, `thek`; `h`, `he` |
| `nahi`; `na`; `mat` | `nahin`, `nhi`, `nhin`, `nai`, `ni`; `naa`; `mt` |
| `kar`; `karo`; `kar do` | `kr`; `kro`, `kijiye`; `kardo`, `krdo`, `karde`, `krde` |
| `do`; `lo`; `jao` | `de`, `dena`, `dijiye`, `dijie`; `le`, `lena`, `lijiye`; `ja`, `jaiye` |
| `ruko`; `rehne`; `jaane`; `chhodo`; `chhod` | `rko`, `rukna`, `rukiye`; `rahne`, `rhne`; `jane`; `chodo`; `chod` |
| `cancel` | `canceled`, `cancelled`, `canceling`, `cancelling` |
| `bas`; `bilkul`; `zaroor`; `ok`; `please` | `bs`, `bus`; `bilkool`, `blkul`; `zarur`, `jarur`, `jaroor`; `okk`; `plz`, `pls` |
| `हाँ`; `नहीं`; `करो`; `दो`; `लो`; `जाओ` | `हाँजी`, `जीहाँ`; `नही`, `नहि`; `कीजिए`, `कीजिये`; `दे`, `देना`, `दीजिए`, `दीजिये`; `ले`, `लेना`, `लीजिए`; `जा`, `जाइए` |
| `रुको`; `यस`; `बिल्कुल`; `स्टॉप`; `कैंसल` | `रूको`, `रुकिए`, `रुकिये`, `रुकना`; `येस`; `बिलकुल`; `स्टाप`, `स्टोप`; `कैंसिल`, `केंसल`, `कैन्सल` |

5. As long as something is left, `ji` and `जी` go wherever they stand, and at the end the polite words of SPEC 7.6, `sir`, `bhai`, `yaar`, `सर`, `भाई`, `यार`, `बॉस`, `प्लीज़` and `जार्विस`.
6. `kar` or `कर` as the last word becomes `karo` or `करो`. A word that repeats the one before it is dropped.

Then, in this order:

- **Stop** (the whole text): the phrases of SPEC 7.6; `ruk`, `ruko`, `ruk jao`, `bas`, `bas karo`, `band karo`, `chup`, `chup raho`, `chup karo`, `chup ho jao`, `rehne do`, `jaane do`, `chhodo`, `chhod do`, `stop karo`, `stop kar do`, `cancel karo`, `cancel kar do`; `रुक`, `रुको`, `रुक जाओ`, `बस`, `बस करो`, `बंद करो`, `चुप`, `चुप रहो`, `चुप करो`, `चुप हो जाओ`, `रहने दो`, `जाने दो`, `छोड़ो`, `छोड़ दो`, `स्टॉप`, `स्टॉप करो`, `कैंसल`, `कैंसल करो`, `कैंसल कर दो`.
- **Stop with something in front**, while Jarvis works or speaks: in front of `band karo`, `stop karo`, `cancel karo`, `chhodo`, `chhod do`, `rehne do` and `jaane do` and their other forms may stand what to stop. `gaana band karo` silences Jarvis and is carried out as a request. In front of the others, like `ruko`, `bas` or `chup`, it is taken for the misheard name, so `yaar bas` is a stop. While a shutdown counts down, each of them is a stop.
- **No** (any of these words anywhere): the words of SPEC 7.6; `nahi`, `mat`, `mana`, `ruk`, `ruko`, `roko`, `rehne`, `chhodo`, `chhod`; `नहीं`, `मत`, `मना`, `रुक`, `रुको`, `रोको`, `रहने`, `छोड़ो`, `छोड़`, `नो`, `नॉट`, `डोंट`, `वेट`, `स्टॉप`, `कैंसल`. Only as the first word: `na`, `ना`, `न`. At the end they are just a tag, as in "kar do na".
- **Yes**: the text as it came has no `?`, no `...` and no `…`, because "haan?" means "pardon?" and "haan..." isn't finished. And it is made only of these phrases, one or several: `yes`, `yeah`, `yep`, `yup`, `sure`, `ok`, `okay`, `go ahead`, `do it`, `go on`, `please do`, `approved`; `haan`, `theek hai`, `bilkul`, `zaroor`, `karo`, `kar do`, `kar lo`; `हाँ`, `ठीक है`, `बिल्कुल`, `ज़रूर`, `करो`, `कर दो`, `कर लो`, `यस`, `ओके`.

Anything else is unclear, and Jarvis asks again. Without an open card only a stop counts, and everything else is an ordinary request.

| Heard or typed | Meaning |
|---|---|
| `Ruko!`; `ruk ja yaar`; `bs`; `bas kr`; `band karo`; `chup`; `rehne de`; `chodo`; `cancel kr do`; `Hey Jarvis, bas!`; `रुको।`; `बस कर।`; `हे जार्विस, रुक जाओ।`; `छोड़ो` | stop |
| `nahi`; `ni`; `nhi ji`; `mt kr`; `theek hai, mat karo`; `haan ruko`; `haan, abhi nhi`; `kyu nahi`; `na`; `na kro`; `mana kar do`; `नहीं।`; `नही जी`; `मत करो`; `ना।`; `हाँ पर रुको` | no |
| `haan`; `Han`; `haanji`; `ji haan`; `thik h`; `ji theek hai`; `theek hai, kar do`; `ok kr de`; `haan haan, karo`; `haan yaar`; `bilkul`; `हाँ।`; `हां जी`; `जी हाँ, कर दीजिए`; `ठीक है`; `यस।`; `ज़रूर` | yes |
| `haan?`; `Yes?`; `haan...`; `haan par`; `haan lekin`; `haan bolo`; `haan, Chrome bhi kholo`; `kar do na`; `band kar do`; `kholo`; `हाँ?`; `हाँ लेकिन`; `ठीक है?` | unclear |
| `ha`; `haa`; `haha`; `ha ha ha`; `ha ji`; `hmm`; `ji`; `accha`; `chalo`; `हा हा हा`; `हम्म`; `हूँ`; `जी`; `अच्छा`; `चलो` | unclear |

## 6. What Claude is told

`system_prompt()` puts this block in front of "# Getting things done"; the constant `SYSTEM_PROMPT` stays as it is.

<!-- exact: LANGUAGE_RULES -->
```text
# Language

Answer in the language and the letters of the owner's latest message, whichever language of the world it is: Punjabi gets Punjabi, Korean gets Korean, German gets German. When the owner changes the language, change with them at once. English gets English. Hindi in Devanagari gets Hindi in Devanagari. Hinglish, which is Hindi in Latin letters mixed with English, gets Hinglish in Latin letters, and the same goes for any other language that the owner writes in Latin letters. A message that is only a name, a number or a word like "ok" changes nothing. If the owner asks for an answer in a certain language, that counts until they say otherwise. This holds for everything you write, also for the short sentence before a tool call and for what stands below the first paragraph. Names of apps, files and people stay as they are.

- Haryanvi, Bhojpuri, Rajasthani, Maithili and Chhattisgarhi are written in Devanagari, and the speech recogniser takes them for Hindi and changes some of their words. Look for what gives them away, such as "मन्नै", "थारा" and "कोनी", and answer in that language, not in Hindi. "Language: ..." in the context block names the one that the owner has chosen for talking: when the message could be in it, answer in it, and in its own letters. Spoken Punjabi and Urdu also come out as Hindi in Devanagari at times.
- In every language, write as its people speak: natural and polite, with short sentences and with the letters that are usual for it. "Sir" becomes what is usual there, or nothing.
- Write Hindi the way people speak it: short sentences, everyday words, and the usual English ones for technical things, such as file, download and battery. Say "aap" to the owner. Speak of yourself as a man does ("kar raha hoon"), unless the owner wants it otherwise.
- The owner types fast and shortens words: "h" is "hai", "kr" is "kar", "ni" and "nhi" are "nahi", "mt" is "mat", "v" is "bhi", "m" is "mein", and "or" is often "aur", which means "and". Work out what is meant, don't comment on it, and use the full spelling yourself.
- Tools get clean input, however the owner spelled it: the real names of apps, files and folders, dates you have worked out, and search words in the language that finds more. Write a reminder in the owner's language and in full spelling, because it is read out. Write the purpose of a script in the owner's language, because they decide by it. Write remembered facts, and what you pass to build_skill, in English, and say there which language the owner reads.
- In Hindi, write numbers as digits. The app turns them into words for the voice.
- "Input: spoken, English only" means that the words come from a speech recogniser that knows no other language and turns Hindi and any other one into English words that were never said. If such a message makes no sense as something the owner would say, don't act on it and don't guess. Say in one short English sentence that you may have misheard, and that other languages can be typed.
```

- `COMPACTION_INSTRUCTIONS` gets one more line in front of "- preferences the owner stated": `- the language and the letters in which the owner writes;`
- The context block says `Input: spoken, English only` when the words come from Whisper, unless `languages` is `en`. Words from ElevenLabs come with `Input: spoken`, typed ones with `Input: typed`.

## 7. Speaking

**The request** (FEATURE-1 3) gets the field `language_code`: `hi` for a text that is Hindi by section 3, left out for every other one, and not in the modest form.

**Sentences.** `।` and `॥` end one like a full stop does, even without a space after them. New abbreviations: `rs`, `डॉ`, `प्रो`, `रु`. `speakable()` also keeps `।`, `॥` and all marks (categories Mn and Mc) except U+FE00 to U+FE0F.

**The built-in voice** can't speak Hindi, so Piper never gets any:

- A line of section 8 is said in its English version.
- The first Hindi sentence of a request's reply, its progress notes included, and everything of the reply after it stay silent and are on the screen as always. `SpeechFeed` passes them on with `english=""`. When Piper would have to say one, `Speaker.say()` doesn't take it, so the state doesn't change to SPEAKING, and calls `on_left_out()`.
- A word with a letter of any other alphabet than the Latin one is left out, and a sentence of which nothing is left isn't spoken. **[tested]** the voice would read the names of the letters, "Chinese letter, Japanese letter", 15 s for 20 characters of Japanese. Of "Good morning is おはようございます, ohayō gozaimasu." it says "Good morning is ohayō gozaimasu." One Greek letter by itself, and signs like µ and Ω, stay, because "π" is read as "pi".

When ElevenLabs fails at a Hindi sentence, Piper says its `english`, or nothing. This is the one exception to the rule at the top of FEATURE-1.

**Numbers.** In a Hindi sentence, in either script, `speakable()` writes numbers as Hindi words, in place of SPEC 7.5's rule for £ and €, because nobody knows how ElevenLabs reads digits in Hindi **[assumed]**. English words stay in Latin letters. A number that touches a Latin letter (MP3, 4K) stays as it is. Digits can also be Devanagari ones. In this order:

1. A time `H:MM` or `HH:MM`, together with `am`, `pm`, `baje` or `बजे` after it. `:00` is `{h} बजे`, `:15` `सवा {h} बजे`, `:30` `साढ़े {h} बजे` (but `डेढ़ बजे`, `ढाई बजे`), `:45` `पौने {h+1} बजे`, any other `{h} बजकर {m} मिनट`. Hours go from 1 to 12. When the hour is 0 or over 12, or `am` or `pm` is there, the part of the day comes first: from 0 `रात`, 4 `सुबह`, 12 `दोपहर`, 16 `शाम`, 20 `रात`.
2. Ten or more digits without commas, in one piece or in groups of at least three with single spaces or hyphens between them, and whole numbers that begin with 0: digit by digit, but never with a sign of rule 3 in front. So are four or more digits, also in such groups, right behind `OTP`, `code`, `PIN`, `ओटीपी`, `कोड` or `पिन` (also `pincode` and `पिनकोड`), at most with `:`, `hai` or `है` in between.
3. `₹`, `Rs`, `Rs.`, `रु` or `रु.` in front becomes `रुपये` after the number (`रुपया` after 1), and after `lakh`, `crore`, `लाख`, `करोड़`, `हज़ार`, `million` or `billion` if one follows. Two decimals are `पैसे` (`पैसा` after 1), and `.00` isn't said. `/-` behind the number is left out. In the same way `$` is `डॉलर`, `€` `यूरो` and `£` `पाउंड`, without the part about decimals.
4. `%` is `प्रतिशत`, `°C` and `°` are `डिग्री`. A minus sign right in front of a number, but not right after a letter or digit, is `माइनस`. Between numbers `×` is `गुणा`, and so is `*` with a space on both sides or on none; `÷` is `भाग`, `=` `बराबर` and `≈` `लगभग`.
5. What is left: 100 is `सौ`, 1,100 to 1,999 are counted in hundreds, everything else in `करोड़`, `लाख`, `हज़ार` and `सौ`. Half a number is `आधा`, `डेढ़`, `ढाई` or up to 99 `साढ़े {n}`; other decimals are `दशमलव` and the digits one by one. In anything else, such as `1,2,3` or `192.168.1.1`, every number is read by itself.

<!-- exact: HINDI_NUMBERS -->
```text
शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस
बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस
चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ
साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी
अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे
```

| In the reply | For the voice |
|---|---|
| `आपकी बैटरी 82% है।` | `आपकी बैटरी बयासी प्रतिशत है।` |
| `Bill ₹1,250 ka hai.` | `Bill बारह सौ पचास रुपये ka hai.` |
| `Rs. 3,45,000 और ₹99.50 हुए, घर ₹1.5 करोड़ का है।` | `तीन लाख पैंतालीस हज़ार रुपये और निन्यानवे रुपये पचास पैसे हुए, घर डेढ़ करोड़ रुपये का है।` |
| `Meeting 16:30 baje hai, phir 5:45 PM par.` | `Meeting शाम साढ़े चार बजे hai, phir शाम पौने छह बजे par.` |
| `ट्रेन 9:20 बजे है, बस 10:15 पर।` | `ट्रेन नौ बजकर बीस मिनट है, बस सवा दस बजे पर।` |
| `98765 43210 पर call करें।` | `नौ आठ सात छह पाँच चार तीन दो एक शून्य पर call करें।` |
| `MP3 folder 7.7 GB ka hai, ya 10-12 files.` | `MP3 folder सात दशमलव सात GB ka hai, ya दस-बारह files.` |
| `24 दिसंबर 2026 को -2°C था।` | `चौबीस दिसंबर दो हज़ार छब्बीस को माइनस दो डिग्री था।` |

## 8. What Jarvis says by itself

It follows the last language: `App.send_text()` calls `follow()` for every typed text, at once also for one that has to wait (SPEC 1.2), and the engine for all words that ElevenLabs heard clearly. What is shown stays English, also a `hint` in place of speech (SPEC 7.9). Only the two lines marked * are replies: they are shown, and kept in the history, in the last language.

None of the Hindi sentences tells whether a man or a woman speaks. **No question on a card ends like one of the yes phrases**, not even roughly: what the microphone catches of Jarvis's own voice must never agree. That is why they end in "खोलूँ?" and never in "ठीक है?", "करूँ?" or "कर दूँ?".

| Where, English in SPEC | Hindi |
|---|---|
| 7.3 "Sorry, I didn't catch that." | `माफ़ कीजिए, ठीक से सुनाई नहीं दिया।` |
| 7.8 "I didn't catch that, so the PC stays on." | `ठीक से सुनाई नहीं दिया, इसलिए कंप्यूटर चालू रहेगा।` |
| 7.7 "Sorry, was that a yes or a no?" | `माफ़ कीजिए, हाँ या ना? एक बार फिर बोलिए।` |
| section 4 "I only understand spoken English right now." | `अभी सिर्फ़ अंग्रेज़ी में बोली गई बात समझ आती है।` |
| 3.4 "One moment."; 3.3 "Done." * | `एक मिनट।`; `हो गया।` |
| 3.5 "I've taken 40 steps ..." * | `इस पर 40 कदम हो चुके हैं और काम अभी बाकी है। आगे बढ़ूँ?` |
| 7.8 on time; late | `याद दिला दूँ: {text}।`; `इस बीच {when} बजे का एक रिमाइंडर था: {text}।`, where `{when}` is `19:30`, `कल 19:30`, `सोमवार 19:30` or `3 दिसंबर 19:30` |
| 7.8 "Shutting down in thirty seconds."; "Restarting ..."; "Going to sleep ..." | `तीस सेकंड में कंप्यूटर शट डाउन हो जाएगा।`; `तीस सेकंड में कंप्यूटर रीस्टार्ट हो जाएगा।`; `तीस सेकंड में कंप्यूटर स्लीप में चला जाएगा।` |
| `open_website` | `इस वेब पेज के लिए आपकी इजाज़त चाहिए। खोलूँ?` |
| 5.8 an email or WhatsApp draft | `ड्राफ़्ट स्क्रीन पर है, देख लीजिए। खोलूँ?` |
| any card without a question of its own | `स्क्रीन पर एक चीज़ देख लीजिए। आगे बढ़ूँ?` |
| `open_file`: a web page that isn't Jarvis's; what can run a program | `{file name} कहीं और से आया हुआ वेब पेज है। खोलूँ?`; `{file name} से कोई प्रोग्राम चल सकता है। खोलूँ?` |
| `read_file`, outside; passwords | `यह फ़ाइल आपके अपने फ़ोल्डरों से बाहर है। पढ़ूँ?`; `इस फ़ाइल में पासवर्ड हो सकते हैं। पढ़ूँ?` |
| `write_file`, a web page or a part of one at home, new; append | `यह वेब पेज की फ़ाइल है। बनाऊँ?`; `यह वेब पेज की फ़ाइल है। इसमें जोड़ूँ?` |
| `write_file`, new; append; replace | `यह फ़ाइल आपके अपने फ़ोल्डरों से बाहर बनेगी। बनाऊँ?`; `यह फ़ाइल आपके अपने फ़ोल्डरों से बाहर है। इसमें जोड़ूँ?`; `इससे आपकी मौजूदा फ़ाइल बदल जाएगी, और पुरानी की कॉपी रहेगी। बदलूँ?` |
| `write_file`, what can run as a program | `यह फ़ाइल प्रोग्राम की तरह चल सकती है। लिखूँ?` |
| `move_files`; one item; to several folders | `{n} चीज़ें {folder name} फ़ोल्डर में ले जानी हैं। ले जाऊँ?`; `1 चीज़ {folder name} फ़ोल्डर में ले जानी है। ले जाऊँ?`; `{n} चीज़ें {m} फ़ोल्डरों में ले जानी हैं। ले जाऊँ?` |
| `rename_files`: a file; a folder; several; into another kind | `एक फ़ाइल का नाम बदलना है। बदलूँ?`; `एक फ़ोल्डर का नाम बदलना है। बदलूँ?`; `{n} चीज़ों के नाम बदलने हैं। बदलूँ?`; `इससे फ़ाइल का प्रकार ही बदल जाएगा। नाम बदलूँ?` |
| `delete_files`; one item; a folder | `{n} चीज़ें रीसायकल बिन में डालनी हैं। डालूँ?`; `1 चीज़ रीसायकल बिन में डालनी है। डालूँ?`; `{folder name} फ़ोल्डर, और उसमें जो कुछ है, रीसायकल बिन में डालना है। डालूँ?` |
| emptying the Recycle Bin | `इससे रीसायकल बिन की सब चीज़ें हमेशा के लिए मिट जाएँगी। मिटाऊँ?` |
| `power`: shut down; restart; sleep | `तीस सेकंड बाद कंप्यूटर शट डाउन होगा। ठीक रहेगा?`; `तीस सेकंड बाद कंप्यूटर रीस्टार्ट होगा। ठीक रहेगा?`; `तीस सेकंड बाद कंप्यूटर स्लीप में जाएगा। ठीक रहेगा?` |
| `power` in `{n}` minutes: shut down; restart; sleep | `{n} मिनट बाद कंप्यूटर शट डाउन होगा। ठीक रहेगा?`; `{n} मिनट बाद कंप्यूटर रीस्टार्ट होगा। ठीक रहेगा?`; `{n} मिनट बाद कंप्यूटर स्लीप में जाएगा। ठीक रहेगा?` |
| `start_with_windows` | `क्या विंडोज़ में साइन इन करने पर यह ऐप हर बार अपने आप खुले?` |
| `look_at_screen`; `read_clipboard` | `इसके लिए आपकी स्क्रीन देखनी होगी। देखूँ?`; `इसके लिए आपका कॉपी किया हुआ टेक्स्ट पढ़ना होगा। पढ़ूँ?` |
| `run_skill`; after its code has changed | `{name with spaces} नाम की स्किल चलानी है। चलाऊँ?`; `{name with spaces} नाम की स्किल का कोड बदल चुका है। फिर भी चलाऊँ?` |
| `build_skill`, for this request; to keep | `इसके लिए एक नई स्किल लिखी जा चुकी है, स्क्रीन पर देख लीजिए। जाँचकर चलाऊँ?`; `इसके लिए एक नई स्किल लिखी जा चुकी है, स्क्रीन पर देख लीजिए। जाँचकर रख लूँ?` |
| `run_powershell`, `run_python` | `इसके लिए एक छोटी स्क्रिप्ट चलानी होगी। चलाऊँ?` |
| `use_app` | `इसके लिए {app name} में जाना होगा। जाऊँ?` |
| `remember`, what the owner hasn't said themselves | `स्क्रीन पर एक बात है जो हमेशा के लिए याद रखी जा सकती है। याद रखूँ?` |

**Reminders** go by their own text: Hindi by section 3 gets the Hindi frame, English the English one, None the last language. A text in Devanagari ends with `।` instead of a full stop, on the screen too, and one that has a mark of its own at the end keeps that. The built-in voice uses the English frame, but where the text itself is Hindi it says "You have a reminder. It's on the screen.", or "While I was away you had a reminder. It's on the screen."

**Problems** (SPEC 10.1): the Hindi for the first sentence, by code.

| Code | Hindi | Code | Hindi |
|---|---|---|---|
| `spend_limit` | `आपके Anthropic अकाउंट की खर्च की सीमा पूरी हो गई है।` | `rate_limit` | `आपके अकाउंट से Claude को बहुत ज़्यादा सवाल जा रहे हैं।` |
| `on_hold` | `Anthropic ने आपका अकाउंट रोक दिया है।` | `overloaded` | `Claude अभी बहुत व्यस्त है।` |
| `offline` | `Claude से संपर्क नहीं हो पा रहा है।` | `server` | `Claude की तरफ़ कुछ गड़बड़ हुई है।` |
| `timeout` | `Claude ने जवाब देने में बहुत देर लगा दी।` | `cut_off` | `जवाब के बीच में Claude से कनेक्शन टूट गया।` |
| `bad_key` | `Claude अब आपकी key स्वीकार नहीं कर रहा है।` | `bad_reply` | `Claude का जवाब पढ़ा नहीं जा सका।` |
| `no_credit` | `आपके Anthropic अकाउंट में जार्विस के लिए क्रेडिट नहीं है।` | `refused` | `Claude की सुरक्षा जाँच ने वह जवाब रोक दिया, इसलिए उसे हटा दिया है।` |
| `forbidden` | `आपके Anthropic अकाउंट को यह मॉडल इस्तेमाल करने की इजाज़त नहीं है।` | `refused_again` | `Claude की सुरक्षा जाँच यह बातचीत बार-बार रोक रही है, इसलिए नई शुरू की है।` |
| `no_model` | `Claude का यह मॉडल अब उपलब्ध नहीं है।` | `too_long` | `जवाब बहुत लंबा हो गया और बीच में कट गया।` |
| `too_big` | `यह Claude के लिए एक बार में बहुत ज़्यादा था, इसलिए नई बातचीत शुरू की है।` | `context_full` | `यह बातचीत बहुत लंबी हो गई थी, इसलिए नई शुरू की है।` |
| `first_bad_request` | `Claude ने यह सवाल नहीं लिया, शायद आपके Anthropic अकाउंट में अभी क्रेडिट नहीं है।` | `pause_limit` | `वेब सर्च बहुत लंबी चली, इसलिए उसे रोक दिया है।` |
| `bad_request` | `Claude यह बातचीत आगे नहीं बढ़ा पाया, इसलिए नई शुरू की है।` | `ended_early` | `जवाब पूरा होने से पहले ही रुक गया।` |
| `internal` | `जार्विस के अंदर कुछ गड़बड़ हो गई।` | | |

## 9. Notice, window, settings, secrets, log

- **Notice** `hindi`, once until Jarvis ends, after `on_left_out()` or case 1 or 2 of section 4, but only if ElevenLabs isn't set up (no key, `voice_service` `"built-in"`, or `voice_url` None): "Without ElevenLabs, Jarvis can only talk in English: it understands spoken English, and reads only English aloud. Typing works in any language, and the answer is on the screen. To talk in Hindi or another language, set up ElevenLabs." Button: "Open the voice panel", not with `voice_url` None. It goes as soon as ElevenLabs can speak.
- **An outage** says it in its own notice (FEATURE-1 6): `{instead}` ends with " and in English only", unless `languages` is `en`.
- **Voice panel** (FEATURE-1 7.2). First sentence: "ElevenLabs can give Jarvis a more natural voice, and with it Jarvis also understands and speaks Hindi, Punjabi, Korean, German and many other languages." "Use the built-in voice" ends with " Both work in English only." The sample is "Hello, I'm Jarvis. नमस्ते, बताइए, क्या मदद चाहिए?". With `languages` `en` all three stay as they were.
- **Voices** (FEATURE-1 5): `about` gets ", Hindi" when an entry of `verified_languages` has the `language` `hi` **[assumed name]**, and that is a new question right after "British?", unless `languages` is `en`.
- **Fonts**: `"Nirmala UI"` stands before the last, general name in all three lists of `page.css`. It is on this PC, and it has the same height above and below the line as Segoe UI (1.08 and 0.25 of the font size, read from both files), so the line heights stay.
- **Setting** `languages`: `"both"`, `"en"` or `"hi"`, default `"both"`: what Jarvis listens for, and the language of section 8.
- **Secrets** (SPEC 5.10): also `otp`, `पासवर्ड`, `पिन` and `ओटीपी`; and each of the words, not followed by `manager`, then within 80 characters in the same sentence `hai`, `h` or `है`: `wifi ka password hunter2 hai` is secret, `Password manager Bitwarden hai` is fine. It is also fine if the rest of the sentence, before and after `hai`, holds only known words for talking about a password, as in `password change karna hai`, `OTP nahi aa raha hai` or `password kya hai`. Any other word there counts as the password: `password badal ke mumbai kar diya hai` and `password rakha hai hunter2` are secret.
- **Log**: the `voice` lines also have `language` (ElevenLabs's code when listening, `hi` or nothing when speaking), `letters` (`latin`, `devanagari`, `both`) and `question` (the words had a `?`), and for Whisper `taken_for_hindi`. Never the words.

## 10. The fake ElevenLabs

- Speaking: takes `language_code`, only `hi`. Violations: a full-form `text` with more Devanagari than Latin letters but without it, and with it a number that touches no Latin letter.
- Listening: the full form has the fields of section 4, one of three ways. The answer's `language_code` is `hi` if its text has Devanagari, otherwise `en`. New plays: `hindi_silence` (no words, `hi`) and `hindi_unsure` ("क्या हुआ", `logprob` -2, `hi`).

## 11. Checks

Whisper is replaced by a stand-in that gives the text and the `avg_logprob` named.

| No. | Do | Pass when |
|---|---|---|
| K1 | The table of section 3; every sentence of SPEC's `SYSTEM_PROMPT`, and of the README without its new section | as in the table; never Hindi |
| K2 | The tables of section 5 and SPEC 7.6; every stop, no and yes phrase in capitals, with "Hey Jarvis" and "हे जार्विस" in front, with "ji", "जी", "boss" and "yaar" behind | as in the tables; its own meaning |
| K3 | Every Hindi question of section 8, and the line for yes or no: the last word, the last two, the last three and all of it, through `is_stop()` and `yes_or_no()` | never stop, yes or no |
| K4 | `हो गया। फ़ाइल Documents में है।`; `हो गया।और?`; `डॉ. शर्मा आए हैं।`; `Rs. 500 ka bill hai.`; all lines of section 8 through `speakable()` | 2, 2, 1 and 1 sentences; nothing but numbers changes |
| K5 | The table of section 7; 0 to 99; 100, 101, 999, 1,000, 1,100, 1,999, 2,000, 99,999, 1,00,000, 12,34,56,789, also in Devanagari digits; every hour with `:00`, `:05`, `:15`, `:30` and `:45`; `09:30`, `12:00 AM`, `12:00 PM` | as in section 7, such as `नौ बजकर पाँच मिनट`; `साढ़े नौ बजे`, `रात बारह बजे`, `दोपहर बारह बजे`; no digit left |
| K6 | The system prompt, the compaction instructions; the context block for typed words, for ElevenLabs, for Whisper, for Whisper with `languages` `en` | section 6 |
| K7 | Both fakes, "Chrome खोलो" spoken, with each value of `languages` | the fields of section 4; the words reach the window and Claude unchanged |
| K8 | Spoken replies through ElevenLabs: Devanagari, Hinglish, English, `Ho gaya. The file is in Documents.`; "मैं जार्विस हूँ।" with a wake model that always gives 0.9 | `language_code` is `hi`; `hi`; missing; `hi` and missing; no hit while it plays |
| K9 | No ElevenLabs key: two typed Hinglish requests with replies of three sentences, the last one English; an English request; a card after a Hinglish one | silent, never SPEAKING, the notice once; heard; the card's English line is heard |
| K10 | ElevenLabs fails at sentence 2 of 3 Hindi ones, and at a card's Hindi line | the first as a tone, the others left out, the outage's notice with "in English only" and no notice `hindi`; the English line by Piper |
| K11 | `hindi_unsure`; `hindi_silence` seven times | "क्या हुआ" never reaches Claude, and Jarvis says that it didn't catch that; Whisper gets none of the first six silent recordings, and the fourth to sixth go in the modest form; the seventh goes only to Whisper, and the notice for `bad_answer` is there |
| K12 | No key, last language Hindi, Whisper gives: "Kitna ho gaya" (-0.3); "Can you do the guy" (-0.8); "Nahi." and "Stop." (-0.9), each at a card; "What time is it?" (-0.3). Then last language English: "Can you do the guy" (-0.8) | the first two aren't sent, both sentences of section 4 are heard, the notice comes once; declined; stopped; the last two are sent with `Input: spoken, English only` |
| K13 | An ASK card, last language Hindi, ElevenLabs hears "हाँ।"; "हाँ?"; "नहीं।"; "ठीक है, मत करो।"; "कर दो ना।"; the card of a script and "हाँ।"; Whisper gives "Han." (-0.2) | approved; asked again in Hindi; declined; declined; asked again; approved; asked again |
| K14 | Typed at an ordinary card and at the card of a script: "haan", "thik h", "nhi", "ni", "rehne de", "haan?", "haan lekin" | approved twice; declined twice; stopped; the hint, and the text stays in the box |
| K15 | Every line of section 8 after a Hindi message, then after "ok", then after an English sentence | Hindi word for word; still Hindi; English |
| K16 | The reminders `दूध लाना है`, `doodh lana hai` and `call the bank`, on time and late, with ElevenLabs and without | section 8 |
| K17 | F1 with Devanagari in a reply, a card, a step, a notice and the input; `languages` `"xx"`; the examples for secrets; the voices of FEATURE-1 5, with Hindi for `Frank` | looked at, no sign above or below a line is cut off; the notice of SPEC 9.2; as in section 9; the same places, but in 2027 `Frank` stands before `Dev` |
| K18 | Group H, K7 and K15 with `languages` `en` | as in feature 1; everything Jarvis says by itself is English |
| K19 | **[owner] [key]** Ten typed messages in the owner's own style, such as "kal sbh 8 bje yad dila dena dudh lana h" and "downloads m pdf dhundo"; the sentences of section 8, heard or read | answers in Hinglish; names, dates and the reminder's text are clean; the sentences sound natural, and what doesn't is changed |
| K20 | **[owner] [key] [mic] [speakers]** Five requests each in Hindi, mixed and English; at a card five times each "haan", "haan?", "nahi" and a laugh; three voices in Hindi | no laugh and no "haan?" approves; write down from the log `language`, `letters`, `question`, `lowest` and the speech frames, and which voice sounds best |
| K21 | **[owner] [mic]** ElevenLabs off, last language Hindi: ten Hindi and ten English sentences | nothing is done because of the Hindi ones; write down which of the three ways caught them, and how many English ones were refused |

## 12. README and SPEC 10.5

New section after the one about ElevenLabs, in place of anything the README has said about Hindi until now:

```markdown
## Hindi and Hinglish

Type in English, Hindi or Hinglish, mixed and in short spellings if you like: "Rahul ko msg kro ki main 10 minute late hoon." Jarvis answers in the same language and letters. It does so in other languages too: Punjabi, Haryanvi, Bengali, Marathi, Gujarati, Tamil, Telugu, Kannada, Malayalam, Odia, Assamese, Urdu, Nepali, Sindhi, Bhojpuri, Rajasthani, Maithili, Chhattisgarhi and Konkani from India, and Korean, Japanese, German, French, Spanish, Chinese, Arabic, Russian and 22 more from the rest of the world. To talk with it in any but English you need ElevenLabs (see above), because what is built in knows only English. Without it, those answers are only on the screen. Jarvis finds out by itself which language it is, and changes when you do. If it often takes yours for a similar one, such as Punjabi for Hindi, click the name beside "Voice" and choose it under "The language you talk in". Haryanvi, Bhojpuri, Rajasthani, Maithili and Chhattisgarhi are read aloud by the Hindi voice, Konkani by the Marathi one.

Yes: "haan", "theek hai", "kar do". No: "nahi", "mat karo". Stop: "ruko", "bas", "rehne do". "Band karo" alone also stops Jarvis; to close something, say what: "Chrome band karo". If Jarvis isn't sure, it asks again. The window itself stays in English.
```

New row in the settings: `languages`: "What Jarvis listens for: `both`, `en` or `hi`. Choose one if it often takes one language for the other."

## 13. What is assumed, the riskiest first

| | Assumed | If it is wrong |
|---|---|---|
| 1 | With `hi` and `en`, ElevenLabs writes mixed speech down well, English as English and Hindi in Devanagari | English requests arrive in Devanagari, and the answers come in Hindi: `languages` narrows it to one |
| 2 | The three ways of section 4 catch most of what Whisper invents from Hindi | Claude gets an odd request; anything risky still needs a card. K21 measures it. |
| 3 | A spoken "हाँ" has at least 4 speech frames and a `lowest` of at least -0.3 | Jarvis asks again, and a click works. K20 |
| 4 | ElevenLabs writes a question mark after "हाँ?", and never writes a laugh as "हाँ" | a "pardon?" or a laugh counts as a yes at a card. K20 |
| 5 | A voice made for English speaks understandable Hindi, also Hinglish in Latin letters with Hindi number words in it | a poor accent; the owner picks a voice marked "Hindi" in the panel |
| 6 | The Hindi sentences sound natural; no native speaker has read them | stiff or odd wording. K19 |
