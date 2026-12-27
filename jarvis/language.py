"""Which language a text is in. The owner writes English, Hindi, and Hinglish: Hindi in Latin letters, mostly mixed. And
any other language in tongues.py: most of those give themselves away by their letters, the others by their small words."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

from jarvis.tongues import TONGUES, code_of

# "en", "hi" or another code of the table in tongues.py
Language = str

# Hindi words in Latin letters that hardly ever stand in an English text.
HINDI_WORDS = frozenset(
    """
    aaj aana aao aap aapka aapke aapki aapko aaya abhi accha acha achha agar aisa aisi apna apne apni aur awaaz awaz
    baad baat badal badha badhao badlo bahut baje baki bana banao bas bata batao bhai bhej bhejo bhi bhot bna bnao
    bohot bol bola bolna bolo bta btao chahie chahiye chal chala chalana chalao chalo chalu chla chup dekh dekho
    dhanyavaad dhoondo dhundho dhundo dikha dikhana dikhao dikhe dila dilana dilao dobara dono dubara ek gaana gaane
    galat gana gane gaya gaye gayi gya gye gyi h haan hai hain hamara hata hatao hme hoga hogaya hogi hogya hona hoon
    htao hua hui hume humein iska iske iski isko isliye jaana jaise jaldi jao jaruri jawab jayega jod joda ka kaam kab
    kaha kahan kaisa kaise kaisi kar kare karega karegi karenge karke karna karo karta karte karti kaun ke khol khola
    kholna kholo khud khul ki kidhar kisi kisko kitna kitne kitni kiya ko kr krdo kre krke krna krni kro krte kuch kya
    kyon kyu kyun kyunki laga lagao lekin lgao likh likha likhna likho liye mausam meeko mein meko mera meri milega
    milta mujhe mujhko naam nahi nahin namaste naya naye nayi nhi ni nikal nikalo padhna padho paisa paise pata pehle
    phir pichla pichle puchna pucho raat raha rahe rahi rakh rakhna rakho rha rhe rhi rkho roko ruko saare saari saath
    sab sabhi sabko sahi sakta sakte sakti samajh samjha samjhao sare sath shaam shayad shukriya sirf skta skte subah
    subha suna sunao tha theek thik thoda thodi tk toh tumhara tumhari tumhe unka uska uske uski usko uthana uthao
    wahan wala wale wali wapas woh yaad yaar yad yahan yahi ye yeh zaroor
    """.split()
)
# How the Unicode names of the letters begin that go with the Latin alphabet
LATIN = ("LATIN ", "MODIFIER LETTER ", "MICRO SIGN", "FEMININE ORDINAL", "MASCULINE ORDINAL")
# Everything in the block but the two signs that end a sentence, which other languages use too.
DEVANAGARI = re.compile("[\u0900-\u0963\u0966-\u097f]")

# The alphabets that tell the language, or the family of languages, by themselves
SCRIPTS = (
    ("\u0900", "\u097f", "hi"), ("\u0980", "\u09ff", "bn"), ("\u0a00", "\u0a7f", "pa"), ("\u0a80", "\u0aff", "gu"),
    ("\u0b00", "\u0b7f", "or"), ("\u0b80", "\u0bff", "ta"), ("\u0c00", "\u0c7f", "te"), ("\u0c80", "\u0cff", "kn"),
    ("\u0d00", "\u0d7f", "ml"), ("\u0e00", "\u0e7f", "th"), ("\u0370", "\u03ff", "el"), ("\u1f00", "\u1fff", "el"),
    ("\u0400", "\u052f", "ru"), ("\u0590", "\u05ff", "he"), ("\u0600", "\u06ff", "ar"), ("\u0750", "\u077f", "ar"),
    ("\u1100", "\u11ff", "ko"), ("\uac00", "\ud7af", "ko"), ("\u3040", "\u30ff", "ja"), ("\u3400", "\u9fff", "zh"),
)  # fmt: skip
# Letters that only one of the languages with the same alphabet has. The first that fits counts. Without any of them it
# goes on as it was.
OWN_LETTERS = {
    "bn": (("as", "ৰৱ"), ("bn", "র")),
    "ru": (("uk", "іїєґ"), ("ru", "ыэъё")),
    "ar": (("sd", "ٻڄڃڀٺڌڏڊڙڳڱڻڦڪ"), ("ur", "ٹڈڑںےھہ"), ("fa", "پچژگیک"), ("ar", "ةىأإيك")),
}
# The same for words, in the alphabet of Hindi
HINDI_ONLY = frozenset(
    "है हैं हूँ हो का की के में को से ने और पर नहीं क्या कैसे कैसा कैसी कब कहाँ क्यों यह वह ये वो मुझे मेरा मेरी मेरे आप आपका तुम करो "
    "कर दो खोलो बताओ दिखाओ भेजो लिखो अभी आज कल था थी थे रहा रही रहे हाँ चाहिए इस उस गया गई".split()
) - {"हो", "ने", "कर", "के", "का", "को", "की"}
# And words of Marathi and Nepali that Hindi doesn't have
OWN_WORDS = {
    "mr": frozenset(
        "आहे आहेत आहेस आणि नाही नको काय मला तुला तुम्ही आम्ही उघडा सांगा करा माझे माझी माझा मध्ये झाले झाला होते आता कसे कसा "
        "कुठे कधी बंद चालू पाठवा दाखवा शोधा लिहा हवामान होय".split()
    ) - {"बंद", "चालू"},
    "ne": frozenset(
        "छ छन् छु छैन हो होइन गर्नुहोस् गर मलाई तपाईं तपाईंको मेरो छौ भयो हुन्छ खोल्नुहोस् भन्नुहोस् पठाउनुहोस् अहिले कस्तो कति "
        "देखाउनुहोस् लेख्नुहोस् पनि गर्न हुनेछ र".split()
    ) - {"हो", "गर", "र", "छ"},
}
# Small words that hardly any sentence does without. Those that English or Hindi in Latin letters has too are left out.
SMALL_WORDS = {
    code: frozenset(words.split())
    for code, words in {
        "de": "der das und ist nicht ich du wie ein eine einen mir mich mit für auf wird sind kannst bitte öffne zeig "
        "heute auch dem den im zu von wetter schreib mach guten danke warum wo bin habe",
        "fr": "le les des est et une je tu vous nous pas pour dans avec sur quel quelle ouvre ouvrez moi mon ma ce qui "
        "que du au aux il elle bonjour merci fait aujourd'hui l'heure montre c'est où s'il suis",
        "es": "el los las es y una qué que por para con abre abrir dime mi del cómo está hace hoy hola gracias cuál "
        "quiero puedes yo muy pero más busca tiempo escribe",
        "pt": "o os as é e uma um não que por para com abre abra me meu minha do da dos das no na você está hoje olá "
        "obrigado obrigada qual quero pode eu muito mas mais tempo como faça",
        "it": "il gli è e una un che per con apri dimmi mi mio mia del della di oggi ciao grazie quale voglio puoi "
        "io molto ma più cosa come fa tempo sono questo scrivi",
        "nl": "de het een en ik je jij niet van voor op met wat hoe mij mijn kun kunt zijn dit dat vandaag hallo dank "
        "weer naar graag open ook",
        "sv": "och att det är en ett jag du inte på för med som vad hur mig min öppna idag hej tack kan vädret av den",
        "da": "og at det er en et jeg du ikke på for med som hvad hvordan mig min åbn dag hej tak kan vejret af den",
        "no": "og å det er en et jeg du ikke på for med som hva hvordan meg min åpne dag hei takk kan været av den",
        "pl": "i w nie na się jest z do to co jak mi mnie mój moja otwórz dzisiaj dziś cześć dziękuję proszę czy "
        "pogoda jaka jaki pokaż dla ale",
        "cs": "a je se na to co jak mi mě můj moje otevři dnes ahoj děkuji prosím jaké počasí ukaž pro ale není že jsem",
        "ro": "și este nu în la un o ce cum mi-e deschide azi astăzi bună mulțumesc te rog care vremea pentru cu pe "
        "sunt arată-mi îmi",
        "hu": "a az és nem hogy egy van mi milyen nekem nyisd meg ma szia köszönöm kérlek az időjárás mutasd ez is",
        "fi": "ja on ei mikä miten minä sinä se että avaa tänään hei kiitos sää näytä minulle ole mitä kuinka tämä",
        "tr": "ve bir bu ne nasıl bana benim için aç bugün merhaba teşekkürler lütfen hava var yok mı mi mu mü "
        "değil çok ben sen göster söyle",
        "id": "yang dan di ini itu tidak apa bagaimana saya aku kamu anda buka hari halo terima kasih tolong cuaca "
        "untuk dengan ada ke dari bisa tunjukkan",
        "ms": "yang dan di ini itu tidak apa bagaimana saya awak anda buka hari helo terima kasih tolong cuaca "
        "untuk dengan ada ke dari boleh tunjukkan ialah hendak nak",
        "fil": "ang ng mga sa ay ako ikaw ko mo ba po hindi ano paano buksan ngayon kumusta salamat pakisabi panahon "
        "para may ito iyan na",
        "vi": "là và của không có tôi bạn cho một này mở hôm nay xin chào cảm ơn thời tiết như thế nào được với hãy",
        "sw": "na ya wa ni kwa hii hiyo mimi wewe yangu fungua leo habari asante tafadhali hali hewa nini vipi gani "
        "nataka unaweza kuhusu je",
    }.items()
}
ENGLISH_WORDS = frozenset(
    "the is are was and you it to of what how my your this that please open show tell with for in on can do does not i me "
    "a an be have will would which when where who why at from by or so if but there make give".split()
)
# Spoken, these are so close to Hindi that ElevenLabs often writes them down as Hindi.
SOUND_LIKE_HINDI = {"pa", "ur", "sd"}
FEW_WORDS = 4
TOO_FEW_TO_TELL = 2


class LastLanguage:
    """The language that the owner used last. Can be asked from any thread. It is false while there is only English.

    choice: the setting `language`. "auto": whichever is spoken. "both": Hindi and English. "en" and "hi": only that one.
    Any other code: mostly that one, and English.
    """

    def __init__(self, choice: str) -> None:
        self.now: Language = "en"
        self.choice = choice
        self.choose(choice)

    def __bool__(self) -> bool:
        return self.choice != "en"

    def choose(self, choice: str) -> None:
        self.choice = choice
        if choice not in ("auto", "both"):
            self.now = TONGUES[choice].base or choice

    def follow(self, text: str, heard: str = "") -> None:
        """text: what the owner typed, or what ElevenLabs heard. Where nobody could tell, nothing changes.

        heard: the language that ElevenLabs took it for, if it had to find that out by itself.
        """
        found = language_of(text, self.now)
        if heard in TONGUES and _may_be(heard, found, text):
            found = heard
        if found == "hi" and self.choice in SOUND_LIKE_HINDI:
            found = self.choice
        if found and self.choice not in ("en", "hi"):
            self.now = found


def listened_for(last: LastLanguage, is_answer: bool = False) -> dict[str, str]:
    """What ElevenLabs gets to know about the language before it listens. It never forces one, so another one is still
    understood. "auto": nothing at all, because then it finds out best. But of a word or two, such as an answer to a card,
    it can't tell the language, and then the one until here helps."""
    choice = last.choice
    if choice == "auto":
        if not is_answer:
            return {}
        choice = "both" if last.now in ("en", "hi") else last.now
    if choice in ("en", "hi"):
        return {"language_code": choice}
    known = "hi" if choice == "both" else TONGUES[choice].base or choice
    return {"language_code": known, "secondary_language_codes": "en"}


