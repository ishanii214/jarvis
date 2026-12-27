"""The languages the owner can talk in, and for each what Jarvis says by itself, and how people say yes, no and stop.

Claude writes every answer itself, in any language. Here stands only what has to work without Claude. English and Hindi
have far more lines of their own, in lines.py and voice/text.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field

INDIA, WORLD = "India", "World"


@dataclass(frozen=True)
class Tongue:
    """name: in English. own: as its speakers write it. iso3: the code with three letters, which ElevenLabs sends.

    base: for a language that no recogniser and no voice knows by name, the one next to it that they do know.
    lines: by the names in LINES. no: any of these words makes an answer a no. yes and stop: all that was said.
    """

    name: str
    own: str
    iso3: str
    group: str = WORLD
    base: str = ""
    lines: dict[str, str] = field(default_factory=dict)
    yes: str = ""
    no: str = ""
    stop: str = ""


LINES = (
    "not_heard", "pc_stays_on", "yes_or_no", "one_moment", "done", "step_limit",
    "shut_down", "restart", "sleep", "reminder", "late_reminder", "look_first", "trouble",
)  # fmt: skip


def _tongue(name: str, own: str, iso3: str, lines: str, yes: str, no: str, stop: str, group: str = WORLD) -> Tongue:
    """lines: one below the other, in the order of LINES."""
    return Tongue(name, own, iso3, group, "", dict(zip(LINES, lines.strip().split("\n"), strict=True)), yes, no, stop)


TONGUES: dict[str, Tongue] = {
    "en": Tongue("English", "English", "eng"),
    "hi": Tongue("Hindi", "हिन्दी", "hin", INDIA),
    "pa": _tongue("Punjabi", "ਪੰਜਾਬੀ", "pan", """
ਮਾਫ਼ ਕਰਨਾ, ਠੀਕ ਤਰ੍ਹਾਂ ਸੁਣਿਆ ਨਹੀਂ।
ਠੀਕ ਤਰ੍ਹਾਂ ਸੁਣਿਆ ਨਹੀਂ, ਇਸ ਲਈ ਕੰਪਿਊਟਰ ਚਾਲੂ ਰਹੇਗਾ।
ਮਾਫ਼ ਕਰਨਾ, ਹਾਂ ਜਾਂ ਨਹੀਂ? ਇੱਕ ਵਾਰ ਫਿਰ ਦੱਸੋ।
ਇੱਕ ਮਿੰਟ।
ਹੋ ਗਿਆ।
ਇਸ ਕੰਮ ਵਿੱਚ {n} ਕਦਮ ਹੋ ਚੁੱਕੇ ਹਨ ਅਤੇ ਇਹ ਅਜੇ ਬਾਕੀ ਹੈ। ਅੱਗੇ ਵਧਾਂ?
ਤੀਹ ਸਕਿੰਟਾਂ ਵਿੱਚ ਕੰਪਿਊਟਰ ਬੰਦ ਹੋ ਜਾਵੇਗਾ।
ਤੀਹ ਸਕਿੰਟਾਂ ਵਿੱਚ ਕੰਪਿਊਟਰ ਰੀਸਟਾਰਟ ਹੋ ਜਾਵੇਗਾ।
ਤੀਹ ਸਕਿੰਟਾਂ ਵਿੱਚ ਕੰਪਿਊਟਰ ਸਲੀਪ ਵਿੱਚ ਚਲਾ ਜਾਵੇਗਾ।
ਯਾਦ ਕਰਵਾ ਦਿਆਂ: {text}
ਇਸ ਦੌਰਾਨ ਇੱਕ ਰਿਮਾਈਂਡਰ ਸੀ: {text}
ਸਕ੍ਰੀਨ ਉੱਤੇ ਇੱਕ ਚੀਜ਼ ਵੇਖ ਲਓ। ਅੱਗੇ ਵਧਾਂ?
ਕੁਝ ਗੜਬੜ ਹੋ ਗਈ ਹੈ। ਵੇਰਵਾ ਸਕ੍ਰੀਨ ਉੱਤੇ ਹੈ।
""", "ਹਾਂ, ਹਾਂ ਜੀ, ਹਾਂਜੀ, ਜੀ ਹਾਂ, ਠੀਕ ਹੈ, ਕਰੋ, ਕਰ ਦਿਓ, ਕਰ ਦੇ, ਬਿਲਕੁਲ, ਜ਼ਰੂਰ, ha, haan, haanji, ਓਕੇ",
        "ਨਹੀਂ, ਨਾ, ਨਾਂ, ਨਹੀ, ਨਾਂਹ, ਮਤ, ਰੁਕੋ, ਰਹਿਣ", "ਰੁਕੋ, ਰੁਕ, ਰੁਕ ਜਾਓ, ਰੁਕ ਜਾ, ਬਸ, ਬੱਸ, ਬੱਸ ਕਰੋ, ਬਸ ਕਰੋ, ਚੁੱਪ, ਚੁੱਪ ਕਰੋ, ਬੰਦ ਕਰੋ, ਰਹਿਣ ਦਿਓ, ਸਟਾਪ", INDIA),
    "bn": _tongue("Bengali", "বাংলা", "ben", """
দুঃখিত, ঠিকমতো শুনতে পাইনি।
ঠিকমতো শুনতে পাইনি, তাই কম্পিউটার চালু থাকবে।
দুঃখিত, হ্যাঁ না না? আরেকবার বলুন।
এক মিনিট।
হয়ে গেছে।
এই কাজে {n}টি ধাপ হয়ে গেছে, কিন্তু কাজ এখনও বাকি। এগিয়ে যাব?
ত্রিশ সেকেন্ডের মধ্যে কম্পিউটার বন্ধ হবে।
ত্রিশ সেকেন্ডের মধ্যে কম্পিউটার রিস্টার্ট হবে।
ত্রিশ সেকেন্ডের মধ্যে কম্পিউটার স্লিপে যাবে।
মনে করিয়ে দিচ্ছি: {text}
এর মধ্যে একটি রিমাইন্ডার ছিল: {text}
স্ক্রিনে একটা জিনিস দেখে নিন। এগিয়ে যাব?
কিছু একটা সমস্যা হয়েছে। বিস্তারিত স্ক্রিনে আছে।
""", "হ্যাঁ, হ্যা, হাঁ, জি, জি হ্যাঁ, ঠিক আছে, করো, করুন, করে দাও, করে দিন, অবশ্যই, আচ্ছা",
        "না, নাহ, নয়, থামো, থামুন, থাক, কোরো না", "থামো, থামুন, থাম, চুপ, চুপ করো, চুপ করুন, বন্ধ করো, বন্ধ করুন, বাতিল, থাক, স্টপ", INDIA),
    "mr": _tongue("Marathi", "मराठी", "mar", """
माफ करा, नीट ऐकू आले नाही.
नीट ऐकू आले नाही, म्हणून कॉम्प्युटर चालू राहील.
माफ करा, हो की नाही? पुन्हा एकदा सांगा.
एक मिनिट.
झाले.
यासाठी {n} पायऱ्या झाल्या आहेत आणि काम अजून बाकी आहे. पुढे जाऊ का?
तीस सेकंदांत कॉम्प्युटर बंद होईल.
तीस सेकंदांत कॉम्प्युटर रीस्टार्ट होईल.
तीस सेकंदांत कॉम्प्युटर स्लीपमध्ये जाईल.
आठवण करून देतो: {text}
दरम्यान एक रिमाइंडर होता: {text}
स्क्रीनवर एक गोष्ट पाहून घ्या. पुढे जाऊ का?
काहीतरी चूक झाली आहे. तपशील स्क्रीनवर आहे.
""", "हो, होय, हो हो, ठीक आहे, करा, कर, करून टाका, नक्की, चालेल, हां, बरं",
        "नाही, नको, नका, नकोस, थांबा, थांब, राहू", "थांबा, थांब, बस, पुरे, गप्प बसा, शांत राहा, बंद करा, बंद कर, रद्द करा, राहू दे, राहू द्या, स्टॉप", INDIA),
    "gu": _tongue("Gujarati", "ગુજરાતી", "guj", """
