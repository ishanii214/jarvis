"""Which windows and sites Jarvis may use, what in them is private, and what a step there does.

It knows nothing of Windows. Everything is judged by the names that a window gives its parts.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from itertools import takewhile
from typing import TYPE_CHECKING

from jarvis.hands.link import CURSOR, OWN, OWN_BROWSER
from jarvis.language import words_of
from jarvis.safety.approvals import HIDDEN
from jarvis.safety.levels import ALLOWED, Level, Ruling
from jarvis.safety.secrets import looks_secret
from jarvis.safety.urls import host_of

if TYPE_CHECKING:
    from collections.abc import Iterable

    from jarvis.hands.link import AppWindow, Control, View

BROWSERS = {"msedge", "chrome", "brave", "firefox", "opera", "vivaldi", OWN_BROWSER}

# In front of each = is the reason. In these three texts an indented line belongs to the one above it.
BLOCKED_PROGRAMS = """\
Commands and scripts have a card of their own. Use run_powershell or run_python. = cmd conhost openconsole
    windowsterminal wt powershell powershell_ise pwsh wsl bash mintty putty code cursor devenv pycharm64 idea64
    autohotkey64 powertoys.powerlauncher
Files and folders have tools of their own. = explorer
Windows security and the tools behind it are for the owner. = regedit taskmgr mmc msconfig perfmon resmon eventvwr
    control rundll32 systempropertiesadvanced useraccountcontrolsettings sechealthui securityhealthsystray
    credentialuibroker consent logonui lockapp
Keyboards on the screen, and other computers, are for the owner. = osk tabtip textinputhost voiceaccess mstsc msrdc
    anydesk teamviewer rustdesk vmconnect virtualboxvm vmware
Banks, payments and passwords are for the owner alone. = 1password bitwarden keepass keepassxc lastpass dashlane
    nordpass enpass protonpass roboform paytm phonepe
"""
BLOCKED_SITES = """\
Banks, payments and passwords are for the owner alone. = onlinesbi.sbi sbi.co.in kotak.com pnbindia.in paytm.com
    phonepe.com pay.google.com paypal.com razorpay.com payu.in ccavenue.com billdesk.com cashfree.com juspay.in
    stripe.com mobikwik.com freecharge.in cred.club wise.com revolut.com americanexpress.com indusind.com
    icicidirect.com hdfcsec.com jupiter.money fi.money bajajfinserv.in hsbc.co.in hsbc.com sc.com citi.com dbs.com
    chase.com capitalone.com zerodha.com groww.in upstox.com angelone.in 5paisa.com dhan.co indmoney.com coinbase.com
    binance.com coindcx.com wazirx.com passwords.google.com bitwarden.com 1password.com lastpass.com dashlane.com
Commands and scripts have a card of their own. Use run_powershell or run_python. = shell.cloud.google.com
    ssh.cloud.google.com colab.research.google.com github.dev vscode.dev replit.com codesandbox.io stackblitz.com
"""
# In what a program says about itself.
MONEY_PROGRAMS = ("bank", "wallet", "password manager", "authenticator")

MONEY = Ruling(Level.BLOCK, "Banks, payments and passwords are for the owner alone.")
OWN_PAGES = Ruling(Level.BLOCK, "Jarvis uses only web pages here, not the browser's own pages.")
PRIVATE_WINDOW = Ruling(Level.BLOCK, "Jarvis stays out of private windows.")
ELEVATED = Ruling(Level.BLOCK, "This app runs as administrator, and Windows keeps Jarvis out of it.")
OWN_WINDOW = Ruling(Level.BLOCK, "Jarvis doesn't operate its own window.")
CHOOSING_FILE = Ruling(Level.BLOCK, "Choosing a file is for the owner. Finish, and say which file it is.")

PRIVATE_ROOT = re.compile(r"[(\[][^()\[\]]*(?:Incognito|InPrivate)[^()\[\]]*[)\]]$")
PRIVATE_TITLE = re.compile(r"\[InPrivate\]|Private Browsing")

# What the names in a window mean. A word with = in front counts only as the whole name.
STEP_WORDS = """\
pay: pay, payment, buy, purchase, =order, order now, place order, confirm order, complete order, submit order,
    order total, donate, renew, =transfer, send money, transfer money, transfer funds, withdraw, recharge, top up,
    add money, add funds, deposit, invest, transfer now, =trade, trade now, =sell, sell now, =bid, place bid,
    place bet, pre order, request ride, start membership, start subscription, autopay, charged, billed, भुगतान, पेमेंट,
    पे करें, खरीदें, ऑर्डर करें, ऑर्डर दें, पैसे भेजें, रिचार्ज करें, दान करें, ट्रांसफ़र करें
