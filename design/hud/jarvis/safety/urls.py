"""Which web addresses may be opened without asking.

Opening an address sends it to a site, so an address can carry the owner's data away. What can't do that is allowed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import unquote, unquote_plus

from jarvis.safety.levels import ALLOWED, Level, Ruling, strictest

LONGEST_ADDRESS = 2000
LONGEST_UNASKED = 150
USUAL_PORTS = {"http": 80, "https": 443}
LAST_PORT = 65535
LOCAL_ENDINGS = (".local", ".lan", ".home", ".internal", ".localhost", ".test", ".arpa")

NOT_USABLE = Ruling(Level.BLOCK, "That isn't a usable web address.")
NOT_NORMAL = Ruling(Level.BLOCK, "That isn't a normal web address.")
NOT_WEB = Ruling(Level.BLOCK, "Only http and https addresses can be opened.")
HIDDEN_SITE = Ruling(Level.BLOCK, "The address hides its real site behind a user name.")
ODD_LETTERS = Ruling(Level.ASK, "The site's name uses unusual letters, which can imitate another site.")
LOCAL = Ruling(Level.ASK, "This address is on your own network or PC.", "address")
ODD_PORT = Ruling(Level.ASK, "The address uses an unusual port.", "address")
LONG = Ruling(Level.ASK, "The address is unusually long and could carry information with it.", "address")
CARRIES = Ruling(Level.ASK, "This address takes the text below to that site.", "address")
DRAFTS = {
    "Gmail": Ruling(Level.ASK, "Google gets this draft as soon as the page opens.", "draft"),
    "WhatsApp": Ruling(Level.ASK, "WhatsApp gets this draft as soon as the page opens.", "draft"),
}

# Paths that may carry a query, because the query is what the owner searches for or watches. "/x/..." stands for
# everything below /x, and "..." for the whole site. Paths that only send people on to another site are left out.
GOOGLE = ("/search", "/maps", "/maps/...")
GOOGLE_MAPS = ("/", "/maps", "/maps/...")
BING = ("/search", "/images/search", "/videos/search", "/maps")
YOUTUBE = ("/results", "/search", "/watch", "/playlist")
MAY_CARRY_QUERY = {
    "google.com": GOOGLE,
    "www.google.com": GOOGLE,
    "www.google.co.uk": GOOGLE,
    "www.google.co.in": GOOGLE,
    "maps.google.com": GOOGLE_MAPS,
    "bing.com": BING,
    "www.bing.com": BING,
    "duckduckgo.com": ("/",),
    "youtube.com": YOUTUBE,
    "www.youtube.com": YOUTUBE,
    "m.youtube.com": YOUTUBE,
    "music.youtube.com": YOUTUBE,
    "youtu.be": ("...",),
    "open.spotify.com": ("/search/...", "/track/...", "/album/...", "/artist/...", "/playlist/..."),
    "www.netflix.com": ("/search", "/watch/...", "/title/..."),
    "www.primevideo.com": ("/search", "/detail/..."),
    "www.amazon.in": ("/s",),
    "www.amazon.com": ("/s",),
    "www.flipkart.com": ("/search",),
    "soundcloud.com": ("/search",),
    "www.twitch.tv": ("/search",),
}
WIKIPEDIA = ("/wiki/...", "/w/index.php")

# The two pages that fill in a message from their address, and what may stand in it.
GMAIL = "mail.google.com"
GMAIL_PAGE = re.compile(r"/mail/(?:u/[0-9]{1,2}/)?")
GMAIL_PARTS = {"to", "cc", "bcc", "su", "body"}
GMAIL_SETTINGS = {("view", "cm"), ("fs", "1"), ("tf", "1"), ("tf", "cm")}
GMAIL_FOLDERS = {"inbox", "starred", "snoozed", "imp", "sent", "scheduled", "drafts", "all", "spam", "trash"}
WHATSAPP = "wa.me"
WHATSAPP_PAGE = re.compile(r"/(?:\+?([0-9]+)/?)?")


@dataclass(frozen=True)
class Draft:
    """A message that an address fills in. The owner looks it over and sends it."""

    app: Literal["Gmail", "WhatsApp"]
    text: str
    to: str = ""
    cc: str = ""
    bcc: str = ""
    subject: str = ""

    @property
    def is_empty(self) -> bool:
        """A WhatsApp number alone counts as empty: it is the page's address, like that of any other page."""
        return not (self.text or self.subject or (self.app == "Gmail" and (self.to or self.cc or self.bcc)))


def judge_url(text: str) -> tuple[Ruling, str]:
    """Returns the ruling and the tidied address."""
    address = text.strip(" ")
    if not address or len(address) > LONGEST_ADDRESS:
        return NOT_USABLE, address
    if re.search(r"[\x00-\x20\x7f-\x9f\\]", address):
        return NOT_NORMAL, address
    if "://" not in address:
        if not re.match(r"[\w-]+(\.[\w-]+)+(:\d+)?([/?#]|$)", address):
            return NOT_WEB, address
        address = f"https://{address}"
    scheme, rest = address.split("://", 1)
    if scheme.lower() not in USUAL_PORTS:
        return NOT_WEB, address
    return _judge_rest(scheme.lower(), rest), address


def host_of(address: str) -> str:
    """The site of an address that judge_url has let through, for showing it."""
    site = re.split(r"[/?#]", address.split("://", 1)[-1], maxsplit=1)[0]
    return re.sub(r":\d*$", "", site).lower().removesuffix(".")