માફ કરશો, બરાબર સંભળાયું નહીં.
બરાબર સંભળાયું નહીં, એટલે કમ્પ્યુટર ચાલુ રહેશે.
માફ કરશો, હા કે ના? ફરી એકવાર કહો.
એક મિનિટ.
થઈ ગયું.
આમાં {n} પગલાં થઈ ગયાં છે અને કામ હજી બાકી છે. આગળ વધું?
ત્રીસ સેકન્ડમાં કમ્પ્યુટર બંધ થશે.
ત્રીસ સેકન્ડમાં કમ્પ્યુટર રીસ્ટાર્ટ થશે.
ત્રીસ સેકન્ડમાં કમ્પ્યુટર સ્લીપમાં જશે.
યાદ અપાવું છું: {text}
આ દરમિયાન એક રિમાઇન્ડર હતું: {text}
સ્ક્રીન પર એક વસ્તુ જોઈ લો. આગળ વધું?
કંઈક ગડબડ થઈ છે. વિગતો સ્ક્રીન પર છે.
""", "હા, હા જી, જી હા, ઠીક છે, બરાબર, કરો, કરી દો, કરી નાખો, ચોક્કસ, ઓકે",
        "ના, નહીં, નહિ, નથી, રોકો, રહેવા, ઊભા", "રોકો, રોકાઓ, ઊભા રહો, બસ, બસ કરો, ચૂપ, ચૂપ રહો, બંધ કરો, રદ કરો, રહેવા દો, સ્ટોપ", INDIA),
    "ta": _tongue("Tamil", "தமிழ்", "tam", """
மன்னிக்கவும், சரியாகக் கேட்கவில்லை.
சரியாகக் கேட்கவில்லை, அதனால் கணினி இயங்கிக்கொண்டே இருக்கும்.
மன்னிக்கவும், ஆமாவா இல்லையா? மீண்டும் ஒருமுறை சொல்லுங்கள்.
ஒரு நிமிடம்.
முடிந்தது.
இதில் {n} படிகள் முடிந்துவிட்டன, வேலை இன்னும் மீதமுள்ளது. தொடரலாமா?
முப்பது வினாடிகளில் கணினி அணைக்கப்படும்.
முப்பது வினாடிகளில் கணினி மறுதொடக்கம் ஆகும்.
முப்பது வினாடிகளில் கணினி உறக்க நிலைக்குச் செல்லும்.
நினைவூட்டல்: {text}
இதற்கிடையில் ஒரு நினைவூட்டல் இருந்தது: {text}
திரையில் ஒன்றைப் பாருங்கள். தொடரலாமா?
ஏதோ தவறு நடந்துவிட்டது. விவரங்கள் திரையில் உள்ளன.
""", "ஆமா, ஆம், ஆமாம், சரி, சரிங்க, செய், செய்யுங்கள், செய்யுங்க, நிச்சயமாக, ஓகே",
        "இல்லை, இல்ல, வேண்டாம், வேணாம், கூடாது, நிறுத்து, நிறுத்துங்கள்", "நிறுத்து, நிறுத்துங்கள், நிறுத்துங்க, நில், போதும், அமைதி, ரத்து செய், விடு, ஸ்டாப்", INDIA),
    "te": _tongue("Telugu", "తెలుగు", "tel", """
క్షమించండి, సరిగ్గా వినపడలేదు.
సరిగ్గా వినపడలేదు, కాబట్టి కంప్యూటర్ ఆన్‌లోనే ఉంటుంది.
క్షమించండి, అవునా కాదా? మరోసారి చెప్పండి.
ఒక్క నిమిషం.
అయిపోయింది.
దీనిలో {n} దశలు అయ్యాయి, పని ఇంకా మిగిలి ఉంది. కొనసాగించాలా?
ముప్పై సెకన్లలో కంప్యూటర్ ఆఫ్ అవుతుంది.
ముప్పై సెకన్లలో కంప్యూటర్ రీస్టార్ట్ అవుతుంది.
ముప్పై సెకన్లలో కంప్యూటర్ స్లీప్‌లోకి వెళ్తుంది.
గుర్తు చేస్తున్నాను: {text}
ఈలోగా ఒక రిమైండర్ ఉంది: {text}
స్క్రీన్‌పై ఒకటి చూడండి. కొనసాగించాలా?
ఏదో సమస్య వచ్చింది. వివరాలు స్క్రీన్‌పై ఉన్నాయి.
""", "అవును, సరే, ఔను, చేయండి, చేయి, చెయ్యి, చెయ్యండి, తప్పకుండా, ఓకే",
        "కాదు, వద్దు, లేదు, ఆపు, ఆపండి, ఆగు, ఆగండి", "ఆపు, ఆపండి, ఆగు, ఆగండి, చాలు, నిశ్శబ్దం, రద్దు చేయి, రద్దు చేయండి, వదిలేయి, వదిలేయండి, స్టాప్", INDIA),
    "kn": _tongue("Kannada", "ಕನ್ನಡ", "kan", """
ಕ್ಷಮಿಸಿ, ಸರಿಯಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ.
ಸರಿಯಾಗಿ ಕೇಳಿಸಲಿಲ್ಲ, ಆದ್ದರಿಂದ ಕಂಪ್ಯೂಟರ್ ಆನ್ ಆಗಿಯೇ ಇರುತ್ತದೆ.
ಕ್ಷಮಿಸಿ, ಹೌದಾ ಇಲ್ಲವಾ? ಇನ್ನೊಮ್ಮೆ ಹೇಳಿ.
ಒಂದು ನಿಮಿಷ.
ಆಯಿತು.
ಇದರಲ್ಲಿ {n} ಹಂತಗಳು ಮುಗಿದಿವೆ, ಕೆಲಸ ಇನ್ನೂ ಬಾಕಿ ಇದೆ. ಮುಂದುವರಿಸಲಾ?
ಮೂವತ್ತು ಸೆಕೆಂಡುಗಳಲ್ಲಿ ಕಂಪ್ಯೂಟರ್ ಆಫ್ ಆಗುತ್ತದೆ.
ಮೂವತ್ತು ಸೆಕೆಂಡುಗಳಲ್ಲಿ ಕಂಪ್ಯೂಟರ್ ರೀಸ್ಟಾರ್ಟ್ ಆಗುತ್ತದೆ.
ಮೂವತ್ತು ಸೆಕೆಂಡುಗಳಲ್ಲಿ ಕಂಪ್ಯೂಟರ್ ಸ್ಲೀಪ್‌ಗೆ ಹೋಗುತ್ತದೆ.
ನೆನಪಿಸುತ್ತಿದ್ದೇನೆ: {text}
ಈ ನಡುವೆ ಒಂದು ರಿಮೈಂಡರ್ ಇತ್ತು: {text}
ಪರದೆಯ ಮೇಲೆ ಒಂದನ್ನು ನೋಡಿ. ಮುಂದುವರಿಸಲಾ?
ಏನೋ ತೊಂದರೆಯಾಗಿದೆ. ವಿವರಗಳು ಪರದೆಯ ಮೇಲಿವೆ.
""", "ಹೌದು, ಸರಿ, ಹೂಂ, ಮಾಡಿ, ಮಾಡು, ಖಂಡಿತ, ಆಯ್ತು, ಓಕೆ",
        "ಇಲ್ಲ, ಬೇಡ, ಅಲ್ಲ, ನಿಲ್ಲಿಸಿ, ನಿಲ್ಲಿಸು, ನಿಲ್ಲು", "ನಿಲ್ಲಿಸಿ, ನಿಲ್ಲಿಸು, ನಿಲ್ಲು, ನಿಲ್ಲಿ, ಸಾಕು, ಸುಮ್ಮನಿರು, ಸುಮ್ಮನಿರಿ, ರದ್ದು ಮಾಡಿ, ಬಿಡು, ಬಿಡಿ, ಸ್ಟಾಪ್", INDIA),
    "ml": _tongue("Malayalam", "മലയാളം", "mal", """