def _may_be(heard: Language, found: Language | None, text: str) -> bool:
    """The letters and the Hindi words count more than what ElevenLabs says, and one short word says nothing. Neither do a
    few English ones, such as "Thank you" and "open chrome": people put them into every language."""
    if heard == found:
        return True
    if heard == "en" and not found:
        return False
    if script := _script_of(text):
        return _family(script) == _family(heard)
    return found != "hi" and heard in SMALL_WORDS.keys() | {"en"} and len(words_of(text)) >= TOO_FEW_TO_TELL


def _family(language: Language) -> Language:
    """Languages with the same letters"""
    for family, others in (*OWN_LETTERS.items(), ("hi", (("mr", ""), ("ne", "")))):
        if language in (family, *(other for other, _ in others)):
            return family
    return language


def language_now(last: LastLanguage | None) -> Language:
    """What Jarvis itself speaks. None or false: the owner has chosen English for good."""
    return last.now if last else "en"


def chosen_language(last: LastLanguage | None) -> str:
    """The name of the one that the owner has chosen for talking, or "" if Jarvis finds out by itself."""
    return TONGUES[last.choice].name if last and last.choice in TONGUES and last.choice != "hi" else ""


def language_of(text: str, now: Language = "") -> Language | None:
    """None when nobody could tell, as with "ok" or "open chrome".

    now: the language until here. It goes on if nothing speaks for English but the letters.
    """
    if script := _script_of(text, now):
        return script
    words = [word for word in words_of(text.lower()) if any(map(_is_letter, word))]
    known = HINDI_WORDS.intersection(words)
    other = _by_small_words(words, len(known), now)
    if other:
        return other
    if len(known) > 1 or (len(words) <= FEW_WORDS and any(len(word) > 1 for word in known)):
        return "hi"
    if known or len(words) <= TOO_FEW_TO_TELL:
        return None
    return now if now in SMALL_WORDS and ENGLISH_WORDS.isdisjoint(words) else "en"