def sent_along(address: str) -> str:
    """What the part after the ? or # tells the site, one line for each value. Empty when there is none."""
    before, _, fragment = address.partition("#")
    lines = []
    for part in filter(None, before.partition("?")[2].split("&")):
        name, sign, value = part.partition("=")
        lines.append(unquote_plus(f"{name}: {value}" if sign else name))
    if fragment:
        lines.append(f"after the #: {unquote(fragment)}")
    return "\n".join(_in_one_line(line) for line in lines)


def values_in(address: str) -> list[str]:
    """What stands after the ? and the #, without the names in front of the signs."""
    before, _, fragment = address.partition("#")
    parts = [part.partition("=") for part in before.partition("?")[2].split("&") if part]
    return [unquote_plus(value if sign else name) for name, sign, value in parts] + [unquote(fragment)]


def draft_in(address: str) -> Draft | None:
    """The message that an address fills in at Gmail or WhatsApp, if there is nothing else in it."""
    scheme, _, rest = address.partition("://")
    site, path, query, fragment = _parts_of(rest)
    path = path or "/"
    pieces = [piece.partition("=") for piece in query.split("&") if piece]
    given = [(unquote_plus(name), unquote_plus(value)) for name, _, value in pieces]
    values = dict(given)
    # With a name that stands there twice, nobody knows which one the page takes.
    if scheme.lower() != "https" or fragment or len(values) < len(given):
        return None
    if site.lower() == WHATSAPP and (page := WHATSAPP_PAGE.fullmatch(path)) and values.keys() <= {"text"}:
        return Draft("WhatsApp", _with_line_ends(values.get("text", "")), to=f"+{page[1]}" if page[1] else "")
    if site.lower() != GMAIL or not GMAIL_PAGE.fullmatch(path) or ("view", "cm") not in given:
        return None
    parts = dict(item for item in given if item not in GMAIL_SETTINGS)
    if not parts.keys() <= GMAIL_PARTS:
        return None
    to, cc, bcc, subject = (_in_one_line(parts.get(name, "")) for name in ("to", "cc", "bcc", "su"))
    return Draft("Gmail", _with_line_ends(parts.get("body", "")), to, cc, bcc, subject)


def _parts_of(rest: str) -> tuple[str, str, str, str]:
    """The site, the path, and what stands after the ? and the #, from what follows the ://."""
    parts = re.fullmatch(r"([^/?#]*)([^?#]*)(?:\?([^#]*))?(?:#(.*))?", rest, re.DOTALL)
    return parts[1], parts[2], parts[3] or "", parts[4] or ""


def _in_one_line(text: str) -> str:
    """A line end inside a value mustn't look like the beginning of the next one."""
    return text.replace("\n", "[U+000A]")


def _with_line_ends(text: str) -> str:
    return text.replace("\r\n", "\n")


def _judge_rest(scheme: str, rest: str) -> Ruling:
    site, path, query, fragment = _parts_of(rest)
    if "@" in site:
        return HIDDEN_SITE
    parts = re.fullmatch(r"(\[[0-9a-fA-F:.]+\]|[^\[\]:]*)(?::([0-9]*))?", site)
    if not parts:
        return NOT_NORMAL
    host = parts[1].lower().removesuffix(".")
    port = int(parts[2]) if parts[2] else USUAL_PORTS[scheme]
    labels = host.split(".")
    is_ipv6 = host.startswith("[")
    if not all(labels) or port > LAST_PORT or not (is_ipv6 or _is_site_name(host)):
        return NOT_NORMAL
    return strictest(
        ODD_LETTERS if not host.isascii() or any(label.startswith("xn--") for label in labels) else ALLOWED,
        LOCAL if is_ipv6 or _is_local(host, labels) else ALLOWED,
        ODD_PORT if port != USUAL_PORTS[scheme] else ALLOWED,
        LONG if len(host) + len(path) > LONGEST_UNASKED else ALLOWED,
        _judge_text(f"{scheme}://{rest}", host, path or "/", query, fragment),
    )


def _judge_text(address: str, host: str, path: str, query: str, fragment: str) -> Ruling:
    """Whether the site may get what stands after the ? and the #."""
    if not (query or fragment) or _may_carry_query(host, path):
        return ALLOWED
    if host == GMAIL and GMAIL_PAGE.fullmatch(path) and not query and fragment in GMAIL_FOLDERS:
        return ALLOWED
    draft = draft_in(address)
    if draft is None:
        return CARRIES
    return ALLOWED if draft.is_empty else DRAFTS[draft.app]


def _is_site_name(host: str) -> bool:
    """Browsers decode %65 in a site's name, so such a name could stand for one that is judged differently."""
    return all(char.isalnum() or char in "-_." or not char.isascii() for char in host)


def _is_local(host: str, labels: list[str]) -> bool:
    last = labels[-1]
    return len(labels) == 1 or last.isdigit() or last.startswith("0x") or host.endswith(LOCAL_ENDINGS)


def _may_carry_query(host: str, path: str) -> bool:
    # A browser turns /maps/../url into /url, also when the dots are written as %2e.
    if any(part in (".", "..") for part in re.sub("%2e", ".", path, flags=re.IGNORECASE).split("/")):
        return False
    rules = WIKIPEDIA if re.fullmatch(r"[a-z]+\.wikipedia\.org", host) else MAY_CARRY_QUERY.get(host, ())
    patterns = (re.escape(rule).replace(r"\.\.\.", ".*") for rule in rules)
    return any(re.fullmatch(pattern, path, re.DOTALL) for pattern in patterns)