ക്ഷമിക്കണം, ശരിക്ക് കേട്ടില്ല.
ശരിക്ക് കേട്ടില്ല, അതുകൊണ്ട് കമ്പ്യൂട്ടർ ഓണായിത്തന്നെ ഇരിക്കും.
ക്ഷമിക്കണം, അതെ എന്നോ അല്ല എന്നോ? ഒരിക്കൽ കൂടി പറയൂ.
ഒരു മിനിറ്റ്.
കഴിഞ്ഞു.
ഇതിൽ {n} ഘട്ടങ്ങൾ കഴിഞ്ഞു, ജോലി ഇനിയും ബാക്കിയുണ്ട്. തുടരട്ടേ?
മുപ്പത് സെക്കൻഡിനുള്ളിൽ കമ്പ്യൂട്ടർ ഓഫാകും.
മുപ്പത് സെക്കൻഡിനുള്ളിൽ കമ്പ്യൂട്ടർ റീസ്റ്റാർട്ട് ആകും.
മുപ്പത് സെക്കൻഡിനുള്ളിൽ കമ്പ്യൂട്ടർ സ്ലീപ്പിലേക്ക് പോകും.
ഓർമ്മിപ്പിക്കുന്നു: {text}
ഇതിനിടയിൽ ഒരു റിമൈൻഡർ ഉണ്ടായിരുന്നു: {text}
സ്ക്രീനിൽ ഒരു കാര്യം നോക്കൂ. തുടരട്ടേ?
എന്തോ കുഴപ്പം സംഭവിച്ചു. വിവരങ്ങൾ സ്ക്രീനിലുണ്ട്.
""", "അതെ, ശരി, ഉവ്വ്, ചെയ്യൂ, ചെയ്തോളൂ, തീർച്ചയായും, ഓക്കേ, ഓകെ",
        "അല്ല, ഇല്ല, വേണ്ട, അരുത്, നിർത്തൂ, നിർത്ത്", "നിർത്തൂ, നിർത്ത്, നിർത്തുക, മതി, മിണ്ടാതിരിക്കൂ, റദ്ദാക്കൂ, വിട്ടേക്കൂ, സ്റ്റോപ്പ്", INDIA),
    "or": _tongue("Odia", "ଓଡ଼ିଆ", "ori", """
କ୍ଷମା କରନ୍ତୁ, ଠିକ୍ ଭାବେ ଶୁଣାଗଲା ନାହିଁ।
ଠିକ୍ ଭାବେ ଶୁଣାଗଲା ନାହିଁ, ତେଣୁ କମ୍ପ୍ୟୁଟର ଚାଲୁ ରହିବ।
କ୍ଷମା କରନ୍ତୁ, ହଁ ନା ନାହିଁ? ଆଉ ଥରେ କୁହନ୍ତୁ।
ଗୋଟିଏ ମିନିଟ୍।
ହୋଇଗଲା।
ଏଥିରେ {n}ଟି ପଦକ୍ଷେପ ହୋଇସାରିଛି ଏବଂ କାମ ଏବେ ବି ବାକି ଅଛି। ଆଗକୁ ବଢ଼ିବି?
ତିରିଶ ସେକେଣ୍ଡରେ କମ୍ପ୍ୟୁଟର ବନ୍ଦ ହେବ।
ତିରିଶ ସେକେଣ୍ଡରେ କମ୍ପ୍ୟୁଟର ରିଷ୍ଟାର୍ଟ ହେବ।
ତିରିଶ ସେକେଣ୍ଡରେ କମ୍ପ୍ୟୁଟର ସ୍ଲିପ୍‌କୁ ଯିବ।
ମନେ ପକାଇଦେଉଛି: {text}
ଏହା ମଧ୍ୟରେ ଗୋଟିଏ ରିମାଇଣ୍ଡର ଥିଲା: {text}
ସ୍କ୍ରିନ୍‌ରେ ଗୋଟିଏ ଜିନିଷ ଦେଖିନିଅନ୍ତୁ। ଆଗକୁ ବଢ଼ିବି?
କିଛି ଅସୁବିଧା ହୋଇଛି। ବିବରଣୀ ସ୍କ୍ରିନ୍‌ରେ ଅଛି।
""", "ହଁ, ହଁ ଆଜ୍ଞା, ଠିକ୍ ଅଛି, ଠିକ ଅଛି, କର, କରନ୍ତୁ, କରିଦିଅ, ନିଶ୍ଚୟ, ଓକେ",
        "ନା, ନାହିଁ, ନାହି, ନୁହେଁ, ରୁହ, ରୁହନ୍ତୁ, ଥାଉ", "ରୁହ, ରୁହନ୍ତୁ, ଅଟକ, ଅଟକନ୍ତୁ, ବାସ୍, ଚୁପ୍, ଚୁପ, ବନ୍ଦ କର, ବନ୍ଦ କରନ୍ତୁ, ଥାଉ, ଷ୍ଟପ୍", INDIA),
    "as": _tongue("Assamese", "অসমীয়া", "asm", """
ক্ষমা কৰিব, ভালকৈ শুনা নাপালোঁ।
ভালকৈ শুনা নাপালোঁ, সেয়েহে কম্পিউটাৰ চলি থাকিব।
ক্ষমা কৰিব, হয় নে নহয়? আকৌ এবাৰ কওক।
এক মিনিট।
হৈ গ'ল।
ইয়াত {n}টা পদক্ষেপ হৈ গৈছে আৰু কাম এতিয়াও বাকী আছে। আগবাঢ়িম নে?
ত্ৰিশ ছেকেণ্ডত কম্পিউটাৰ বন্ধ হ'ব।
ত্ৰিশ ছেকেণ্ডত কম্পিউটাৰ ৰিষ্টাৰ্ট হ'ব।
ত্ৰিশ ছেকেণ্ডত কম্পিউটাৰ শ্লীপলৈ যাব।
মনত পেলাই দিছোঁ: {text}
ইয়াৰ মাজতে এটা ৰিমাইণ্ডাৰ আছিল: {text}
স্ক্ৰীণত এটা বস্তু চাই লওক। আগবাঢ়িম নে?
কিবা অসুবিধা হৈছে। বিৱৰণ স্ক্ৰীণত আছে।
""", "হয়, অঁ, ঠিক আছে, কৰক, কৰা, নিশ্চয়, বাৰু",
        "নহয়, নাই, নালাগে, নকৰিব, ৰ'ব, থাকক", "ৰ'ব, ৰওক, ৰোৱা, বন্ধ কৰক, বন্ধ কৰা, মনে মনে থাকক, হ'ব দিয়ক, বাতিল কৰক, ষ্টপ", INDIA),
    "ur": _tongue("Urdu", "اردو", "urd", """
معاف کیجیے، ٹھیک سے سنائی نہیں دیا۔
ٹھیک سے سنائی نہیں دیا، اس لیے کمپیوٹر چالو رہے گا۔
معاف کیجیے، ہاں یا نہیں؟ ایک بار پھر بتائیے۔
ایک منٹ۔
ہو گیا۔
اس پر {n} قدم ہو چکے ہیں اور کام ابھی باقی ہے۔ آگے بڑھوں؟
تیس سیکنڈ میں کمپیوٹر بند ہو جائے گا۔
تیس سیکنڈ میں کمپیوٹر ری اسٹارٹ ہو جائے گا۔
تیس سیکنڈ میں کمپیوٹر سلیپ میں چلا جائے گا۔
یاد دلا دوں: {text}
اس دوران ایک یاد دہانی تھی: {text}
اسکرین پر ایک چیز دیکھ لیجیے۔ آگے بڑھوں؟
کچھ گڑبڑ ہو گئی ہے۔ تفصیل اسکرین پر ہے۔
""", "ہاں, جی ہاں, جی, ہاں جی, ٹھیک ہے, کرو, کر دو, کریں, کر دیں, بالکل, ضرور, اوکے",
        "نہیں, نہ, نا, مت, رکو, رکیں, رہنے", "رکو, رکیں, رک جاؤ, رک جائیں, بس, بس کرو, چپ, چپ رہو, بند کرو, بند کریں, رہنے دو, منسوخ کرو, اسٹاپ", INDIA),
    "ne": _tongue("Nepali", "नेपाली", "nep", """
