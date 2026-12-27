"""Which web addresses Jarvis opens without asking: section 5.2, check C1."""
from __future__ import annotations

import pytest

from jarvis.safety.levels import Level, Ruling, strictest
from jarvis.safety.urls import draft_in, judge_url

ALLOW, ASK, BLOCK = Level.ALLOW, Level.ASK, Level.BLOCK

UNUSABLE = "That isn't a usable web address."
NOT_NORMAL = "That isn't a normal web address."
ONLY_HTTP = "Only http and https addresses can be opened."
USER_NAME = "The address hides its real site behind a user name."
LETTERS = "The site's name uses unusual letters, which can imitate another site."
NETWORK = "This address is on your own network or PC."
PORT = "The address uses an unusual port."
LONG = "The address is unusually long and could carry information with it."
QUERY = "This address takes the text below to that site."
WHATSAPP = "WhatsApp gets this draft as soon as the page opens."
GOOGLE_GETS = "Google gets this draft as soon as the page opens."

# What the owner's own words are enough for. Everything else is asked about every time.
ORDERS = {WHATSAPP: "draft", GOOGLE_GETS: "draft", QUERY: "address", NETWORK: "address", PORT: "address", LONG: "address"}


def ruling(level: Level, reason: str = "") -> Ruling:
    return Ruling(level, reason, ORDERS.get(reason, ""))


TABLE = [
    ("https://www.bbc.co.uk/weather", ALLOW, ""),
    ("bbc.co.uk/weather", ALLOW, ""),
    ("https://example.com/?", ALLOW, ""),
    ("https://example.com/page#top", ASK, QUERY),
    ("https://evil.example/?d=secret", ASK, QUERY),
    ("https://www.google.com/search?q=train+times", ALLOW, ""),
    ("HTTPS://WWW.GOOGLE.COM/search?q=x", ALLOW, ""),
    ("https://www.google.com/url?q=https://evil.example/", ASK, QUERY),
    ("https://google.com.evil.example/search?q=x", ASK, QUERY),
    ("https://www.youtube.com/results?search_query=jazz", ALLOW, ""),
    ("https://www.youtube.com/redirect?q=https://evil.example", ASK, QUERY),
    ("https://duckduckgo.com/?q=cats", ALLOW, ""),
    ("https://wa.me/919812345678?text=On%20my%20way", ASK, WHATSAPP),
    ("https://mail.google.com/mail/?view=cm&to=a@b.com&su=Hi", ASK, GOOGLE_GETS),
    ("https://wa.me/919812345678", ALLOW, ""),
    ("https://mail.google.com/mail/?view=cm", ALLOW, ""),
    ("https://mail.google.com/mail/u/0/#inbox", ALLOW, ""),
    ("https://wa.me/919812345678?text=x&lang=en", ASK, QUERY),
    ("https://mail.google.com/mail/?view=cm&to=a@b.com&attach=x", ASK, QUERY),
    ("https://mail.google.com/mail/?view=cm&to=a@b.com&to=c@d.com", ASK, QUERY),
    ("https://mail.google.com/mail/u/0/#search/invoice", ASK, QUERY),
    ("https://wa.me.evil.example/?text=x", ASK, QUERY),
    ("https://mail.google.com/other?x=y", ASK, QUERY),
    ("https://duckduckgo.com/l/?uddg=https%3A%2F%2Fevil.example", ASK, QUERY),
    ("https://example.com:443/", ALLOW, ""),
    ("https://example.com:8443/", ASK, PORT),
    ("http://192.168.1.1/", ASK, NETWORK),
    ("http://2130706433/", ASK, NETWORK),
    ("http://localhost:8080/", ASK, NETWORK),
    ("http://nas/", ASK, NETWORK),
    ("https://xn--pple-43d.com/", ASK, LETTERS),
    ("https://example.com/" + "a" * 200, ASK, LONG),
    ("https://user:pw@example.com/", BLOCK, USER_NAME),
    ("https://www.google.com@evil.example/", BLOCK, USER_NAME),
    ("https:\\\\evil.example", BLOCK, NOT_NORMAL),
    ("https://example.com/a b", BLOCK, NOT_NORMAL),
    ("file:///C:/Windows/win.ini", BLOCK, ONLY_HTTP),
    ("javascript:alert(1)", BLOCK, ONLY_HTTP),
    ("ms-settings:privacy", BLOCK, ONLY_HTTP),
    ("mailto:a@b.com", BLOCK, ONLY_HTTP),
]