leads: =buy, =buy online, =buy ticket, =buy tickets, =purchase, =order, =donate, =renew, =recharge, =खरीदें, =ऑर्डर करें
human: captcha, recaptcha, hcaptcha, security challenge, not a robot, you are human, you're human, रोबोट नहीं
neutral: ok, okay, continue, done, apply, save, start, ठीक है, जारी रखें, हो गया, लागू करें, सहेजें, बंद करें
confirm: yes, confirm, proceed, finish, sure, i'm sure, go ahead, do it, i understand, हाँ, जी हाँ, पुष्टि करें,
    आगे बढ़ें
unsaved: save, saved, saving, unsaved, keep, सेव, सहेजें, सहेजना
priced: subscribe, join, book, reserve, upgrade
settings: password, passcode, passkey, pin, security, privacy, two factor, two step, 2fa, authentication, verification,
    antivirus, virus, firewall, defender, protection, smartscreen, encryption, bitlocker, location, camera, microphone,
    permission, permissions, tracking, cookies, diagnostic, administrator, remote desktop, account, accounts, recovery,
    last seen, read receipts, पासवर्ड, पिन, सुरक्षा, गोपनीयता, प्राइवेसी, अनुमति, अनुमतियाँ, लोकेशन, स्थान, कैमरा,
    माइक्रोफ़ोन, अकाउंट, खाता
account: sign in, signin, sign out, sign up, log in, log out, login, logout, register, create account, add account,
    switch account, free trial, agree, accept, allow, authorize, authorise, approve, grant, trust, permit, verify,
    leave, exit group, block, unblock, report spam, unfollow, unfriend, unsubscribe, enable, disable, activate,
    deactivate, turn on, turn off, link device, =sign, sign here, sign document, adopt and sign, consent,
    continue with, continue as, make public, anyone with link, give access, revoke, transfer ownership, make admin,
    close account, साइन इन, साइन आउट, साइन अप, लॉग इन, लॉग आउट, रजिस्टर करें, सहमत, स्वीकार करें, मंज़ूर करें,
    अनुमति दें, ब्लॉक करें, ग्रुप छोड़ें, बाहर निकलें, चालू करें, बंद करें, हस्ताक्षर करें
install: install, uninstall, update, upgrade, =get, =run, run anyway, =keep, keep anyway, open anyway, add extension,
    add to chrome, इंस्टॉल, अनइंस्टॉल, अपडेट करें, अपग्रेड करें
delete: delete, remove, erase, discard, trash, clear all, clear chat, clear history, clear data, clear browsing data,
    empty, reset, wipe, unsend, don't save, already exists, cancel subscription, cancel order, cancel booking,
    cancel membership, cancel meeting, cancel event, cancel ride, cancel trip, cancel plan, cancel ticket,
    cancel appointment, cancel reservation, cancel service, cancel delivery, cancel renewal, cancel request,
    cancel application, cancel registration, end meeting, without saving, overwrite, =replace, to bin, restart,
    shut down, restore default, restore defaults, =forget, forget network, forget device, हटाएँ, हटा दें, मिटाएँ,
    मिटा दें, साफ़ करें, ऑर्डर रद्द, बुकिंग रद्द, टिकट रद्द, सदस्यता रद्द, डिलीट, निकालें, खाली करें, रीसेट करें,
    सेव न करें, सहेजें नहीं