माफ गर्नुहोस्, राम्रोसँग सुनिएन।
राम्रोसँग सुनिएन, त्यसैले कम्प्युटर खुलै रहनेछ।
माफ गर्नुहोस्, हो कि होइन? फेरि एकपटक भन्नुहोस्।
एक मिनेट।
भयो।
यसमा {n} चरण भइसके र काम अझै बाँकी छ। अगाडि बढूँ?
तीस सेकेन्डमा कम्प्युटर बन्द हुनेछ।
तीस सेकेन्डमा कम्प्युटर रिस्टार्ट हुनेछ।
तीस सेकेन्डमा कम्प्युटर स्लिपमा जानेछ।
सम्झाउँदै छु: {text}
यसबीच एउटा रिमाइन्डर थियो: {text}
स्क्रिनमा एउटा कुरा हेर्नुहोस्। अगाडि बढूँ?
केही गडबड भयो। विवरण स्क्रिनमा छ।
""", "हो, हजुर, हुन्छ, ठीक छ, गर्नुहोस्, गर, गरिदेऊ, अवश्य, ल",
        "होइन, हुँदैन, पर्दैन, नगर्नुहोस्, नगर, रोक्नुहोस्, रोक", "रोक, रोक्नुहोस्, पर्खनुहोस्, पुग्यो, चुप, चुप लाग, बन्द गर, बन्द गर्नुहोस्, रद्द गर्नुहोस्, भो, स्टप", INDIA),
    "sd": _tongue("Sindhi", "سنڌي", "snd", """
معاف ڪجو، صحيح نموني ٻڌڻ ۾ نه آيو.
صحيح نموني ٻڌڻ ۾ نه آيو، تنهنڪري ڪمپيوٽر هلندو رهندو.
معاف ڪجو، ها يا نه؟ هڪ ڀيرو ٻيهر ٻڌايو.
هڪ منٽ.
ٿي ويو.
هن ۾ {n} قدم ٿي چڪا آهن ۽ ڪم اڃا باقي آهي. اڳتي وڌان؟
ٽيهن سيڪنڊن ۾ ڪمپيوٽر بند ٿي ويندو.
ٽيهن سيڪنڊن ۾ ڪمپيوٽر ري اسٽارٽ ٿيندو.
ٽيهن سيڪنڊن ۾ ڪمپيوٽر سليپ ۾ هليو ويندو.
ياد ڏياريان ٿو: {text}
ان دوران هڪ ياددهاني هئي: {text}
اسڪرين تي هڪ شيءِ ڏسي وٺو. اڳتي وڌان؟
ڪجهه خرابي ٿي آهي. تفصيل اسڪرين تي آهي.
""", "ها, هائو, جي ها, ٺيڪ آهي, ڪر, ڪريو, ڪري ڇڏ, ضرور",
        "نه, ڪونه, نہ, مت, ترس, ترسو, بيهو", "ترس, ترسو, بيهو, بس, بس ڪر, چپ, چپ ڪر, بند ڪر, بند ڪريو, ڇڏ", INDIA),
    # No recogniser and no voice has these. They hear and say them as Hindi, and Claude writes them.
    "bgc": Tongue("Haryanvi", "हरियाणवी", "bgc", INDIA, base="hi"),
    "bho": Tongue("Bhojpuri", "भोजपुरी", "bho", INDIA, base="hi"),
    "raj": Tongue("Rajasthani", "राजस्थानी", "raj", INDIA, base="hi"),
    "mai": Tongue("Maithili", "मैथिली", "mai", INDIA, base="hi"),
    "hne": Tongue("Chhattisgarhi", "छत्तीसगढ़ी", "hne", INDIA, base="hi"),
    "gom": Tongue("Konkani", "कोंकणी", "gom", INDIA, base="mr"),
    "ko": _tongue("Korean", "한국어", "kor", """
죄송합니다, 잘 듣지 못했습니다.
잘 듣지 못해서 컴퓨터는 켜 두겠습니다.
죄송합니다, 네인가요, 아니요인가요? 다시 말씀해 주세요.
잠시만요.
다 됐습니다.
지금까지 {n}단계를 진행했지만 아직 끝나지 않았습니다. 계속할까요?
30초 후에 컴퓨터가 꺼집니다.
30초 후에 컴퓨터가 다시 시작됩니다.
30초 후에 컴퓨터가 절전 모드로 들어갑니다.
알려 드립니다: {text}
자리를 비우신 동안 알림이 있었습니다: {text}
화면에서 확인할 것이 있습니다. 계속할까요?
문제가 생겼습니다. 자세한 내용은 화면에 있습니다.
""", "네, 예, 응, 그래, 그래요, 좋아, 좋아요, 네 좋아요, 네 해 주세요, 해 줘, 해줘, 해 주세요, 해주세요, 물론, 물론이죠, 맞아요, 오케이",
        "아니, 싫어, 하지 마, 하지마, 안 돼, 안돼, 멈춰, 그만, 취소, 됐어", "멈춰, 멈춰 줘, 멈춰줘, 멈춰 주세요, 그만, 그만해, 그만하세요, 정지, 스톱, 조용히 해, 조용히, 취소, 취소해, 됐어"),
    "ja": _tongue("Japanese", "日本語", "jpn", """
すみません、うまく聞き取れませんでした。
聞き取れなかったので、パソコンはこのままにします。
すみません、「はい」ですか、「いいえ」ですか？もう一度お願いします。
少々お待ちください。
終わりました。
ここまで{n}ステップ進めましたが、まだ終わっていません。続けましょうか？
30秒後にパソコンの電源を切ります。
30秒後にパソコンを再起動します。
30秒後にパソコンをスリープにします。
お知らせです。{text}
お留守の間にリマインダーがありました。{text}
画面で確認していただきたいことがあります。続けましょうか？
問題が起きました。詳しくは画面をご覧ください。
""", "はい, はいはい, うん, ええ, はいお願いします, はい お願いします, お願いします, お願い, いいよ, いいですよ, どうぞ, やって, やってください, もちろん, オーケー, オッケー, 了解",
        "いいえ, いや, だめ, ダメ, 駄目, やめ, しないで, 止め, 止ま, ストップ, キャンセル, 中止, 結構です", "止めて, とめて, 止まって, 止まれ, やめて, やめろ, やめてください, 止めてください, ストップ, もういい, 静かに, 静かにして, 黙って, キャンセル, 中止"),
    "zh": _tongue("Chinese (Mandarin)", "中文", "zho", """
抱歉，我没听清楚。
我没听清楚，所以电脑会保持开机。
抱歉，是“是”还是“不是”？请再说一遍。
请稍等。
完成了。
已经进行了{n}步，但还没有完成。要继续吗？
电脑将在三十秒后关机。
电脑将在三十秒后重新启动。
电脑将在三十秒后进入睡眠。
提醒您：{text}
您不在的时候有一条提醒：{text}
屏幕上有内容需要您先看一下。要继续吗？
出了点问题，详细信息在屏幕上。
""", "是, 是的, 好, 好的, 好啊, 对, 对的, 可以, 行, 没问题, 当然, 嗯, 做吧, 继续, 是啊, 好吧, 確定, 确定, 當然, 沒問題",
        "不, 别, 別, 没有, 沒有, 停, 取消, 算了", "停, 停下, 停止, 停下来, 停一下, 别说了, 別說了, 安静, 安靜, 闭嘴, 够了, 取消, 算了"),
    "de": _tongue("German", "Deutsch", "deu", """
