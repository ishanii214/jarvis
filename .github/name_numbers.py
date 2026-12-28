"""How sure Whisper is of "Jarvis" as the first word, for calls and for words that sound like it, spoken by Piper's voices.

It cuts the sound as jarvis/voice/engine.py does: from 4 frames before somebody begins to speak, once after 8 frames and once after 15.
name_numbers.py <file for the numbers> <which part> <of how many>. Each part takes some of the voices. The Hindi voices come from the same place as Jarvis's own, and are only used here."""
from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

import numpy as np

HUD = Path(__file__).resolve().parent.parent / "design" / "hud"
sys.path.insert(0, str(HUD))

from jarvis.voice.models import _prepare_libraries, load_voice, load_whisper      # noqa: E402

_prepare_libraries()

from jarvis.voice.name import how_probable                                        # noqa: E402

MODELS = HUD / "models"
VOICES = "https://huggingface.co/rhasspy/piper-voices/resolve/main/hi/hi_IN/{0}/medium/hi_IN-{0}-medium.onnx"
FRAME, BEFORE, LOOKS = 1280, 4, (8, 15)
INDIAN = ("p248", "p251", "p376")
OTHERS = (23, 64, 10, 4, 57, 104, 81, 19)
SPEEDS = (0.85, 1.0, 1.15)
RIVALS = (" Java", " Javed", " Javid", " Jarvid", " Travis", " Service", " Charles", " Harvest", " Job", " Jar", " Jab", " Jared", " Jarv", " Jervis", " Javis", " Jarves")
ENGLISH = {
    True: ["Jarvis.", "Jarvis, what time is it?", "Jarvis, open YouTube.", "Jarvis play a song."],
    False: ["Javed.", "Javed, come here.", "Javed is not at home.", "Java.", "Java is hard to learn.", "Java update.", "Jarred, come here.", "Jar of honey, please.",
            "Travis, come here.", "Service is slow today.", "Charles is here.", "Harvest time is over.", "January was cold.", "Jaipur is far away.", "Jasmine, come here.",
            "Jaws is a good film.", "Nervous people talk a lot.", "Harvey, come here.", "Garbage is out.", "Job is done.", "Just this once.", "Yes, of course."],
}
HINDI = {
    True: ["जार्विस।", "जार्विस, समय क्या हुआ है?", "जार्विस, यूट्यूब खोलो।", "जारविस गाना चलाओ।", "जर्विस, लाइट बंद करो।"],
    False: ["जावेद।", "जावेद, इधर आओ।", "जावेद घर पर नहीं है।", "जावा सीखना मुश्किल है।", "जवाब दो।", "जल्दी करो।", "जारी रखो।", "ज़रा सुनो।", "जाओ यहाँ से।", "सर्विस अच्छी है।",
            "जब वह आया।", "जानवर बाहर है।", "जयपुर दूर है।", "चार बजे आना।", "जान बूझकर किया।", "हाँ, ठीक है।"],
}


def spoken(voice, text: str, speaker: int | None, speed: float, noise) -> np.ndarray:
    from piper_tts import SynthesisConfig
    from scipy.signal import resample_poly
    raw = b"".join(c.audio_int16_bytes for c in voice.synthesize(text, syn_config=SynthesisConfig(speaker_id=speaker, length_scale=speed)))
    sound = resample_poly(np.frombuffer(raw, np.int16).astype(np.float32), 320, 441)
    whole = np.concatenate([np.zeros(16000), sound / max(np.abs(sound).max(), 1) * 12000, np.zeros(24000)])
    return np.clip(whole + noise.normal(0, 25, len(whole)), -32768, 32767).astype(np.int16)


def looks_of(sound: np.ndarray, vad) -> list[np.ndarray]:
    vad.reset_states()
    frames = [sound[at:at + FRAME] for at in range(0, len(sound) - FRAME, FRAME)]
    first = next((n for n, frame in enumerate(frames) if vad.predict(frame, frame_size=512) >= 0.5), None)
    return [] if first is None else [np.concatenate(frames[max(first - BEFORE, 0):first + length]) for length in LOOKS]


def main() -> None:
    from openwakeword.vad import VAD
    vad, whisper, noise = VAD(str(MODELS / "wake" / "silero_vad.onnx")), load_whisper(MODELS / "whisper-base.en"), np.random.default_rng(7)
    file = MODELS / "piper" / "en_GB-vctk-medium.onnx"
    ids = json.loads(file.with_name(f"{file.name}.json").read_text(encoding="utf-8"))["speaker_id_map"]
    english = load_voice(file)
    who = [(f"indian-{name}", english, ids[name], ENGLISH) for name in INDIAN] + [(f"other-{n}", english, n, ENGLISH) for n in OTHERS]
    part, parts = int(sys.argv[2]), int(sys.argv[3])
    for name in ("pratham", "priyamvada", "rohan"):
        there = MODELS / "hindi" / f"{name}.onnx"
        there.parent.mkdir(parents=True, exist_ok=True)
        for end in ("", ".json"):
            urllib.request.urlretrieve(VOICES.format(name) + end, f"{there}{end}")
        who.append((f"hindi-{name}", load_voice(there), None, HINDI))
    rows = []
    for name, voice, speaker, texts in who[part::parts]:
        for is_call, said in texts.items():
            for text in said:
                for speed in SPEEDS:
                    looks = looks_of(spoken(voice, text, speaker, speed, noise), vad)
                    found = [how_probable(whisper, look, " Jarvis", *RIVALS) for look in looks]
                    rows.append({"who": name, "call": is_call, "text": text, "speed": speed, "p": [[[float(f"{p:.2g}") for p in word] for word in one] for one in found]})
        print(name, flush=True)
    Path(sys.argv[1]).write_text(json.dumps({"words": [" Jarvis", *RIVALS], "rows": rows}, ensure_ascii=False), encoding="utf-8")


main()