send: send, post, publish, share, submit, reply, comment, tweet, repost, invite, join, call, dial, =answer, =book,
    book now, book ticket, book tickets, reserve, rsvp, vote, like, follow, subscribe, react, upload, apply now,
    =request, request access, add friend, go live, schedule post, schedule meeting, =connect, retweet, turn in,
    hand in, admit, make offer, merge pull request, commit changes, book appointment, book table, भेजें, पोस्ट करें,
    प्रकाशित करें, शेयर करें, साझा करें, सबमिट करें, जमा करें, जवाब दें, टिप्पणी करें, आमंत्रित करें, शामिल हों,
    जुड़ें, कॉल, बुक करें, लाइक करें, पसंद करें, फ़ॉलो करें, सब्सक्राइब करें, अपलोड करें, पोस्ट, शेयर, सबमिट, अपलोड,
    आवेदन करें
private: password, passcode, passphrase, pin, mpin, otp, one time code, one time password, verification code,
    security code, authentication code, digit code, enter code, =code, cvv, cvc, card number, account number, iban,
    ifsc, sort code, routing number, upi, vpa, aadhaar, aadhar, pan, social security, api key, secret key,
    recovery key, private key, access token, seed phrase, recovery phrase, card no, account no, a c no, cvv2, passport,
    sms code, 2fa code, authenticator code, login code, access code, backup code, पासवर्ड, पिन, एमपिन, ओटीपी,
    सत्यापन कोड, वेरिफ़िकेशन कोड, =कोड, सीवीवी, कार्ड नंबर, कार्ड संख्या, खाता नंबर, खाता संख्या, अकाउंट नंबर, यूपीआई,
    आधार, पैन
handover: wants to open this application, trying to open
way_out: =cancel, =close, =close dialog, =close window, =back, =go back, =search, =search people, =search contacts,
    =find, =find people, =रद्द करें, =बंद करें, =वापस, =वापस जाएँ, =पीछे, =पीछे जाएँ, =खोजें, =ढूँढें