Entschuldigung, das habe ich nicht verstanden.
Das habe ich nicht verstanden, deshalb bleibt der PC an.
Entschuldigung, war das ein Ja oder ein Nein?
Einen Moment.
Erledigt.
Ich habe dafür schon {n} Schritte gemacht, und es ist noch nicht fertig. Soll ich weitermachen?
Der PC wird in dreißig Sekunden heruntergefahren.
Der PC wird in dreißig Sekunden neu gestartet.
Der PC geht in dreißig Sekunden in den Energiesparmodus.
Eine Erinnerung: {text}
Während Sie weg waren, gab es eine Erinnerung: {text}
Auf dem Bildschirm ist etwas, das Sie erst ansehen sollten. Soll ich weitermachen?
Etwas ist schiefgegangen. Näheres steht auf dem Bildschirm.
""", "ja, jawohl, ja bitte, ja gerne, gerne, klar, na klar, sicher, natürlich, in ordnung, mach das, mach es, mach, einverstanden",
        "nein, nee, nö, nicht, stopp, halt, warte, abbrechen, lass", "stopp, halt, hör auf, aufhören, sei still, ruhe, schluss, genug, abbrechen, lass es, lass das, vergiss es"),
    "fr": _tongue("French", "Français", "fra", """
Désolé, je n'ai pas bien entendu.
Je n'ai pas bien entendu, donc l'ordinateur reste allumé.
Désolé, c'était un oui ou un non ?
Un instant.
C'est fait.
J'ai déjà fait {n} étapes et ce n'est pas terminé. Dois-je continuer ?
L'ordinateur va s'éteindre dans trente secondes.
L'ordinateur va redémarrer dans trente secondes.
L'ordinateur va se mettre en veille dans trente secondes.
Un rappel : {text}
Pendant votre absence, il y a eu un rappel : {text}
Il y a quelque chose à vérifier à l'écran. Dois-je continuer ?
Un problème est survenu. Les détails sont à l'écran.
""", "oui, ouais, oui s'il te plaît, oui s'il vous plaît, d'accord, bien sûr, vas-y, allez-y, fais-le, faites-le, c'est bon, certainement",
        "non, pas, jamais, arrête, arrêtez, annule, annulez, attends, attendez, stop", "arrête, arrêtez, arrête-toi, arrêtez-vous, stop, tais-toi, taisez-vous, silence, ça suffit, assez, annule, annulez, laisse tomber, laissez tomber"),
    "es": _tongue("Spanish", "Español", "spa", """
Perdón, no le he entendido bien.
No le he entendido bien, así que el ordenador seguirá encendido.
Perdón, ¿ha sido un sí o un no?
Un momento.
Listo.
Ya he dado {n} pasos y todavía no está terminado. ¿Quiere que continúe?
El ordenador se apagará en treinta segundos.
El ordenador se reiniciará en treinta segundos.
El ordenador se suspenderá en treinta segundos.
Un recordatorio: {text}
Mientras no estaba, hubo un recordatorio: {text}
Hay algo en la pantalla que conviene revisar. ¿Quiere que continúe?
Algo ha salido mal. Los detalles están en la pantalla.
""", "sí, si, sí por favor, si por favor, claro, claro que sí, por supuesto, vale, de acuerdo, adelante, hazlo, hágalo, está bien, dale",
        "no, nunca, para, pare, espera, espere, cancela, cancelar, detente", "para, pare, detente, deténgase, alto, basta, ya basta, cállate, cállese, silencio, cancela, cancelar, olvídalo, déjalo"),
    "pt": _tongue("Portuguese", "Português", "por", """
Desculpe, não entendi bem.
Não entendi bem, por isso o computador fica ligado.
Desculpe, foi um sim ou um não?
Um momento.
Pronto.
Já fiz {n} passos e ainda não terminou. Devo continuar?
O computador vai desligar em trinta segundos.
O computador vai reiniciar em trinta segundos.
O computador vai entrar em suspensão em trinta segundos.
Um lembrete: {text}
Enquanto esteve fora, houve um lembrete: {text}
Há algo na tela para verificar primeiro. Devo continuar?
Algo deu errado. Os detalhes estão na tela.
""", "sim, sim por favor, claro, claro que sim, com certeza, pode, pode fazer, faça, faz, tá bom, está bem, de acordo, vá em frente",
        "não, nao, nunca, pare, para, espera, espere, cancela, cancelar", "pare, para, parar, chega, basta, cala a boca, silêncio, quieto, cancela, cancelar, esquece, deixa pra lá"),
    "it": _tongue("Italian", "Italiano", "ita", """
Mi scusi, non ho capito bene.
Non ho capito bene, quindi il computer resta acceso.
Mi scusi, era un sì o un no?
Un momento.
Fatto.
Ho già fatto {n} passaggi e non è ancora finito. Devo continuare?
Il computer si spegnerà tra trenta secondi.
Il computer si riavvierà tra trenta secondi.
Il computer andrà in sospensione tra trenta secondi.
Un promemoria: {text}
Mentre non c'era, è arrivato un promemoria: {text}
C'è qualcosa da controllare sullo schermo. Devo continuare?
Qualcosa è andato storto. I dettagli sono sullo schermo.
""", "sì, si, sì grazie, sì per favore, certo, certamente, va bene, d'accordo, fallo, lo faccia, vai, procedi, proceda",
        "no, non, mai, ferma, fermati, aspetta, annulla", "ferma, fermati, si fermi, fermo, basta, zitto, stai zitto, silenzio, annulla, lascia stare, lascia perdere"),
    "ru": _tongue("Russian", "Русский", "rus", """
Извините, я не расслышал.
Я не расслышал, поэтому компьютер останется включённым.
Извините, это было «да» или «нет»?
Одну минуту.
Готово.
Сделано шагов: {n}, но работа ещё не закончена. Мне продолжить?
Компьютер выключится через тридцать секунд.
Компьютер перезагрузится через тридцать секунд.
Компьютер перейдёт в спящий режим через тридцать секунд.
Напоминание: {text}
Пока вас не было, пришло напоминание: {text}
На экране есть кое-что для проверки. Мне продолжить?
Что-то пошло не так. Подробности на экране.
""", "да, ага, да пожалуйста, да конечно, конечно, хорошо, ладно, давай, давайте, сделай, сделайте, согласен, согласна, окей",
        "нет, не, нельзя, никогда, стоп, стой, подожди, подождите, отмена, отмени", "стоп, стой, стойте, остановись, остановитесь, хватит, замолчи, тихо, тишина, отмена, отмени, перестань, забудь"),
    "uk": _tongue("Ukrainian", "Українська", "ukr", """
Вибачте, я не розчув.
Я не розчув, тому комп'ютер залишиться увімкненим.
Вибачте, це було «так» чи «ні»?
Хвилинку.
Готово.
Зроблено кроків: {n}, але роботу ще не закінчено. Мені продовжити?
Комп'ютер вимкнеться через тридцять секунд.
Комп'ютер перезавантажиться через тридцять секунд.
Комп'ютер перейде в режим сну через тридцять секунд.
Нагадування: {text}
Поки вас не було, надійшло нагадування: {text}
На екрані є дещо для перевірки. Мені продовжити?
Щось пішло не так. Подробиці на екрані.
""", "так, ага, так будь ласка, звичайно, авжеж, добре, гаразд, давай, давайте, зроби, зробіть, згоден, згодна",
        "ні, не, ніколи, стоп, стій, зачекай, зачекайте, скасуй", "стоп, стій, стійте, зупинись, зупиніться, досить, годі, замовкни, тихо, скасуй, скасувати, забудь"),
    "ar": _tongue("Arabic", "العربية", "ara", """
