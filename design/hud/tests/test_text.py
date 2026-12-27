"""What Jarvis says aloud and what the owner's words mean: sections 7.5 and 7.6, check E14, and the text side of E15."""
from __future__ import annotations

import pytest

from fake_claude import MARKDOWN, NOTE
from jarvis.voice.text import SpeechFeed, after_name, is_spoken_stop, is_stop, speakable, split_sentences, strip_wake_words, yes_or_no

# ---------------------------------------------------------------------------------------------------------------------
# 7.6: words that mean something
# ---------------------------------------------------------------------------------------------------------------------

STOP = ["stop", "stop it", "stop that", "stop talking", "stop now", "please stop", "cancel", "cancel that", "cancel it", "never mind", "nevermind",
        "forget it", "quiet", "be quiet", "shut up", "enough", "that's enough"]
YES = ["yes", "yeah", "yep", "yup", "sure", "ok", "okay", "go ahead", "yes go ahead", "do it", "yes do it", "go on", "please do", "yes please do",
       "approved"]
NO = ["no", "nope", "nah", "not", "don't", "dont", "stop", "cancel", "never", "wait", "leave"]
NOT_BEFORE_A_STOP = ["not", "don't", "don\u2019t", "dont", "never", "mat", "nahi", "nahin", "मत", "नहीं", "नही"]


@pytest.mark.parametrize("phrase", STOP)
def test_e14_every_stop_phrase(phrase: str) -> None:
    for heard in (phrase, phrase.capitalize() + ".", phrase.upper() + "!", f"Hey Jarvis, {phrase} please", f"{phrase}, Jarvis", f"{phrase}, thank you.",
                  f"  {phrase}  ", phrase.replace("'", "\u2019"), f"Jarvis {phrase} boss, thanks"):
        assert is_stop(heard), heard
    for heard in (f"{phrase} the music", f"I said {phrase} yesterday", ""):
        assert not is_stop(heard), heard


@pytest.mark.parametrize("form", ["canceled", "cancelled", "canceling", "cancelling"])
def test_e14_other_forms_of_cancel(form: str) -> None:
    """Whisper writes "canceled that" now and then."""
    for heard in (form, f"{form.capitalize()} that.", f"Hey Jarvis, {form} it, please"):
        assert is_stop(heard), heard
    assert is_spoken_stop(f"HRS {form} that") and not is_spoken_stop(f"don't {form} that")
    assert not is_stop(f"{form} my four o'clock reminder") and yes_or_no(f"yes, {form}") == yes_or_no(f"I {form} it") == "no"


@pytest.mark.parametrize("phrase", YES)
def test_e14_every_yes(phrase: str) -> None:
    for heard in (phrase, phrase.capitalize() + ".", phrase.upper(), f"{phrase}, please.", f"{phrase}, boss", f"Jarvis, {phrase}", f"{phrase} thank you"):
        assert yes_or_no(heard) == "yes", heard
    for heard in (f"{phrase} and also open Chrome", f"he said {phrase}", f"{phrase} man"):
        assert yes_or_no(heard) == "unclear", heard
    assert not is_stop(phrase)


@pytest.mark.parametrize("word", NO)
def test_e14_every_no_wherever_it_stands(word: str) -> None:
    for heard in (word, word.capitalize() + "!", f"yes, {word}", f"{word} yes", f"I would {word} do that", f"Okay {word}, boss",
                  word.replace("'", "\u2019") + " do it"):
        assert yes_or_no(heard) == "no", heard


@pytest.mark.parametrize("heard, meaning", [
    ("Stop.", "stop"), ("Hey Jarvis, stop please", "stop"), ("Never mind.", "stop"),
    ("Stop the music", "no"), ("Cancel my four o'clock reminder", "no"),
    ("Yes.", "yes"), ("Yes, yes, go ahead please.", "yes"), ("Okay, boss", "yes"),
    ("Yeah, no.", "no"), ("Yes, but wait", "no"), ("Don't do it.", "no"),
    ("Yesterday", "unclear"), ("Yes and also open Chrome", "unclear"), ("I suppose so", "unclear"),
    # words that only contain a yes or a no
    ("I know", "unclear"), ("Nothing", "unclear"), ("Another one", "unclear"), ("Notice", "unclear"), ("The waiter is here", "unclear"),
    ("Eyes", "unclear"), ("Surely", "unclear"), ("Booking", "unclear"), ("unapproved", "unclear"), ("November", "unclear"),
    ("", "unclear"), ("...", "unclear"), ("Hey Jarvis", "unclear"), ("please", "unclear"), ("thank you", "unclear"),
    # someone else's yes, which must never agree to a card
    ("The answer is yes", "unclear"), ("Say yes", "unclear"), ("Yes minister", "unclear"), ("approved by the bank", "unclear"),
    ("I'm going to go ahead and do this.", "unclear"),
])
def test_e14_the_table(heard: str, meaning: str) -> None:
    assert is_stop(heard) is (meaning == "stop")
    if meaning != "stop":
        assert yes_or_no(heard) == meaning