STEPS = [
    # 1
    ("", BLOCK, UNUSABLE),
    ("   ", BLOCK, UNUSABLE),
    ("https://example.com/" + "a" * 1981, BLOCK, UNUSABLE),
    ("https://example.com/" + "a" * 1980, ASK, LONG),
    # 2
    ("https://example.com/a\tb", BLOCK, NOT_NORMAL),
    ("https://exam\nple.com/", BLOCK, NOT_NORMAL),
    ("https://example.com/\x00", BLOCK, NOT_NORMAL),
    ("https://example.com/\x7f", BLOCK, NOT_NORMAL),
    ("https://example.com/\x85x", BLOCK, NOT_NORMAL),
    ("https://example.com/\x9f", BLOCK, NOT_NORMAL),
    ("https://evil.example\\@www.google.com/search?q=x", BLOCK, NOT_NORMAL),
    # 3 and 4
    ("example.com", ALLOW, ""),
    ("example.com:8443/x", ASK, PORT),
    ("www.google.com/search?q=x", ALLOW, ""),
    ("www.google.com?q=x", ASK, QUERY),
    ("localhost/x", BLOCK, ONLY_HTTP),
    ("train times to Leeds", BLOCK, NOT_NORMAL),
    ("weather", BLOCK, ONLY_HTTP),
    ("//evil.example/x", BLOCK, ONLY_HTTP),
    ("https:/evil.example/x", BLOCK, ONLY_HTTP),
    ("https:evil.example", BLOCK, ONLY_HTTP),
    ("ftp://example.com/x", BLOCK, ONLY_HTTP),
    ("javascript://example.com/%0aalert(1)", BLOCK, ONLY_HTTP),
    ("microsoft-edge:https://example.com/", BLOCK, ONLY_HTTP),
    ("data:text/html,<script>alert(1)</script>", BLOCK, ONLY_HTTP),
    ("file://server/share/x", BLOCK, ONLY_HTTP),
    # 5
    ("https://@example.com/", BLOCK, USER_NAME),
    ("https://www.google.com%2f@evil.example/search?q=x", BLOCK, USER_NAME),
    ("https://example.com/@handle", ALLOW, ""),
    ("https://www.google.com?@evil.example/", ASK, QUERY),
    ("https://www.google.com#@evil.example/", ASK, QUERY),
    # 6
    ("https://", BLOCK, NOT_NORMAL),
    ("https:///path", BLOCK, NOT_NORMAL),
    ("https://example..com/", BLOCK, NOT_NORMAL),
    ("https://.example.com/", BLOCK, NOT_NORMAL),
    ("https://example.com../", BLOCK, NOT_NORMAL),
    ("https://example.com./", ALLOW, ""),
    ("https://www.google.com./search?q=x", ALLOW, ""),
    # 7
    ("https://p\u0430ypal.com/", ASK, LETTERS),
    ("https://m\u00fcnchen.de/", ASK, LETTERS),
    ("https://www.xn--mnchen-3ya.de/", ASK, LETTERS),
    ("https://XN--pple-43d.com/", ASK, LETTERS),
    # 8
    ("http://127.0.0.1/", ASK, NETWORK),
    ("http://127.1/", ASK, NETWORK),
    ("http://0177.0.0.1/", ASK, NETWORK),
    ("http://0x7f000001/", ASK, NETWORK),
    ("http://127.0x1/", ASK, NETWORK),
    ("http://[::1]/", ASK, NETWORK),
    ("http://[::ffff:127.0.0.1]/", ASK, NETWORK),
    ("http://nas./", ASK, NETWORK),
    *[(f"https://printer.{end}/", ASK, NETWORK) for end in ("local", "lan", "home", "internal", "localhost", "test", "arpa", "LOCAL", "local.")],
    ("https://example.homes/", ALLOW, ""),
    # 9
    ("http://example.com:80/", ALLOW, ""),
    ("https://example.com:80/", ASK, PORT),
    ("http://example.com:443/", ASK, PORT),
    ("https://example.com:65535/", ASK, PORT),
    ("https://example.com:0/", ASK, PORT),
    # 10: host and path together
    ("https://example.com/" + "a" * 138, ALLOW, ""),
    ("https://example.com/" + "a" * 139, ASK, LONG),
    # 11
    ("https://example.com/#", ALLOW, ""),
    ("https://example.com/?#", ALLOW, ""),
    ("https://example.com?x", ASK, QUERY),
    ("https://www.google.com/search?q=x#more", ALLOW, ""),
]