عذرًا، لم أسمع جيدًا.
لم أسمع جيدًا، لذلك سيبقى الحاسوب يعمل.
عذرًا، هل كان ذلك نعم أم لا؟
لحظة واحدة.
تم.
أنجزت {n} خطوات ولم ينته العمل بعد. هل أتابع؟
سيتوقف الحاسوب عن العمل خلال ثلاثين ثانية.
سيُعاد تشغيل الحاسوب خلال ثلاثين ثانية.
سيدخل الحاسوب في وضع السكون خلال ثلاثين ثانية.
تذكير: {text}
أثناء غيابك كان هناك تذكير: {text}
هناك شيء على الشاشة يجب مراجعته أولًا. هل أتابع؟
حدث خطأ ما. التفاصيل على الشاشة.
""", "نعم, أجل, اجل, ايوه, أيوه, ايوا, أيوا, نعم من فضلك, حسنا, حسنًا, موافق, تمام, طبعا, طبعًا, بالتأكيد, تفضل, افعل ذلك",
        "لا, كلا, ليس, أبدا, توقف, انتظر, إلغاء, الغاء, ألغ", "توقف, قف, كفى, يكفي, اسكت, اصمت, هدوء, إلغاء, الغاء, انس الأمر, خلاص"),
    "tr": _tongue("Turkish", "Türkçe", "tur", """
Üzgünüm, tam duyamadım.
Tam duyamadım, bu yüzden bilgisayar açık kalacak.
Üzgünüm, evet mi hayır mı?
Bir dakika.
Tamamlandı.
Bunun için {n} adım attım ve henüz bitmedi. Devam edeyim mi?
Bilgisayar otuz saniye içinde kapanacak.
Bilgisayar otuz saniye içinde yeniden başlayacak.
Bilgisayar otuz saniye içinde uyku moduna geçecek.
Bir hatırlatma: {text}
Siz yokken bir hatırlatma vardı: {text}
Ekranda önce bakmanız gereken bir şey var. Devam edeyim mi?
Bir sorun oluştu. Ayrıntılar ekranda.
""", "evet, evet lütfen, tamam, olur, tabii, tabii ki, elbette, peki, yap, yapın, onaylıyorum",
        "hayır, yok, olmaz, yapma, yapmayın, istemiyorum, dur, durun, bekle, iptal", "dur, durun, durdur, yeter, sus, susun, sessiz ol, iptal, iptal et, boş ver, vazgeç"),
    "fa": _tongue("Persian", "فارسی", "fas", """
ببخشید، درست نشنیدم.
درست نشنیدم، برای همین کامپیوتر روشن می‌ماند.
ببخشید، بله بود یا نه؟
یک لحظه.
انجام شد.
تا اینجا {n} مرحله انجام شده و کار هنوز تمام نشده است. ادامه بدهم؟
کامپیوتر تا سی ثانیهٔ دیگر خاموش می‌شود.
کامپیوتر تا سی ثانیهٔ دیگر دوباره راه‌اندازی می‌شود.
کامپیوتر تا سی ثانیهٔ دیگر به حالت خواب می‌رود.
یادآوری: {text}
وقتی نبودید یک یادآوری داشتید: {text}
چیزی روی صفحه هست که باید اول ببینید. ادامه بدهم؟
مشکلی پیش آمد. جزئیات روی صفحه است.
""", "بله, آره, اره, بله لطفا, باشه, حتما, البته, خوبه, انجام بده, موافقم",
        "نه, نخیر, خیر, نکن, نکنید, صبر, بایست, لغو", "بایست, وایسا, ایست, بس کن, بسه, کافیه, ساکت, ساکت شو, لغو, لغو کن, ولش کن, متوقف شو"),
    "nl": _tongue("Dutch", "Nederlands", "nld", """
Sorry, dat heb ik niet goed verstaan.
Dat heb ik niet goed verstaan, dus de pc blijft aan.
Sorry, was dat een ja of een nee?
Een moment.
Klaar.
Ik heb hier al {n} stappen voor gedaan en het is nog niet af. Zal ik doorgaan?
De pc wordt over dertig seconden afgesloten.
De pc start over dertig seconden opnieuw op.
De pc gaat over dertig seconden in de slaapstand.
Een herinnering: {text}
Terwijl u weg was, was er een herinnering: {text}
Er staat iets op het scherm om eerst te bekijken. Zal ik doorgaan?
Er is iets misgegaan. De details staan op het scherm.
""", "ja, jazeker, ja graag, ja hoor, graag, zeker, natuurlijk, prima, is goed, goed, doe maar, doe het, akkoord",
        "nee, neen, niet, nooit, wacht, stop, annuleer, laat", "stop, hou op, houd op, stil, wees stil, genoeg, annuleer, annuleren, laat maar, vergeet het"),
    "pl": _tongue("Polish", "Polski", "pol", """
Przepraszam, nie dosłyszałem.
Nie dosłyszałem, więc komputer pozostanie włączony.
Przepraszam, to było tak czy nie?
Chwileczkę.
Gotowe.
Liczba wykonanych kroków: {n}, a praca nie jest jeszcze skończona. Czy mam kontynuować?
Komputer wyłączy się za trzydzieści sekund.
Komputer uruchomi się ponownie za trzydzieści sekund.
Komputer przejdzie w stan uśpienia za trzydzieści sekund.
Przypomnienie: {text}
Podczas nieobecności było przypomnienie: {text}
Na ekranie jest coś do sprawdzenia. Czy mam kontynuować?
Coś poszło nie tak. Szczegóły są na ekranie.
""", "tak, tak proszę, tak jest, jasne, oczywiście, dobrze, dobra, pewnie, zrób to, zgoda, zgadzam się",
        "nie, nigdy, stój, stop, czekaj, zaczekaj, anuluj, zostaw", "stop, stój, przestań, dość, wystarczy, cicho, cisza, zamilcz, anuluj, zostaw to, nieważne"),
    "sv": _tongue("Swedish", "Svenska", "swe", """
Förlåt, jag hörde inte riktigt.
Jag hörde inte riktigt, så datorn förblir på.
Förlåt, var det ett ja eller ett nej?
Ett ögonblick.
Klart.
Jag har tagit {n} steg och det är inte färdigt än. Ska jag fortsätta?
Datorn stängs av om trettio sekunder.
Datorn startar om om trettio sekunder.
Datorn går i viloläge om trettio sekunder.
En påminnelse: {text}
Medan du var borta kom en påminnelse: {text}
Det finns något på skärmen att titta på först. Ska jag fortsätta?
Något gick fel. Detaljerna finns på skärmen.
""", "ja, japp, ja tack, ja gärna, visst, självklart, absolut, okej, gör det, det går bra",
        "nej, inte, aldrig, stopp, stanna, vänta, avbryt", "stopp, stanna, sluta, tyst, var tyst, räcker, det räcker, avbryt, glöm det, strunta i det"),
    "da": _tongue("Danish", "Dansk", "dan", """
Undskyld, det hørte jeg ikke helt.
Det hørte jeg ikke helt, så computeren forbliver tændt.
Undskyld, var det et ja eller et nej?
Et øjeblik.
Færdig.
Jeg har taget {n} trin, og det er ikke færdigt endnu. Skal jeg fortsætte?
Computeren lukker ned om tredive sekunder.
Computeren genstarter om tredive sekunder.
Computeren går i dvale om tredive sekunder.
En påmindelse: {text}
Mens du var væk, kom der en påmindelse: {text}
Der er noget på skærmen, du skal se på først. Skal jeg fortsætte?
Noget gik galt. Detaljerne er på skærmen.
""", "ja, ja tak, jo, selvfølgelig, naturligvis, helt sikkert, okay, gør det, det er fint",
        "nej, ikke, aldrig, stop, vent, annuller", "stop, hold op, stille, vær stille, ti stille, nok, det er nok, annuller, glem det"),
    "no": _tongue("Norwegian", "Norsk", "nor", """