def language_to_say(text: str, now: Language) -> Language | None:
    """For the voice. A short sentence that tells nothing by itself is in the language until here."""
    return language_of(text, now) or (now if now in SMALL_WORDS else None)


def _script_of(text: str, now: Language = "") -> Language | None:
    """What the letters alone tell, if there are enough of them: at most twice as many words may have Latin ones."""
    words = [word for word in words_of(text.lower()) if any(map(_is_letter, word))]
    found = Counter(script for word in words if (script := _script_in(word)))
    if not found or len(words) - found.total() > 2 * found.total():
        return None
    # Japanese has Chinese letters too, but never for long without its own.
    script = "ja" if found["ja"] else found.most_common(1)[0][0]
    for language, letters in OWN_LETTERS.get(script, ()):
        if not set(letters).isdisjoint(text):
            return language
    if script == "hi":
        counts = {language: len(own.intersection(words)) for language, own in OWN_WORDS.items()}
        best = max(counts, key=counts.__getitem__)
        # A single word may be a name, or one that Hindi knows as well.
        if counts[best] > 1 or (counts[best] and len(words) <= FEW_WORDS):
            return best
        if not HINDI_ONLY.isdisjoint(words):
            return "hi"
    return now if _family(now) == script else script


def _script_in(word: str) -> Language | None:
    found = {script for char in word if (script := _script_at(char))}
    return "ja" if "ja" in found else next(iter(found), None)