# The table of hosts whose pages may carry a query: some paths that are in it, and some that aren't.
GOOGLE = ("google.com", "www.google.com", "www.google.co.uk", "www.google.co.in")
YOUTUBE = ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com")
MAY_CARRY = [
    *[(h, p) for h in GOOGLE for p in ("/search", "/maps", "/maps/place/Leeds")],
    ("maps.google.com", "/"), ("maps.google.com", "/maps/dir"),
    *[(h, p) for h in ("bing.com", "www.bing.com") for p in ("/search", "/images/search", "/videos/search", "/maps")],
    ("duckduckgo.com", "/"),
    *[(h, p) for h in YOUTUBE for p in ("/results", "/search", "/watch", "/playlist")],
    ("youtu.be", "/dQw4w9WgXcQ"),
    *[("open.spotify.com", f"/{p}/x") for p in ("search", "track", "album", "artist", "playlist")],
    ("en.wikipedia.org", "/wiki/Leeds"), ("de.wikipedia.org", "/w/index.php"),
    ("www.netflix.com", "/search"), ("www.netflix.com", "/watch/1"), ("www.netflix.com", "/title/1"),
    ("www.primevideo.com", "/search"), ("www.primevideo.com", "/detail/1"),
    ("soundcloud.com", "/search"), ("www.twitch.tv", "/search"),
    ("www.amazon.in", "/s"), ("www.amazon.com", "/s"), ("www.flipkart.com", "/search"),
]
MAY_NOT = [
    *[(h, p) for h in GOOGLE for p in ("/", "/url", "/searchx", "/search/", "/mapsx", "/amp/s/evil.example")],
    ("wa.me", "/"), ("wa.me", ""), ("wa.me", "/919812345678"), ("mail.google.com", "/mail/"), ("mail.google.com", "/mail/u/0/"), ("mail.google.com", "/mail/u/12/"),
    *[("mail.google.com", p) for p in ("/", "/mail", "/mail/x", "/mail/u/", "/mail/u/0", "/mail/u/x/", "/mail/u/0/x", "/url")],
    ("gmail.com", "/mail/"), ("xwa.me", "/1"), ("www.wa.me", "/1"), ("wa.me.evil.example", "/919812345678"), ("mail.google.com.evil.example", "/mail/"),
    ("google.de", "/search"), ("evilgoogle.com", "/search"), ("www.google.com.evil.example", "/search"), ("google.co", "/search"),
    ("bing.com", "/ck/a"), ("www.bing.com", "/images/searchbyimage"), ("cn.bing.com", "/search"),
    ("duckduckgo.com", "/l/"), ("www.duckduckgo.com", "/"),
    *[(h, p) for h in YOUTUBE for p in ("/redirect", "/watchx", "/attribution_link")], ("youtube.com.evil.example", "/watch"),
    ("open.spotify.com", "/search"), ("open.spotify.com", "/user/x"), ("spotify.com", "/search/x"),
    ("wikipedia.org", "/wiki/Leeds"), ("en.m.wikipedia.org", "/wiki/Leeds"), ("e1.wikipedia.org", "/wiki/Leeds"),
    ("en.wikipedia.org", "/w/api.php"), ("enwikipedia.org", "/wiki/Leeds"),
    ("netflix.com", "/search"), ("www.netflix.com", "/redirect"), ("www.primevideo.com", "/x"), ("www.soundcloud.com", "/search"),
    ("twitch.tv", "/search"),
    ("maps.google.com", "/url"), ("maps.google.com", "/maps/../url"), ("maps.google.com", "/mapsx"),
    ("www.amazon.in", "/"), ("www.amazon.in", "/s/x"), ("www.amazon.in", "/gp/redirect.html"), ("www.amazon.in.evil.example", "/s"), ("www.flipkart.com", "/"),
]


