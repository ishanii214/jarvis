"""Recognising passwords, keys and card numbers in a text."""

from __future__ import annotations

import re
import unicodedata

KNOWN_KEYS = re.compile(
    r"sk-ant-|sk-[A-Za-z0-9]{20,}|\bsk_[A-Za-z0-9]{20,}|ghp_|github_pat_|xoxb-|xoxp-|AKIA[A-Z0-9]{16}"
    r"|AIza[\w-]{30,}|-----BEGIN"
)
LONG_NUMBER = re.compile(r"\d(?:[\s\-\u2010-\u2015]?\d){12,18}")
# \b takes the vowel signs of Hindi for the end of a word.
START, END = r"(?<![\w\u0900-\u0963])", r"(?![\w\u0900-\u0963])"
NAMES = (
    f"{START}(?:password|passcode|passphrase|pin|otp|cvv|cvc|api key|secret key|private key|access token|recovery code"
    f"|पासवर्ड|पासकोड|पिन|ओटीपी){END}(?! manager{END})"
)
NAMED = re.compile(rf"{NAMES}.{{0,40}}?(?:{START}is{END}|[:=])\s*\S", re.IGNORECASE | re.DOTALL)
# In Hindi the word for "is" mostly comes last: "ATM ka pin 4821 hai". But what it is may also follow, as in "password
# badal diya hai, ab hunter2", so with an "is" in it the whole sentence counts.
IS = r"(?:hai|hain|h|है|हैं)"
IN_SENTENCE = rf"(?:[^.!?।\n]|[.!?](?=\S|\s{IS}{END}))"
NAMED_IN_HINDI = re.compile(
    rf"{NAMES}\s+(?:{IS}[\s.…]+|(?=\S{IN_SENTENCE}{{0,80}}\s{IS}{END}))(\S{IN_SENTENCE}*)", re.IGNORECASE
)
# The words for talking about a password without telling it, as in "password change karna hai", "OTP nahi aa raha hai"
# or "PIN kya hai". Any other word there may be the password.
COMMON = frozenset(
    """
    password passcode pin otp code change reset update save expire expired wrong same kar karna karni karne kara
    karo karke karta karti karte kiya kiye karwana karwani badal badalna badalni badalne badla badli bhool bhul
    bhoolna bhula bhoola gaya gayi gai gaye gya gyi aa aana aata aati aaya aayi aaye aya ayi raha rahi rahe rha rhi
    rhe ja jaana jana jata jati de dena deni diya di diye le lena leni liya li bhej bhejna bhejni bheja bheji daal
    dal daalna dalna daala dala bata batana batani bataya likhna likha dekh dekhna dekha mil milna mila mili poochna
    puchna poocha pucha rakhna rakhni rakha kharidna kharidni chahiye ho hona hota hoti hua hui tha thi yaad pata
    maloom galat sahi alag purana purani naya nayi zaroori zaruri dono kya kyu kyun kyon kahan kaha kaun kaunsa
    kaunsi konsa kiska kiski kiske kisko kab kaise nahi nahin nai nhi mat na abhi ab kal aaj parso phir fir baad
    pehle jaldi roz ke ka ki ko se me mein par pe bhi hi to toh aur ya liye paas saath mera meri mere mujhe main
    maine apna apni apne uska uski uske usko usne aap aapka aapki aapke kisi koi sab hai hain h hu hun hoon
    do dedo dijiye lo lijiye kijiye karein karunga karungi karenge bhejo bhejiye batao bataiye bolo dekho likho daalo
    dalo dobara wapas turant kyunki lekin agar please plz hoga jaye jayega pa paya sakta sakti sakte
    बदल बदलना बदलनी बदलने बदला बदली कर करना करनी करने करो करके किया भूल भूलना भूला गया गयी गई गए आ आना आता आती आया
    आयी आई आए रहा रही रहे जा जाना दे देना देनी दिया ले लेना लेनी लिया भेज भेजना भेजनी भेजा डाल डालना डाला बता बताना
    बताया लिखना लिखा देख देखना देखा मिल मिलना मिला मिली पूछना पूछा रखना रखा चाहिए हो होना होता हुआ हुई था थी याद पता
    मालूम गलत सही अलग पुराना पुरानी नया नयी नई जरूरी दोनों क्या क्यों कहाँ कहां कौन कौनसा किसका किसकी किसके किसको कब
    कैसे नहीं मत न ना अभी अब कल आज फिर बाद पहले जल्दी के का की को से में पर भी ही तो और या लिए पास साथ मेरा मेरी
    मेरे मुझे मैं मैंने अपना अपनी अपने उसका उसकी उसके उसको उसने आप आपका आपकी आपके किसी कोई सब है हैं हूँ हूं
    दो दीजिए लो लीजिए कीजिए करें भेजो भेजिए बताओ बताइए बोलो देखो लिखो डालो दोबारा वापस तुरंत क्योंकि लेकिन अगर
    प्लीज होगा जाए जाएगा पा पाया सकता सकती सकते पासवर्ड पिन
    ओटीपी कोड
    """.split()
)
DOT_BELOW = "\u093c"
# In India a PIN code is a postal code, and part of every address.
POSTAL_CODE = re.compile(rf"(?:\bpin[ -]?code\b|पिन ?कोड{END})(\D{{0,40}}?)[1-9]\d\d ?\d{{3}}(?! ?\d)", re.IGNORECASE)
OF_A_BANK_OR_PHONE = re.compile(r"\b(?:atm|upi|bank|card|sim|phone|mobile|lock|login|app)\b", re.IGNORECASE)
LONG_RUN = re.compile(r"[A-Za-z0-9+/_=-]{24,}")
FEWEST_TOUCHES = 4


def looks_secret(text: str) -> bool:
    if not OF_A_BANK_OR_PHONE.search(text):
        text = POSTAL_CODE.sub(r"postal code\1x", text)
    if KNOWN_KEYS.search(text) or NAMED.search(text):
        return True
    if any(_holds_another_word(found[1]) for found in NAMED_IN_HINDI.finditer(text)):
        return True
    if any(_passes_luhn(match[0]) for match in LONG_NUMBER.finditer(text)):
        return True
    return any(_looks_random(run) for run in LONG_RUN.findall(text))


def _passes_luhn(number: str) -> bool:
    """The check digit that every payment card has."""
    digits = [int(digit) for digit in number if digit.isdigit()]
    doubled = [digit * 2 - 9 if digit > 4 else digit * 2 for digit in digits[-2::-2]]
    return (sum(digits[-1::-2]) + sum(doubled)) % 10 == 0


def _looks_random(run: str) -> bool:
    touches = len(re.findall(r"(?=[A-Za-z]\d|\d[A-Za-z])", run))
    return bool(re.search("[a-z]", run) and re.search("[A-Z]", run)) and touches >= FEWEST_TOUCHES


def _holds_another_word(words: str) -> bool:
    plain = unicodedata.normalize("NFD", words).replace(DOT_BELOW, "").lower()
    return any(word not in COMMON for word in re.split(r"[\s,;:()\"'…-]+", plain) if word)