def _script_at(char: str) -> Language | None:
    if char < "\u0370" or not _is_letter(char):
        return None
    return next((language for first, last, language in SCRIPTS if first <= char <= last), None)


def _by_small_words(words: list[str], hindi: int, now: Language) -> Language | None:
    """A language with Latin letters. It needs more of its small words than English and Hindi have there. Of several that
    fit, such as Danish and Norwegian, it is the one until here."""
    said = set(words)
    counts = {language: len(own & said) for language, own in SMALL_WORDS.items()}
    best = max(counts.values())
    has_accents = any(char.isalpha() and not char.isascii() for word in words for char in word)
    least = 1 if has_accents and len(words) <= FEW_WORDS else 2
    if best < least or best <= max(len(ENGLISH_WORDS & said), hindi):
        return None
    return now if counts.get(now) == best else next(language for language, count in counts.items() if count == best)


def has_devanagari(text: str) -> bool:
    return DEVANAGARI.search(text) is not None


def letters_of(text: str) -> str:
    """For the log, which never gets the words: "latin", "devanagari", "both", or "" for neither."""
    has_latin = any(char.isalpha() and not is_foreign(char) for char in text)
    if has_devanagari(text):
        return "both" if has_latin else "devanagari"
    return "latin" if has_latin else ""


def is_foreign(char: str) -> bool:
    """Whether it is a letter of another alphabet than the Latin one, or a digit of another script."""
    if char.isdecimal():
        return not char.isascii()
    return char.isalpha() and not unicodedata.name(char, "").startswith(LATIN)


def words_of(text: str) -> list[str]:
    """The runs of letters, digits and apostrophes. For \\w and isalnum() the vowel signs of Hindi would end a word."""
    return "".join(char if char == "'" or _is_letter(char) or char.isdecimal() else " " for char in text).split()


def _is_letter(char: str) -> bool:
    return unicodedata.category(char)[0] in "LM"