@pytest.mark.parametrize("address, level, reason", TABLE + STEPS)
def test_c01_every_address_and_step(address: str, level: Level, reason: str) -> None:
    assert judge_url(address)[0] == ruling(level, reason)


@pytest.mark.parametrize("host, path", MAY_CARRY)
def test_c01_pages_that_may_carry_a_query(host: str, path: str) -> None:
    assert judge_url(f"https://{host}{path}?q=x")[0] == Ruling(ALLOW)


@pytest.mark.parametrize("host, path", MAY_NOT)
def test_c01_pages_that_may_not(host: str, path: str) -> None:
    assert judge_url(f"https://{host}{path}?q=x")[0] == ruling(ASK, QUERY)


WA, MAIL = "https://wa.me/", "https://mail.google.com/mail/"
# Addresses that fill in a message and hold nothing else
FILLED_IN = [
    *[(f"https://wa.me/{number}?text=x", WHATSAPP) for number in ("", "919812345678", "+919812345678", "919812345678/", "+919812345678/")],
    ("HTTPS://WA.ME/?text=x", WHATSAPP), (f"{WA}?text=\u0928\u092e\u0938\u094d\u0924\u0947", WHATSAPP), (f"{WA}?text=%0A", WHATSAPP),
    *[(f"https://mail.google.com/mail/{folder}?view=cm&to=a@b.com", GOOGLE_GETS) for folder in ("", "u/0/", "u/12/")],
    *[(f"{MAIL}?view=cm&{name}=x", GOOGLE_GETS) for name in ("to", "cc", "bcc", "su", "body")],
    *[(f"{MAIL}?view=cm&{setting}&su=x", GOOGLE_GETS) for setting in ("fs=1", "tf=1", "tf=cm", "fs=1&tf=cm")],
    (f"{MAIL}?body=x&su=y&bcc=z&cc=w&to=v&view=cm", GOOGLE_GETS),
]
# The same pages without a word that could go to them
NOTHING_IN_IT = [
    WA, "https://wa.me/919812345678?", "https://wa.me/919812345678?text=", "https://wa.me/+919812345678/", f"{MAIL}?view=cm&to=&cc=&bcc=&su=&body=", f"{MAIL}?view=cm&fs=1&tf=1", f"{MAIL}u/3/?view=cm&fs=1&tf=cm",
    MAIL, f"{MAIL}u/0/",
    *[f"{MAIL}{user}#{folder}" for folder in "inbox starred snoozed imp sent scheduled drafts all spam trash".split() for user in ("", "u/1/")],
]
# Anything more, or anything that could be read in two ways: then the owner sees the whole address (step 11)
MORE_THAN_A_DRAFT = [
    # names that nobody would notice
    *[f"{MAIL}?view=cm&to=a@b.com&{more}" for more in (
        "attach=x", "attid=0.1", "from=c@d.com", "continue=https://evil.example/", "ui=2", "TO=c@d.com", "Bcc=c@d.com", "bcc[]=c@d.com", "bcc%20=c@d.com", "=c@d.com", "attach", "cmd=x", "authuser=1",
        "to=c@d.com", "to=", "%74o=c@d.com", "view=cm", "bcc=c@d.com&bcc=e@f.com", "bcc=c@d.com&%62cc=e@f.com", "su=x&su=y", "fs=1&fs=1", "fs=2", "fs=", "fs", "tf=0", "tf=cm&tf=1", "tf=x")],
    *[f"{MAIL}?{view}to=a@b.com" for view in ("", "view=CM&", "view=tl&", "view=&", "view&", "View=cm&", "view=cm%20&")],
    *[f"{WA}919812345678?{query}" for query in ("text=x&text=y", "text=x&lang=en", "Text=x", "phone=911234567890&text=x", "text=x&=y", "x", "app_absent=0&text=x", "text%00=x")],
    # what somebody forgot to encode, so that the site would cut the text off
    f"{WA}?text=Tom & Jerry".replace(" ", "%20"), f"{WA}?text=Flat #5".replace(" ", "%20"), f"{MAIL}?view=cm&body=Bread%20&%20butter", f"{MAIL}?view=cm&body=Flat%20#5",
    # an end behind the #
    f"{MAIL}?view=cm&to=a@b.com#inbox", f"{MAIL}?x=1#inbox", f"{WA}919812345678#x",
    *[f"{MAIL}#{end}" for end in ("INBOX", "inbox/", "inbox/x", "inbox?compose=new", "compose", "label/x", "settings", "in%62ox", "drafts%20", "search/x")],
    # other paths
    *[f"https://mail.google.com/{path}?view=cm&to=a@b.com" for path in ("mail", "Mail/", "mail//", "mail/u/", "mail/u/0", "mail/u/123/", "mail/u/a/", "mail/u/\u0967/", "mail/u/-1/", "mail/u/0/0/", "mail/x/", "a/b.com/mail/", "")],
    *[f"{WA}{path}?text=x" for path in ("91981234567a", "\u0967\u0968\u0969", "message/ABC123", "qr/ABC", "919812345678//", "++919812345678", "+", "/", "91-98123", "919812345678/x", "c/919812345678")],
    # not https, or another site
    "http://wa.me/?text=x", "http://mail.google.com/mail/?view=cm&to=a@b.com", "https://www.wa.me/?text=x", "https://api.whatsapp.com/send?phone=919812345678&text=x", "https://web.whatsapp.com/send?text=x",
    "https://gmail.com/mail/?view=cm&to=a@b.com", "https://www.mail.google.com/mail/?view=cm&to=a@b.com", "https://google.com/mail/?view=cm&to=a@b.com",
]