search: search, =find, find in, =filter, filter by, खोज, खोजें, खोजो, ढूँढें, सर्च
stored: save, सहेजें, सेव करें
"""
# What the owner calls a site besides its address
OTHER_NAMES = {
    "mail.google.com": ("gmail",),
    "docs.google.com": ("google docs", "google sheets", "google slides"),
    "drive.google.com": ("google drive", "drive"),
    "calendar.google.com": ("google calendar", "calendar"),
    "keep.google.com": ("google keep",),
    "outlook.live.com": ("outlook",),
    "outlook.office.com": ("outlook",),
    "x.com": ("twitter",),
}
# Such as "co" of co.in
LONGEST_SECOND_END = 3
# A button of just this name is a no.
NO = "no: no, नहीं"
SMALL_WORDS = {"a", "an", "the", "this", "your", "my", "our"}
# They open a field as long as none holds a text, and send it after that.
OPENERS = {"reply", "comment", "जवाब दें", "टिप्पणी करें"}
# A text of only such words says that something has been saved. Editors say that by themselves after every change.
SAVED = {"saved", "saving", "autosaved", "autosaving", "सेव", "सहेजा"}
BESIDE_SAVED = """
draft drafts all changes was has have been is last just now few moments at to in on drive am pm ago today
s sec secs second seconds m min mins minute minutes h hour hours
ड्राफ्ट सभी बदलाव में किया किए जा रहा रहे हो गया गए है हैं
"""

RESULTS = {
    "open": ALLOWED,
    "change": ALLOWED,
    "save": Ruling(Level.ASK, "This saves or changes something outside this PC.", "save"),
    "send": Ruling(Level.ASK, "This sends something, or lets others see it."),
    "unknown": Ruling(Level.ASK, "Jarvis can't tell from the window what this does."),
    "delete": Ruling(Level.ASK, "This deletes, clears or gives up something."),
    "install": Ruling(Level.ASK, "This installs, updates or removes something."),
    "account": Ruling(
        Level.ASK,
        "This signs in or out, agrees to something, or changes a setting for security, privacy or an account.",
    ),
    "pay": Ruling(
        Level.BLOCK,
        "Paying, ordering and moving money are for the owner. Finish, and say what they have to press.",
    ),
    "human": Ruling(Level.BLOCK, "This checks that a person is there, so it is for the owner. Finish, and say so."),
}
BY_NAME = ("account", "install", "delete", "send")
BY_TITLE = ("settings", *BY_NAME)
BY_SURROUNDINGS = ("pay", *BY_TITLE)
# For these the title of the window counts, too, when there is a heading.
BY_WINDOW = {"pay", "account", "delete"}
# The lists of names that say nothing by themselves.
VAGUE = ("confirm", "neutral")

PRESSED = {"button", "link", "menu item"}
SETTERS = {"tick box", "switch", "option", "box", "slider"}
# Pressing or choosing one of these can do something at once.
AT_ONCE = (PRESSED | SETTERS | {"entry"}) - {"slider"}
# Their longer names are titles and messages.
TITLED = {"link", "tab", "entry"}
LONGEST_LABEL = 3
PRICE = re.compile(r"(?:[₹$€£]|\b(?:Rs\.?|INR))\s*\d|\d\s*(?:[₹$€£]|(?:Rs|INR)\b)", re.IGNORECASE)

CODE_WORDS = {"otp", "code", "passcode", "pin", "password", "कोड", "ओटीपी", "पिन", "पासवर्ड"}
OTHER_CODES = re.compile(r"(?<!\S)(?:(?:pin|zip|postal|error) code|पिन कोड)(?!\S)")
SHORT_NUMBER = re.compile(r"(?<!\w)(?:\d{4,8}|\d{2,4}[ -]\d{2,4})(?!\w)")


def judge_window(window: AppWindow) -> Ruling:
    program = window.program.lower()
    if program == OWN:
        return OWN_WINDOW
    if ruling := _by_name(BLOCKED_PROGRAMS).get(program):
        return ruling
    if program in BROWSERS:
        if PRIVATE_ROOT.search(HIDDEN.sub("", window.root_name).strip()) or PRIVATE_TITLE.search(window.title):
            return PRIVATE_WINDOW
    elif any(word in window.description.lower() for word in MONEY_PROGRAMS):
        return MONEY
    return ELEVATED if window.elevated else ALLOWED


def judge_address(address: str, in_browser: bool) -> Ruling:
    """For every page, also for one inside another page and in a program that isn't a browser."""
    site = site_of(address)
    if not site:
        return OWN_PAGES if in_browser else ALLOWED
    for blocked, ruling in _by_name(BLOCKED_SITES).items():
        if site == blocked or site.endswith(f".{blocked}"):
            return ruling
    return MONEY if "bank" in site else ALLOWED


def site_of(address: str) -> str:
    """The host of a web address, and nothing for any other address."""
    if not re.match("https?://", address, re.IGNORECASE):
        return ""
    # A user name in front of the host would hide it.
    return host_of(address).rpartition("@")[2]


def names_of(window: AppWindow, address: str) -> list[str]:
    """What the owner may call the app or the site. Not the title of the page, because a page can call itself anything."""
    site = site_of(address).removeprefix("www.")
    if not site:
        return [window.description, window.program]
    parts = site.split(".")
    # The part that belongs to one owner: "amazon" of amazon.co.in, and "whatsapp" of web.whatsapp.com.
    has_two_ends = len(parts) > 2 and len(parts[-1]) == 2 and len(parts[-2]) <= LONGEST_SECOND_END
    own = parts[-3 if has_two_ends else -2] if len(parts) > 1 else site
    return [own, *OTHER_NAMES.get(site, ())]


def is_search_field(control: Control) -> bool:
    """A long name with such a word in the middle is a question, as in "How is your job search going?"."""
    words = _plain(control.name)
    is_short = len(words.split()) <= LONGEST_LABEL
    is_named_so = bool(_begins_with(["search"], words)) or (is_short and _fits("search", [words]))
    return control.kind in ("field", "box") and (control.is_search or is_named_so)