Beklager, det hørte jeg ikke helt.
Det hørte jeg ikke helt, så PC-en forblir på.
Beklager, var det et ja eller et nei?
Et øyeblikk.
Ferdig.
Jeg har tatt {n} steg, og det er ikke ferdig ennå. Skal jeg fortsette?
PC-en slås av om tretti sekunder.
PC-en starter på nytt om tretti sekunder.
PC-en går i dvale om tretti sekunder.
En påminnelse: {text}
Mens du var borte, kom det en påminnelse: {text}
Det er noe på skjermen du bør se på først. Skal jeg fortsette?
Noe gikk galt. Detaljene er på skjermen.
""", "ja, ja takk, jo, selvfølgelig, klart, sikkert, greit, ok, gjør det, det er greit",
        "nei, ikke, aldri, stopp, vent, avbryt", "stopp, slutt, stille, vær stille, nok, det er nok, avbryt, glem det"),
    "fi": _tongue("Finnish", "Suomi", "fin", """
Anteeksi, en kuullut kunnolla.
En kuullut kunnolla, joten tietokone pysyy päällä.
Anteeksi, oliko se kyllä vai ei?
Hetkinen.
Valmista.
Olen tehnyt jo {n} vaihetta, eikä tämä ole vielä valmis. Jatkanko?
Tietokone sammuu kolmenkymmenen sekunnin kuluttua.
Tietokone käynnistyy uudelleen kolmenkymmenen sekunnin kuluttua.
Tietokone siirtyy lepotilaan kolmenkymmenen sekunnin kuluttua.
Muistutus: {text}
Poissa ollessasi tuli muistutus: {text}
Näytöllä on jotain tarkistettavaa. Jatkanko?
Jokin meni vikaan. Tiedot ovat näytöllä.
""", "kyllä, joo, juu, kyllä kiitos, toki, totta kai, selvä, hyvä on, tee se, sopii",
        "ei, en, älä, älkää, seis, lopeta, odota, peruuta", "seis, stop, lopeta, pysähdy, hiljaa, ole hiljaa, riittää, peruuta, peru, unohda se, anna olla"),
    "el": _tongue("Greek", "Ελληνικά", "ell", """
Συγγνώμη, δεν άκουσα καλά.
Δεν άκουσα καλά, οπότε ο υπολογιστής μένει ανοιχτός.
Συγγνώμη, ήταν ναι ή όχι;
Μια στιγμή.
Έγινε.
Έχω κάνει {n} βήματα και δεν έχει τελειώσει ακόμα. Να συνεχίσω;
Ο υπολογιστής θα κλείσει σε τριάντα δευτερόλεπτα.
Ο υπολογιστής θα επανεκκινηθεί σε τριάντα δευτερόλεπτα.
Ο υπολογιστής θα μπει σε αναστολή σε τριάντα δευτερόλεπτα.
Μια υπενθύμιση: {text}
Όσο λείπατε, υπήρχε μια υπενθύμιση: {text}
Υπάρχει κάτι στην οθόνη που πρέπει να δείτε πρώτα. Να συνεχίσω;
Κάτι πήγε στραβά. Οι λεπτομέρειες είναι στην οθόνη.
""", "ναι, ναι παρακαλώ, μάλιστα, βέβαια, βεβαίως, φυσικά, εντάξει, κάν' το, κάντο, σύμφωνοι, οκέι",
        "όχι, οχι, μη, μην, δεν, ποτέ, στοπ, σταμάτα, περίμενε, ακύρωση", "στοπ, σταμάτα, σταμάτησε, αρκετά, φτάνει, σιωπή, σώπα, ησυχία, ακύρωση, άκυρο, άσ' το, ξέχασέ το"),
    "cs": _tongue("Czech", "Čeština", "ces", """
Promiňte, dobře jsem nerozuměl.
Dobře jsem nerozuměl, takže počítač zůstane zapnutý.
Promiňte, bylo to ano, nebo ne?
Okamžik.
Hotovo.
Počet provedených kroků: {n}, a ještě to není hotové. Mám pokračovat?
Počítač se vypne za třicet sekund.
Počítač se restartuje za třicet sekund.
Počítač přejde do režimu spánku za třicet sekund.
Připomínka: {text}
Zatímco jste byli pryč, přišla připomínka: {text}
Na obrazovce je něco ke kontrole. Mám pokračovat?
Něco se nepovedlo. Podrobnosti jsou na obrazovce.
""", "ano, jo, jasně, ano prosím, samozřejmě, určitě, dobře, udělej to, udělejte to, souhlasím",
        "ne, nikdy, nechci, stop, stůj, počkej, počkejte, zruš, zrušit", "stop, stůj, zastav, přestaň, dost, stačí, ticho, buď zticha, zruš, zrušit, nech to, zapomeň na to"),
    "ro": _tongue("Romanian", "Română", "ron", """
Îmi pare rău, nu am auzit bine.
Nu am auzit bine, așa că PC-ul rămâne pornit.
Îmi pare rău, a fost un da sau un nu?
Un moment.
Gata.
Am făcut {n} pași și încă nu s-a terminat. Să continui?
PC-ul se va închide în treizeci de secunde.
PC-ul va reporni în treizeci de secunde.
PC-ul va intra în repaus în treizeci de secunde.
Un memento: {text}
Cât ați lipsit, a fost un memento: {text}
Este ceva pe ecran de verificat mai întâi. Să continui?
Ceva nu a mers bine. Detaliile sunt pe ecran.
""", "da, da te rog, da vă rog, sigur, desigur, bineînțeles, bine, în regulă, fă-o, faceți-o, de acord",
        "nu, niciodată, stop, stai, oprește, așteaptă, anulează", "stop, stai, oprește, oprește-te, opriți, destul, ajunge, taci, liniște, anulează, las-o, renunță"),
    "hu": _tongue("Hungarian", "Magyar", "hun", """
Elnézést, nem értettem jól.
Nem értettem jól, ezért a számítógép bekapcsolva marad.
Elnézést, ez igen volt vagy nem?
Egy pillanat.
Kész.
Már {n} lépést tettem, és még nincs kész. Folytassam?
A számítógép harminc másodperc múlva kikapcsol.
A számítógép harminc másodperc múlva újraindul.
A számítógép harminc másodperc múlva alvó módba lép.
Emlékeztető: {text}
Amíg távol volt, érkezett egy emlékeztető: {text}
Van valami a képernyőn, amit előbb meg kell nézni. Folytassam?
Valami nem sikerült. A részletek a képernyőn vannak.
""", "igen, igen kérem, persze, rendben, jó, hogyne, természetesen, csináld, tedd meg, mehet, egyetértek",
        "nem, ne, soha, állj, várj, mégse, mégsem", "állj, elég, hagyd abba, csend, csendet, hallgass, mégse, mégsem, felejtsd el, stop"),
    "he": _tongue("Hebrew", "עברית", "heb", """
סליחה, לא שמעתי טוב.
לא שמעתי טוב, ולכן המחשב יישאר דלוק.
סליחה, זה היה כן או לא?
רגע אחד.
בוצע.
ביצעתי כבר {n} שלבים וזה עוד לא הסתיים. להמשיך?
המחשב ייכבה בעוד שלושים שניות.
המחשב יופעל מחדש בעוד שלושים שניות.
המחשב יעבור למצב שינה בעוד שלושים שניות.
תזכורת: {text}
בזמן שלא היית הייתה תזכורת: {text}
יש משהו על המסך שצריך לבדוק קודם. להמשיך?
משהו השתבש. הפרטים על המסך.
""", "כן, כן בבקשה, בטח, ברור, בסדר, כמובן, תעשה את זה, מאשר, אוקיי, אוקי",
        "לא, אל, אף פעם, עצור, תעצור, חכה, בטל", "עצור, תעצור, תפסיק, די, מספיק, שקט, תשתוק, בטל, תבטל, עזוב, סטופ"),
    "id": _tongue("Indonesian", "Bahasa Indonesia", "ind", """