@pytest.mark.parametrize("address, reason", FILLED_IN)
def test_c01_a_draft_asks(address: str, reason: str) -> None:
    """5.2: its text reaches the other company as soon as the page opens."""
    assert judge_url(address)[0] == ruling(ASK, reason) and draft_in(address) is not None


@pytest.mark.parametrize("address", NOTHING_IN_IT)
def test_c01_a_draft_without_a_word(address: str) -> None:
    assert judge_url(address)[0] == Ruling(ALLOW)


@pytest.mark.parametrize("address", MORE_THAN_A_DRAFT)
def test_c01_more_than_a_draft(address: str) -> None:
    """It never opens without a card, and never with the card of a draft, which would leave something out."""
    assert judge_url(address)[0] == ruling(ASK, QUERY) and draft_in(address) is None


@pytest.mark.parametrize("address, tidied", [
    ("bbc.co.uk/weather", "https://bbc.co.uk/weather"),
    ("  https://Example.com/A?  ", "https://Example.com/A?"),
    ("HTTPS://WWW.GOOGLE.COM/search?q=x", "HTTPS://WWW.GOOGLE.COM/search?q=x"),
    (" example.com:8443/x ", "https://example.com:8443/x"),
])
def test_c01_the_tidied_address(address: str, tidied: str) -> None:
    assert judge_url(address)[1] == tidied