@pytest.mark.parametrize("heard, left", [
    ("Hey Jarvis, what time is it?", "what time is it?"), ("Hey, Jarvis. Open Spotify.", "Open Spotify."), ("Jarvis, stop", "stop"),
    ("hey travis what's up", "what's up"), ("Hi Jervis! Good morning.", "Good morning."), ("OK Javis open Word", "open Word"),
    ("Okay Jarvis - play jazz", "play jazz"), ("Hey Jarvis. Hey Jarvis. Open Word.", "Open Word."), ("Jarvis Jarvis Jarvis, hello", "hello"),
    ("Hey Jarvis", ""), ("Hey Jarvis!", ""), ("Hey Jarvis, Jarvis.", ""),
    ("What time is it?", "What time is it?"), ("Travis called me", "Travis called me"), ("Tell Jarvis hello", "Tell Jarvis hello"),
    ("Hey there", "Hey there"), ("Okay, open Word", "Okay, open Word"), ("Is this Hey Jarvis?", "Is this Hey Jarvis?"),
])
def test_e14_strip_wake_words(heard: str, left: str) -> None:
    assert strip_wake_words(heard) == left


@pytest.mark.parametrize("heard, left", [
    # what Whisper made of the name in the measurements of 7.6
    ("Jarvis, stop.", "stop."), ("He Jarvis, open Spotify.", "open Spotify."), ("Hay Jarvis open Spotify", "open Spotify"), ("Jardis, what time is it?", "what time is it?"),
    ("Joris stop", "stop"), ("Jotas, cancel that.", "cancel that."), ("JRS stop", "stop"), ("Jar, stop it!", "stop it!"), ("Hejavas. Stop.", "Stop."),
    ("Hey Jarvis, James is coming at five.", "James is coming at five."), ("Jarvis, James is coming at five", "James is coming at five"),
    ("Hey Jarvis. Hey Jarvis, stop.", "stop."), ("Hey, Jarvis!", ""), ("Jardis", ""), ("Hey Jarvis, weather in Paris.", "weather in Paris."),
    # it is looked for in the first five words
    ("I will tell him Jarvis stop", "stop"), ("I will tell him about Jarvis stop", "I will tell him about Jarvis stop"),
    # no name there: nothing goes
    ("Stop.", "Stop."), ("Just stop it.", "Just stop it."), ("What time is it in Leeds?", "What time is it in Leeds?"), ("Java update", "Java update"), ("", ""),
])
def test_e14_after_the_name(heard: str, left: str) -> None:
    assert after_name(heard) == left


@pytest.mark.parametrize("phrase", STOP)
def test_e14_every_spoken_stop(phrase: str) -> None:
    """With one or two words in front of it, which are mostly what Whisper made of the name."""
    for heard in (phrase, f"{phrase.capitalize()}.", f"HRS {phrase}", f"Service, {phrase}!", f"Just {phrase}.", f"oh my {phrase}", f"Hey you, {phrase} please"):
        assert is_spoken_stop(heard), heard
    for heard in (f"one two three {phrase}", f"{phrase} the music", "", *(f"{word} {phrase}" for word in NOT_BEFORE_A_STOP if word != phrase.split()[0]), f"Please don't {phrase}.", f"do not {phrase}",
                  f"don't you {phrase}"):
        assert not is_spoken_stop(heard), heard


@pytest.mark.parametrize("heard, stop", [("HRS stop", True), ("service cancel that", True), ("Just stop it", True), ("bus stop", True), ("Stop Spotify", False), ("Open Spotify.", False),
                                         ("Where is the next bus stop?", False), ("the stopwatch", False), ("Hey Jarvis", False)])
def test_e14_the_examples_of_a_spoken_stop(heard: str, stop: bool) -> None:
    assert is_spoken_stop(heard) is stop


