"""Which language a text is in. The owner writes English, Hindi, and Hinglish: Hindi in Latin letters, mostly mixed."""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

Language = Literal["en", "hi"]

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

FEW_WORDS = 4
TOO_FEW_TO_TELL = 2


class LastLanguage:
    """The language that the owner used last. Can be asked from any thread."""

    def __init__(self, languages: str) -> None:
        self._never_changes = languages == "hi"
        self.now: Language = "hi" if self._never_changes else "en"

    def follow(self, text: str) -> None:
        """text: what the owner typed, or what ElevenLabs heard. Where nobody could tell, nothing changes."""
        found = language_of(text)
        if found and not self._never_changes:
            self.now = found


def language_now(last: LastLanguage | None) -> Language:
    """What Jarvis itself speaks. None: the owner has chosen English for good."""
    return last.now if last else "en"


def language_of(text: str) -> Language | None:
    """None when nobody could tell, as with "ok" or "open chrome"."""
    words = [word for word in words_of(text.lower()) if any(map(_is_letter, word))]
    in_devanagari = sum(has_devanagari(word) for word in words)
    known = HINDI_WORDS.intersection(words)
    if in_devanagari and len(words) - in_devanagari <= 2 * in_devanagari:
        return "hi"
    if len(known) > 1 or (len(words) <= FEW_WORDS and any(len(word) > 1 for word in known)):
        return "hi"
    return None if known or len(words) <= TOO_FEW_TO_TELL else "en"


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