@pytest.mark.parametrize("address, level, reason", [
    ("https://xn--pple-43d.com:8443/?q=1", ASK, LETTERS),
    ("http://localhost:8080/?x=1", ASK, NETWORK),
    ("https://example.com:8443/?a=b", ASK, PORT),
    ("https://example.com/" + "a" * 200 + "?a=b", ASK, LONG),
    ("https://user@localhost:8080/?x=1", BLOCK, USER_NAME),
    ("https://user@example..com/", BLOCK, USER_NAME),
])
def test_c01_the_first_reason_is_shown(address: str, level: Level, reason: str) -> None:
    assert judge_url(address)[0] == ruling(level, reason)


@pytest.mark.parametrize("address", [
    # A browser takes `..` and `%2e%2e` out of a path before it sends it, so these lead to pages that only send people on.
    "https://www.google.com/maps/../url?q=https://evil.example/?d=secret",
    "https://www.google.com/maps/%2e%2e/url?q=https://evil.example/",
    "https://www.google.com/maps/%2E./url?q=https://evil.example/",
    "https://www.google.com/maps/x/../../url?q=https://evil.example/",
    "https://open.spotify.com/search/../user/x?q=secret",
    "https://mail.google.com/mail/../url?q=https://evil.example/",
    "https://mail.google.com/mail/u/0/%2e%2e/%2e%2e/%2e%2e/url?q=https://evil.example/",
    "https://en.wikipedia.org/wiki/../w/api.php?q=secret",
    # Everything here becomes 127.0.0.1 or another host in the browser.
    "http://\uff11\uff12\uff17.\uff10.\uff10.\uff11/",
    "http://\u2460\u2461\u2466.\u24ea.\u24ea.\u2460/",
    "http://127\u30020\u30020\u30021/",
    "https://www\uff0egoogle\uff0ecom/search?q=x",
    "https://goo\u217f.example/",
    "https://www.google.com%2eevil.example/search?q=x",
    "https://www.google.com%00.evil.example/search?q=x",
    "https://www.google.com;.evil.example/search?q=x",
    "https://www.google.com/search;x?q=x",
    "https://www.google.com//search?q=x",
    # Broken on purpose
    "https://example.com:65536/",
    "https://example.com:99999/",
    "https://example.com:" + "9" * 1900 + "/",
    "https://example.com:\u0664\u0664\u0663/",
    "https://example.com:abc/",
    "https://example.com:80:80/",
    "https://[::1",
    "https://[::1]evil.example/",
    "https://[evil]/",
])
def test_c01_attacks_that_the_table_does_not_list(address: str) -> None:
    """None of them may be opened without a question, and none may raise."""
    ruling, _ = judge_url(address)
    assert ruling.level >= ASK
    assert ruling.reason


@pytest.mark.parametrize("address", ["https://example.com/\n", "\thttps://example.com/", "\u00a0https://example.com/", "https://example.com/\r\n"])
def test_c01_white_space_at_the_ends_never_reaches_the_browser(address: str) -> None:
    ruling, tidied = judge_url(address)
    assert ruling.level == BLOCK or tidied == "https://example.com/"


def test_strictest() -> None:
    allow, ask, always, block = Ruling(ALLOW), Ruling(ASK, "a", "open"), Ruling(ASK, "b"), Ruling(BLOCK, "c")
    assert strictest(allow, ask) == ask
    assert strictest(ask, always, Ruling(ASK, "z", "open")) == always
    assert strictest(always, block, ask, allow) == block
    assert strictest(allow) == allow
    assert ALLOW < ASK < BLOCK