def is_private_field(name: str) -> bool:
    return _fits("private", [OTHER_CODES.sub(" ", _plain(name)).strip()])


def is_only_code(name: str) -> bool:
    """A field of just this name wants a code from a message, or a program."""
    return f"={_plain(name)}" in _entries("private")


def is_private_text(text: str) -> bool:
    """A password, a card number and the like, or a code: few digits with a word that says what they are."""
    if looks_secret(text):
        return True
    if not SHORT_NUMBER.search(text):
        return False
    return not CODE_WORDS.isdisjoint(OTHER_CODES.sub(" ", _plain(text)).split())


def says_it_is_saved(text: str) -> bool:
    """Such as "Draft saved at 5:13 PM"."""
    words = set(_plain(re.sub(r"\d", " ", text)).split())
    return not words.isdisjoint(SAVED) and words <= SAVED | set(BESIDE_SAVED.split())


def judge_step(control: Control, view: View, does: str, option: str = "") -> tuple[str, Ruling]:
    """What a step does, and what follows from that. What Claude says about it can only make it stricter."""
    names = [control.name, option] if option else [control.name]
    return _strictest([*(_what_it_does(name, control, view) for name in names), *_as_a_choice(control, view), does])


def judge_enter(control: Control, view: View) -> tuple[str, Ruling]:
    """Outside a search field, Enter may press any button of the window, and nothing says which."""
    if is_search_field(control):
        return _strictest(["open"])
    # Number 0 is the page. There the key goes to whatever has the cursor.
    has_cursor = [control] if control.number else [other for other in view.controls if CURSOR in other.states]
    pressed = [other for other in has_cursor if other.kind != "field"]
    pressed += [other for other in view.controls if other.kind == "button"]
    chosen = [what for other in has_cursor for what in _as_a_choice(other, view)]
    return _strictest(["send", *(_what_it_does(each.name, each, view) for each in pressed), *chosen])


def rests_on(control: Control, view: View, option: str = "") -> set[int]:
    """The other lines that such a ruling rests on, by their numbers. 0 is the title of the window.

    Claude thinks for some seconds between reading and pressing. If one of these has changed, the ruling may be wrong.
    """
    names = [_plain(name) for name in (control.name, option)]
    found: set[int] = set()
    is_vague = any(_begins_with([*VAGUE, "priced"], name) for name in names)
    if is_vague or (control.kind == "entry" and control.dialog):
        found |= {0, control.dialog or control.heading}
    if control.dialog and control.kind in AT_ONCE:
        # It can become one for sharing.
        found.add(control.dialog)
    if any(f" {_plain(opener)} " in f" {name} " for opener in OPENERS for name in names):
        found |= {other.number for other in view.controls if other.kind == "field"}
    return found | {box.number for box in _boxes_of(control, view)}


def _strictest(results: list[str]) -> tuple[str, Ruling]:
    """Of several that are equally strict, the first. Whatever else the owner is asked about matters more than that
    something is sent, and that more than that it is saved."""
    result = max(results, key=lambda name: (RESULTS[name].level, {"save": 0, "send": 1}.get(name, 2)))
    return result, RESULTS[result]


def _as_a_choice(control: Control, view: View) -> list[str]:
    """What an entry of an open box does. Pressing it is the same as choosing it."""
    return [_what_it_does(name, box, view) for box in _boxes_of(control, view) for name in (box.name, control.name)]


def _boxes_of(entry: Control, view: View) -> list[Control]:
    """The one that the entry lies in, and all that are open: many pages put the list of a box somewhere else.

    What a search field suggests is only a text.
    """
    if entry.kind != "entry":
        return []
    # New lines have higher numbers than older ones, wherever they stand. Only their order says what is in what.
    around, depth = set[int](), entry.depth
    for other in reversed(list(takewhile(lambda each: each.number != entry.number, view.controls))):
        if other.depth < depth:
            around.add(other.number)
            depth = other.depth
    boxes = [other for other in view.controls if other.kind == "box" and not is_search_field(other)]
    return [box for box in boxes if box.number in around or "open" in box.states]