# ---------------------------------------------------------------------------------------------------------------------
# 7.5: sentences
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, sentences", [
    ("Done, boss. It took 3.5 seconds.", ["Done, boss.", "It took 3.5 seconds."]),
    ("Dr. Patel rang at 5 p.m. today.", ["Dr. Patel rang at 5 p.m. today."]),
    ('"Ready?" That\'s what it said.', ['"Ready?"', "That's what it said."]),
    ("What? Really! Yes\u2026 Good.", ["What?", "Really!", "Yes\u2026", "Good."]),
    ("(It works.) Next one.", ["(It works.)", "Next one."]),
    ("\u201cReady?\u201d That\u2019s it.", ["\u201cReady?\u201d", "That\u2019s it."]),
    ("First line.\nSecond line.", ["First line.", "Second line."]),
    ("It is done", ["It is done"]),
    ("It is version 2. the rest follows. Good.", ["It is version 2. the rest follows.", "Good."]),
    ("Ask J. Smith. He knows.", ["Ask J. Smith.", "He knows."]),
    *[(f"I saw {short}. Smith there. Good.", [f"I saw {short}. Smith there.", "Good."])
      for short in ("Mr", "Mrs", "Ms", "Dr", "St", "Prof", "No", "vs", "etc", "approx", "e.g", "i.e")],
    ("", []), ("   ", []),
])
def test_e14_split_sentences(text: str, sentences: list[str]) -> None:
    found, rest = split_sentences(text, final=True)
    assert [s.strip() for s in found] == sentences
    assert rest.strip() == ""


@pytest.mark.parametrize("text, sentences, rest", [
    ("Done, boss.", [], "Done, boss."), ("Done, boss. ", [], "Done, boss."), ("Done, boss. I", ["Done, boss."], "I"),
    ("It took 3.", [], "It took 3."), ("It took 3.5 s", [], "It took 3.5 s"), ("At 5 p.m. t", [], "At 5 p.m. t"),
    ('"Ready?', [], '"Ready?'), ('"Ready?" ', [], '"Ready?"'), ('"Ready?" T', ['"Ready?"'], "T"), ("One. Two. Thr", ["One.", "Two."], "Thr"),
])
def test_e14_an_end_is_certain_only_when_more_has_come(text: str, sentences: list[str], rest: str) -> None:
    found, left = split_sentences(text, final=False)
    assert [s.strip() for s in found] == sentences
    assert left.strip() == rest


@pytest.mark.parametrize("sentence, spoken", [
    ("See [the page](https://example.com/x?y=z).", "See the page."),
    ("Go to https://www.example.com/a/b?c=d now.", "Go to www.example.com now."),
    ("It is **bold**, __strong__, ~~gone~~ and `code`.", "It is bold, strong, gone and code."),
    ("*This* and _that_.", "This and that."),
    ("It costs \u00a31,249.50 today.", "It costs 1249.50 pounds today."),
    ("It costs \u20ac20.", "It costs 20 euros."),
    ("It costs $5 or \u20b9500.", "It costs 5 dollars or 500 rupees."),
    ("Look in C:\\Users\\Ann\\my_file.", "Look in C: Users Ann my file."),
    ("It is 21\u00b0 (70%) & rising; \u201cnice\u201d \u2013 isn\u2019t it?", "It is 21\u00b0 (70%) & rising; \u201cnice\u201d \u2013 isn\u2019t it?"),
    ("R\u00e9sum\u00e9 \u65e5\u672c.", "R\u00e9sum\u00e9 \u65e5\u672c."),
    ("\U0001f600", ""), ("***", ""), ("```", ""), ("", ""),
])
def test_e14_speakable(sentence: str, spoken: str) -> None:
    assert " ".join(speakable(sentence).split()) == spoken