Maaf, saya kurang mendengar.
Saya kurang mendengar, jadi komputer tetap menyala.
Maaf, itu ya atau tidak?
Sebentar.
Selesai.
Saya sudah melakukan {n} langkah dan ini belum selesai. Apakah saya lanjutkan?
Komputer akan mati dalam tiga puluh detik.
Komputer akan dimulai ulang dalam tiga puluh detik.
Komputer akan masuk mode tidur dalam tiga puluh detik.
Pengingat: {text}
Selama Anda pergi, ada pengingat: {text}
Ada sesuatu di layar yang perlu dilihat dulu. Apakah saya lanjutkan?
Ada yang salah. Rinciannya ada di layar.
""", "ya, iya, ya tolong, tentu, tentu saja, baik, baiklah, boleh, silakan, lakukan, lakukan saja, setuju, oke",
        "tidak, tak, nggak, enggak, gak, jangan, bukan, berhenti, tunggu, batal, batalkan", "berhenti, stop, hentikan, cukup, sudah cukup, diam, batal, batalkan, lupakan, lupakan saja"),
    "ms": _tongue("Malay", "Bahasa Melayu", "msa", """
Maaf, saya tidak dengar dengan jelas.
Saya tidak dengar dengan jelas, jadi komputer kekal hidup.
Maaf, itu ya atau tidak?
Sekejap.
Siap.
Saya sudah buat {n} langkah dan ini belum siap. Patutkah saya teruskan?
Komputer akan dimatikan dalam tiga puluh saat.
Komputer akan dimulakan semula dalam tiga puluh saat.
Komputer akan masuk mod tidur dalam tiga puluh saat.
Peringatan: {text}
Semasa anda tiada, ada peringatan: {text}
Ada sesuatu di skrin untuk dilihat dahulu. Patutkah saya teruskan?
Ada masalah. Butirannya ada di skrin.
""", "ya, ya tolong, tentu, sudah tentu, baik, baiklah, boleh, sila, buat, buatlah, setuju, okey",
        "tidak, tak, jangan, bukan, tak nak, berhenti, tunggu, batal, batalkan", "berhenti, stop, hentikan, cukup, diam, senyap, batal, batalkan, lupakan"),
    "fil": _tongue("Filipino", "Filipino", "fil", """
Paumanhin, hindi ko narinig nang malinaw.
Hindi ko narinig nang malinaw, kaya mananatiling bukas ang computer.
Paumanhin, oo ba iyon o hindi?
Sandali lang.
Tapos na.
Nakagawa na ako ng {n} hakbang at hindi pa ito tapos. Itutuloy ko ba?
Magsa-shut down ang computer sa loob ng tatlumpung segundo.
Magre-restart ang computer sa loob ng tatlumpung segundo.
Magsi-sleep ang computer sa loob ng tatlumpung segundo.
Isang paalala: {text}
Habang wala ka, may paalala: {text}
May kailangang tingnan muna sa screen. Itutuloy ko ba?
May nangyaring mali. Nasa screen ang mga detalye.
""", "oo, opo, oo naman, sige, sige po, sige na, tama, gawin mo, gawin mo na, siyempre, payag ako",
        "hindi, huwag, wag, ayaw, ayoko, tigil, hinto, teka, kanselahin", "tigil, tumigil ka, itigil mo, hinto, huminto ka, tama na, tahimik, tumahimik ka, kanselahin, kalimutan mo na"),
    "vi": _tongue("Vietnamese", "Tiếng Việt", "vie", """
Xin lỗi, tôi nghe chưa rõ.
Tôi nghe chưa rõ, nên máy tính vẫn bật.
Xin lỗi, đó là có hay không?
Chờ một chút.
Xong rồi.
Tôi đã làm {n} bước mà vẫn chưa xong. Tôi tiếp tục nhé?
Máy tính sẽ tắt sau ba mươi giây.
Máy tính sẽ khởi động lại sau ba mươi giây.
Máy tính sẽ chuyển sang chế độ ngủ sau ba mươi giây.
Nhắc bạn: {text}
Khi bạn vắng mặt có một lời nhắc: {text}
Có một việc trên màn hình cần xem trước. Tôi tiếp tục nhé?
Đã có lỗi xảy ra. Chi tiết ở trên màn hình.
""", "có, vâng, dạ, ừ, đúng, đúng rồi, được, được rồi, đồng ý, làm đi, tất nhiên, chắc chắn",
        "không, đừng, chưa, thôi, dừng, dừng lại, khoan, hủy, huỷ", "dừng, dừng lại, ngừng, ngừng lại, thôi, đủ rồi, im đi, im lặng, hủy, huỷ, hủy bỏ, bỏ qua"),
    "th": _tongue("Thai", "ไทย", "tha", """
ขอโทษครับ ได้ยินไม่ชัด
ได้ยินไม่ชัด คอมพิวเตอร์จึงจะเปิดอยู่ต่อไปครับ
ขอโทษครับ ใช่หรือไม่ใช่ พูดอีกครั้งนะครับ
สักครู่ครับ
เสร็จแล้วครับ
ทำไปแล้ว {n} ขั้นตอนแต่ยังไม่เสร็จ จะให้ทำต่อไหมครับ
คอมพิวเตอร์จะปิดในอีกสามสิบวินาที
คอมพิวเตอร์จะเริ่มใหม่ในอีกสามสิบวินาที
คอมพิวเตอร์จะเข้าสู่โหมดสลีปในอีกสามสิบวินาที
เตือนความจำ: {text}
ระหว่างที่คุณไม่อยู่ มีการเตือนความจำ: {text}
มีบางอย่างบนหน้าจอที่ควรดูก่อน จะให้ทำต่อไหมครับ
มีบางอย่างผิดพลาด รายละเอียดอยู่บนหน้าจอครับ
""", "ใช่, ใช่ครับ, ใช่ค่ะ, ครับ, ค่ะ, ได้, ได้ครับ, ได้ค่ะ, ได้เลย, โอเค, ตกลง, เอาเลย, ทำเลย, แน่นอน",
        "ไม่, อย่า, หยุด, ยกเลิก, เดี๋ยว, พอ", "หยุด, หยุดเลย, หยุดก่อน, หยุดพูด, พอ, พอแล้ว, เงียบ, เงียบหน่อย, ยกเลิก, ช่างมัน"),
    "sw": _tongue("Swahili", "Kiswahili", "swa", """
Samahani, sikusikia vizuri.
Sikusikia vizuri, kwa hiyo kompyuta itabaki imewashwa.
Samahani, ilikuwa ndiyo au hapana?
Subiri kidogo.
Tayari.
Nimefanya hatua {n} na kazi bado haijaisha. Je, niendelee?
Kompyuta itazimwa baada ya sekunde thelathini.
Kompyuta itawashwa upya baada ya sekunde thelathini.
Kompyuta italala baada ya sekunde thelathini.
Kikumbusho: {text}
Ulipokuwa haupo kulikuwa na kikumbusho: {text}
Kuna kitu kwenye skrini cha kuangalia kwanza. Je, niendelee?
Kuna tatizo limetokea. Maelezo yako kwenye skrini.
""", "ndiyo, ndio, naam, sawa, sawa sawa, hakika, bila shaka, fanya, endelea, nakubali",
        "hapana, la, siyo, sio, usifanye, acha, simama, subiri, ghairi", "acha, simama, simamisha, inatosha, basi, nyamaza, kimya, ghairi, sahau"),
}

# The fast voice model speaks these. For all others there is a second one, which takes about half a second longer.
FAST_VOICE = frozenset(
    "en ja zh de hi fr ko pt it es id nl tr fil pl sv bg ro ar cs el fi hr ms sk da ta uk ru hu no vi".split()
)
ALL_VOICES_MODEL = "eleven_v3"

BY_ISO3 = {tongue.iso3: code for code, tongue in TONGUES.items()} | {"cmn": "zh"}


def code_of(language: str) -> str:
    """The code with two letters, whichever of them ElevenLabs has sent. One that isn't in the table stays as it is."""
    return BY_ISO3.get(language, language)