def _what_it_does(name: str, control: Control, view: View) -> str:
    around = _Around.of(control, view)
    by_name = [_by_its_words(name, control, around), _by_the_price(name, control, around), _by_the_site(name, control)]
    return _strictest(by_name)[0]


@dataclass(frozen=True)
class _Around:
    """What the window says around a control. dialog: the title of the one it is in, then its texts.

    called: its title, and the heading above the control if that is in the dialog too. Many have only that one.
    """

    dialog: tuple[str, ...]
    called: tuple[str, ...]
    heading: str
    title: str
    has_text: bool

    @classmethod
    def of(cls, control: Control, view: View) -> _Around:
        titles, texts = [], []
        if control.dialog:
            titles = [other.name for other in view.controls if other.number == control.dialog] or [""]
            texts = [other.name for other in view.controls if _is_text_in(control.dialog, other)]
        above = next((other for other in view.controls if other.number == control.heading), None)
        called = [*titles, above.name] if above and above.dialog == control.dialog != 0 else titles
        has_text = any(other.kind == "field" and other.value and not is_search_field(other) for other in view.controls)
        return cls((*titles, *texts), tuple(called), above.name if above else "", view.title, has_text)


def _is_text_in(dialog: int, control: Control) -> bool:
    return control.dialog == dialog and control.kind in ("text", "heading")


def _by_its_words(name: str, control: Control, around: _Around) -> str:
    """The first rule that fits decides."""
    words, dialog = _plain(name), [_plain(text) for text in around.dialog]
    called = [_plain(text) for text in around.called]
    said = _first_that_fits(BY_NAME, [words], around.has_text) if _is_label(control, words) else ""

    if _is_pressed(control, words) and _fits("pay", [words]):
        return "unknown" if _only_leads_there(control, words) else "pay"
    if control.kind in PRESSED - {"link"} and PRICE.search(name):
        return "pay"
    if _fits("human", [words, *dialog, _plain(control.frame)]):
        return "human"
    if not words or (_is_pressed(control, words) and not _is_readable(words)):
        return "unknown"
    if control.kind == "button" and words.startswith("open") and _fits("handover", dialog):
        # The browser asks whether a page may start a program of this PC.
        return "unknown"
    if control.kind == "button" and words in _entries("no") and _fits("unsaved", dialog):
        # Old programs ask like this before they throw changes away.
        return "delete"
    is_sending = control.kind in AT_ONCE and _fits("send", called, around.has_text)
    if is_sending and control.kind != "entry" and _fits("way_out", [words]):
        return "open"
    is_whole = any(words in _entries(each) for each in VAGUE)
    if is_whole or (_is_pressed(control, words) and _begins_with(VAGUE, words) and not said):
        return _by_what_is_around(control, words, dialog, around)
    if control.kind in SETTERS and _fits("settings", [words, _plain(around.heading), _plain(around.title), *called]):
        return "account"
    if control.kind == "entry" and (at_once := _first_that_fits(BY_TITLE, called, around.has_text)):
        # Like a person in a share menu.
        return at_once
    return said or ("send" if is_sending else "open")


def _only_leads_there(control: Control, words: str) -> bool:
    """Whether this is a link of a page such as "Buy", behind which the shop begins. Paying there is a button."""
    return control.kind == "link" and not control.dialog and bool(site_of(control.address)) and _fits("leads", [words])


def _by_what_is_around(control: Control, words: str, dialog: list[str], around: _Around) -> str:
    """For a name that says nothing by itself, such as "OK"."""
    if control.dialog and not any(dialog):
        return "unknown"
    heading, title = _plain(around.heading), _plain(around.title)
    is_neutral = _begins_with(VAGUE, words) == "neutral"
    for name in BY_SURROUNDINGS:
        if _fits(name, dialog or [heading or title], around.has_text):
            return "account" if name == "settings" else name
        if name in BY_WINDOW and not dialog and _fits(name, [title]):
            # Shops have "Buy" in the title of every page.
            return "unknown" if name == "pay" and is_neutral else name
    # A yes in a form is only an answer. What sends the form is a button.
    return "open" if is_neutral or control.kind in SETTERS else "unknown"