@pytest.mark.parametrize("sentence, spoken", [
    ("\u20b91,25,000 is \u20b91.25 lakh, and \u20b91 is \u20b91.", "125000 rupees is 1.25 lakh rupees, and 1 rupee is 1 rupee."),
    ("Between \u20b9500\u2013\u20b9700, not \u20b9800.", "Between 500 rupees to 700 rupees, not 800 rupees."),
    ("It's \u22125 \u00b0C, and \u20135 \u00b0C at night.", "It's minus 5 \u00b0C, and minus 5 \u00b0C at night."),
    ("12 \u00d7 4 = 48, and 10 \u00f7 4 = 2.5.", "12 times 4 equals 48, and 10 divided by 4 equals 2.5."),
    ("5 \u2212 8 = \u22123", "5 minus 8 equals minus 3"),
    ("1920\u00d71080, \u2248 5 km, 10\u201315 minutes", "1920 times 1080, about 5 km, 10 to 15 minutes"),
    ("12,50,000 people", "1250000 people"),
    ("1,249 people on 24-12, 5-10", "1,249 people on 24-12, 5-10"),
    ("US$5", "US$5"),
])
def test_e14_signs_and_rupees(sentence: str, spoken: str) -> None:
    """Without this the voice says "five degrees" when it's five below zero, and reads 12,50,000 as two numbers."""
    assert " ".join(speakable(sentence).split()) == spoken


def test_e14_nothing_unspeakable_is_left() -> None:
    said = speakable("a < b > c | d # e [f] {g} ^ h = i ~ j * k \U0001f44d l \x07 m")
    assert not set(said) & set("<>|#[]{}^=~*\U0001f44d\x07")
    assert [c for c in said if c.isalpha()] == list("abcdefghijklm")


# ---------------------------------------------------------------------------------------------------------------------
# 7.5: which part of a reply is spoken
# ---------------------------------------------------------------------------------------------------------------------

def spoken(text: str, piece: int = 8) -> list[str]:
    said: list[str] = []
    feed = SpeechFeed(said.append)
    feed.start_request()
    feed.begin()
    for i in range(0, len(text), piece):
        feed.add(text[i:i + piece])
    feed.end()
    return said


@pytest.mark.parametrize("piece", [1, 3, 8, 10_000])
@pytest.mark.parametrize("text, said", [
    ("This is the first, boss. It is spoken.\n\nThis isn't.", ["This is the first, boss.", "It is spoken."]),
    (MARKDOWN, ["Here is everything at once, boss.", "It has code and a link in it."]),
    ("One line.\nThe next line.\n\nNo more.", ["One line.", "The next line."]),
    ("One line.\n \t\nNo more.", ["One line."]),
    ("Here are three things:\n- one\n- two", ["Here are three things:"]),
    ("Here it is.\n* one", ["Here it is."]), ("Here it is.\n1. one", ["Here it is."]), ("Here it is.\n10) ten", ["Here it is."]),
    ("Here it is.\n# Heading", ["Here it is."]), ("Here it is.\n> A quote.", ["Here it is."]), ("Here it is.\n| a | b |", ["Here it is."]),
    ("Here it is.\n```python\nprint(1)\n```", ["Here it is."]),
    ("- one\n- two", []), ("# Heading\nText.", []), ("```\ncode\n```", []), ("| a |\n|---|", []), ("", []),
    ("No full stop", ["No full stop"]),
    ("\n\nAfter blank lines. Yes.", ["After blank lines.", "Yes."]),
])
def test_e15_only_the_first_paragraph_is_spoken(text: str, said: list[str], piece: int) -> None:
    assert spoken(text, piece) == said


def test_e15_at_most_6000_characters() -> None:
    sentences = [f"Sentence {n:02} " + "x" * 86 + "." for n in range(1, 65)]
    assert {len(s) for s in sentences} == {99}
    assert spoken(" ".join(sentences)) == sentences[:60]


class Said(list[tuple[str, str | None]]):
    """What a feed hands to the speaker: a sentence, and what the built-in voice says instead."""

    def __call__(self, text: str, english: str | None = None) -> None:
        self.append((text, english))

    @property
    def aloud(self) -> list[str]:
        return [text if english is None else english for text, english in self if english != ""]

    @property
    def left_out(self) -> list[str]:
        return [text for text, english in self if english == ""]


@pytest.mark.parametrize("piece", [1, 8, 10_000])
@pytest.mark.parametrize("text, aloud, left_out", [
    ("Ho gaya hai. File Documents mein hai. The rest is in English.", [], 3),
    ("Done. Ho gaya hai. All good here, boss.", ["Done."], 2),
    ("All good here. Everything is fine. Kuch aur chahiye?", ["All good here.", "Everything is fine."], 1),
    ("\u0906\u092a\u0915\u0940 \u092b\u093c\u093e\u0907\u0932 \u0924\u0948\u092f\u093e\u0930 \u0939\u0948. It is in Documents.", [], 2),
    ("It takes two minutes. Net slow h. Try again later.", ["It takes two minutes.", "Net slow h.", "Try again later."], 0),      # nobody can tell: English
])
def test_k09_from_the_first_hindi_sentence_on_all_is_silent(text: str, aloud: list[str], left_out: int, piece: int) -> None:
    """Piper turns Hindi into noise, and half an answer would be worse than none. The speaker gets to know what it leaves out."""
    said = Said()
    feed = SpeechFeed(said)
    feed.start_request()
    feed.begin()
    for i in range(0, len(text), piece):
        feed.add(text[i:i + piece])
    feed.end()
    assert said.aloud == aloud and len(said.left_out) == left_out
    assert all(english in (None, "") for _, english in said)


def test_k09_until_the_next_request() -> None:
    said = Said()
    feed = SpeechFeed(said)

    def stretch(text: str) -> None:
        feed.begin()
        feed.add(text)
        feed.end()

    feed.start_request()
    stretch("I'll check the battery.")
    feed.note("Pehle battery dekh raha hoon. Then the memory.")
    stretch("The battery is fine.")
    assert said.aloud == ["I'll check the battery."] and len(said.left_out) == 2
    feed.say("One moment.")                             # Jarvis's own lines are English, and a card's line has to be heard
    assert said.aloud[1:] == ["One moment."]
    feed.start_request()
    stretch("The memory is fine too.")
    assert said.aloud[2:] == ["The memory is fine too."] and len(said.left_out) == 2


def test_k09_a_hindi_word_in_an_english_sentence_keeps_nobody_silent() -> None:
    said = Said()
    feed = SpeechFeed(said)
    feed.start_request()
    feed.begin()
    feed.add("The word \u0928\u092e\u0938\u094d\u0924\u0947 means hello. It is Hindi.")
    feed.end()
    assert said.left_out == [] and len(said.aloud) == 2 and said.aloud[0].startswith("The word ") and said.aloud[1] == "It is Hindi."


def test_e15_sentences_are_said_as_soon_as_they_are_complete() -> None:
    said: list[str] = []
    feed = SpeechFeed(said.append)
    feed.start_request()
    feed.begin()
    feed.add("Checking the")
    feed.add(" forecast.")
    assert said == []
    feed.add(" It")
    assert said == ["Checking the forecast."]
    feed.add(" will rain.\n\n")
    assert said == ["Checking the forecast.", "It will rain."]
    feed.add("Details that nobody hears. ")
    feed.end()
    feed.begin()
    feed.add("A new stretch.")
    feed.end()
    assert said == ["Checking the forecast.", "It will rain.", "A new stretch."]


def test_e15_drop_forgets_what_was_not_said() -> None:
    said: list[str] = []
    feed = SpeechFeed(said.append)
    feed.start_request()
    feed.begin()
    feed.add("Here is how it begins. Then comes the secret")
    feed.drop()
    feed.add(" part. And more. ")
    feed.end()
    assert "secret" not in " ".join(said)
    assert said[:1] == ["Here is how it begins."]


def test_b08_what_counts_as_something_said() -> None:
    """It decides whether "One moment." is needed (3.4): everything counts as spoken, the line of a card too."""
    said: list[str] = []
    feed = SpeechFeed(said.append)
    ways = {"add": lambda: (feed.begin(), feed.add("Checking. "), feed.add("Now")), "say": lambda: feed.say("One moment."), "note": lambda: feed.note(NOTE)}
    for name, speak in ways.items():
        feed.start_request()
        assert feed.said_something is False, name
        speak()
        assert feed.said_something is True, name


def test_b08_text_that_is_not_spoken_does_not_count() -> None:
    feed = SpeechFeed(lambda text: None)
    feed.start_request()
    feed.begin()
    feed.add("- only a list\n- and more")
    feed.end()
    assert feed.said_something is False


def test_e15_a_note_is_its_first_sentence() -> None:
    said: list[str] = []
    feed = SpeechFeed(said.append)
    feed.start_request()
    feed.note(NOTE)
    assert said == ["I'll check the battery first."]
    feed.note("word " * 80)
    assert len(said) == 2 and 0 < len(said[1]) <= 200


def test_e15_what_the_app_says_itself_is_said_unchanged_and_at_once() -> None:
    said: list[str] = []
    SpeechFeed(said.append).say("I need you to check something on screen and click.")
    assert said == ["I need you to check something on screen and click."]