def _by_the_price(name: str, control: Control, around: _Around) -> str:
    """What to think of a price near a name such as "Confirm" or "Subscribe"."""
    words = _plain(name)
    kind = _begins_with([*VAGUE, "priced"], words) if _is_pressed(control, words) else ""
    if kind and any(PRICE.search(text) for text in around.dialog):
        # A filter has prices too.
        return "unknown" if kind == "neutral" else "pay"
    if kind and not control.dialog and PRICE.search(around.heading):
        return "unknown"
    return "open"


def _by_the_site(name: str, control: Control) -> str:
    """What is saved on a page is kept somewhere else than on this PC. "Save as" only opens a dialog that asks how."""
    words = _plain(name)
    # In Hindi the verb comes last.
    is_last = any(f" {words}".endswith(f" {entry}") for entry in _entries("stored"))
    is_saving = (is_last or _begins_with(["stored"], words)) and _is_pressed(control, words) and words != "save as"
    return "save" if is_saving and site_of(control.address) else "open"


def _is_label(control: Control, words: str) -> bool:
    """Whether the name says what the control does. Longer names of links and entries are titles and messages."""
    return control.kind not in TITLED or len(words.split()) <= LONGEST_LABEL


def _is_pressed(control: Control, words: str) -> bool:
    return control.kind in PRESSED and _is_label(control, words)


def _is_readable(words: str) -> bool:
    """Whether these are letters that the lists have. Others can look the same, such as a Cyrillic S."""
    return all(unicodedata.name(char, "").startswith(("LATIN", "DEVANAGARI")) for char in words if char.isalpha())


def _first_that_fits(names: Iterable[str], texts: list[str], has_text: bool) -> str:
    found = next((name for name in names if _fits(name, texts, has_text)), "")
    return "account" if found == "settings" else found


def _fits(name: str, texts: list[str], has_text: bool = True) -> bool:
    """Whether an entry of this list stands in one of the texts, word for word."""
    return any(
        text == entry[1:] if entry.startswith("=") else f" {entry} " in f" {text} "
        for entry in _entries(name)
        for text in texts
        if has_text or entry not in OPENERS
    )


def _begins_with(names: Iterable[str], words: str) -> str:
    """The first of these lists of which an entry stands at the beginning."""
    return next((name for name in names if any(f"{words} ".startswith(f"{entry} ") for entry in _entries(name))), "")


def _plain(text: str) -> str:
    """Only the words, in small letters and in one spelling. Marks alone, as in an emoji, are no word."""
    text = HIDDEN.sub("", " ".join(text.split())).replace("’", "'")
    # Letters of full width become normal ones.
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub("[\u093c\ufe00-\ufe0f]", "", text).replace("ँ", "ं")
    words = [word.strip("'") for word in words_of(text) if any(char.isalnum() for char in word)]
    return " ".join([word for word in words if word not in SMALL_WORDS] or words)


@cache
def _entries(name: str) -> tuple[str, ...]:
    """A list of STEP_WORDS in plain words, with the = where it has one."""
    lists = dict(line.split(": ", 1) for line in [*_joined(STEP_WORDS), NO])
    entries = [entry.strip() for entry in lists[name].split(",")]
    return tuple(("=" if entry.startswith("=") else "") + _plain(entry) for entry in entries)


@cache
def _by_name(blocked: str) -> dict[str, Ruling]:
    """The programs or sites of such a text, each with the reason in front of its line."""
    lines = [line.split(" = ", 1) for line in _joined(blocked)]
    return {name: Ruling(Level.BLOCK, reason) for reason, names in lines for name in names.split()}


def _joined(text: str) -> list[str]:
    return re.sub(r"\n +", " ", text).splitlines()
