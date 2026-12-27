"""What the desk tells the page (jarvis/desk/desk.py): an ordinary PC, one with the longest of everything, and one that has next to nothing."""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Any

Event = dict[str, Any]
GB = 1 << 30
SKIES = [("clear", "Clear"), ("rain", "Light rain"), ("cloud", "Overcast"), ("storm", "Storm with hail"), ("fog", "Fog"), ("snow", "Heavy snow showers"),
         ("partly", "Partly cloudy")]
# A picture of one pixel
ICON = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="


def gauges(**other: Any) -> Event:
    return {"type": "gauges", "cpu": 34, "cores": [12, 80, 33, 5, 41, 60, 22, 19], "ghz": 1.8, "memory": {"percent": 91, "used": 7.0, "total": 7.7},
            "swap": {"percent": 38, "used": 6.1, "total": 16.0}, "net": {"down": 1_250_000, "up": 84_000, "all_down": 4_350_000_000, "all_up": 390_000_000},
            "battery": {"percent": 82, "charging": True, "minutes": None}, "on_for": 316_000, "disk": {"read": 5_500_000, "write": 300_000},
            "address": "192.168.0.110", "card": "Wi-Fi", "programs": 312} | other


def usb(name: str, drive: str = "", free: int = 0, total: int = 0) -> dict[str, Any]:
    return {"name": name, "kind": "drive" if drive else "device", "drive": drive, "free": free, "total": total}


def picture(**other: Any) -> Event:
    return {"type": "picture", "picture": ICON, "name": "Holiday", "number": 3, "count": 23, "kind": "own", "runs": False} | other


def weather(**other: Any) -> Event:
    today = datetime.now()
    days = []
    for n, (sky, words) in enumerate(SKIES):
        day = today + timedelta(days=n)
        days.append({"name": "Today" if n == 0 else "Tomorrow" if n == 1 else f"{day:%A}", "date": f"{day.day} {day:%b}", "high": 21 + n, "low": 9 - n, "sky": sky,
                     "words": words, "rain_chance": 12 * n})
    return {"type": "weather", "city": "New Delhi", "region": "India", "as_of": "14:30", "temperature": 23, "feels": 24, "humidity": 66, "rain": 0.0,
            "rain_chance": 2, "pressure": 1014, "wind": 9, "wind_from": "SE", "sight": 7.0, "is_day": True, "sky": "partly", "words": "Partly cloudy",
            "sunrise": "07:12", "sunset": "17:31", "uv": 3.55, "moon": 0.58, "moon_words": "Waning gibbous", "days": days, "trouble": ""} | other


def reminder(number: int, text: str, minutes: int, repeat: str = "none") -> dict[str, str]:
    due = datetime.now().replace(second=0, microsecond=0) + timedelta(minutes=minutes)
    return {"id": f"r{number}", "text": text, "due": due.isoformat(timespec="seconds"), "repeat": repeat}


def headlines(count: int, title: str, source: str) -> list[dict[str, Any]]:
    now = round(time.time())
    return [{"title": title, "source": source, "url": f"https://news.example/{n}", "at": now - 1500 * (n + 1)} for n in range(count)]


def usual() -> list[Event]:
    return [
        gauges(),
        {"type": "desk", "links": [{"name": name, "url": f"https://{name.lower()}.example/"} for name in ("Gmail", "WhatsApp", "YouTube", "Meet", "Calendar", "Instagram")],
         "favourites": [{"id": f"app{n}", "name": name} for n, name in enumerate(("Google Chrome", "Visual Studio Code", "File Explorer", "Notepad", "Calculator"))],
         "topic": "top", "language": "en", "has_apps": True},
        {"type": "icon", "id": "app0", "picture": ICON},
        {"type": "disks", "items": [{"drive": "C:", "name": "Local Disk", "removable": False, "free": 336 * GB, "total": 475 * GB},
                                    {"drive": "D:", "name": "ESD-USB", "removable": True, "free": 13 * GB, "total": 32 * GB}]},
        {"type": "usb", "items": [usb("ESD-USB", "D:", 13 * GB, 32 * GB), usb("USB Optical Mouse"), usb("Integrated Camera")]}, picture(),
        {"type": "notes", "text": "Buy bread."},
        {"type": "bin", "items": 3, "bytes": 4_500_000}, {"type": "sound", "volume": 65, "muted": False}, {"type": "brightness", "percent": 40},
        {"type": "playing", "title": "Clair de lune", "artist": "Claude Debussy", "app": "Spotify", "on": True, "at": 61, "length": 303},
        weather(),
        {"type": "news", "topic": "top", "language": "en", "as_of": round(time.time()), "items": headlines(20, "A new bridge opens in the north", "The Example Times")},
        {"type": "reminders", "items": [reminder(1, "Call the dentist", 90), reminder(2, "Water the plants", 2 * 1440, "weekly")], "past": [reminder(3, "Tea", -10)]},
    ]


def full() -> list[Event]:
    """The longest names and the largest numbers that can come."""
    wide = "W" * 40
    long = "This headline goes on for a very long time because some newspapers put the whole story and its extraordinary consequences into one single line of text"
    return [
        gauges(cpu=100, cores=[100] * 16, ghz=5.8, memory={"percent": 100, "used": 127.9, "total": 128.0}, swap={"percent": 100, "used": 128.0, "total": 128.0},
               net={"down": 987_654_321, "up": 987_654_321, "all_down": 98_765_432_109_876, "all_up": 98_765_432_109_876},
               battery={"percent": 100, "charging": False, "minutes": 1439}, on_for=99 * 86400 + 23 * 3600, disk={"read": 7_400_000_000, "write": 6_900_000_000},
               address="192.168.100.200", card=wide, programs=1234),
        {"type": "usb", "items": [usb(wide, "F:", 9999 * GB, 10000 * GB), *[usb(f"{wide} {n}") for n in range(11)]]}, picture(name=long, number=2999, count=3000, runs=True),
        {"type": "notes", "text": f"{long}\n{wide}{wide}\n" * 20},
        {"type": "desk", "links": [{"name": wide[:24], "url": f"https://{n}.example/" + "a" * 150} for n in range(8)],
         "favourites": [{"id": f"app{n}", "name": f"{wide} {n}"} for n in range(7)], "topic": "business", "language": "en", "has_apps": True},
        {"type": "disks", "items": [{"drive": f"{letter}:", "name": wide[:32], "removable": letter == "F", "free": 9999 * GB, "total": 10000 * GB} for letter in "CDEF"]},
        {"type": "bin", "items": 123_456, "bytes": 987_654_321_000}, {"type": "sound", "volume": 100, "muted": True}, {"type": "brightness", "percent": 100},
        {"type": "playing", "title": f"{long} {long}", "artist": long, "app": wide, "on": True, "at": 359_999, "length": 359_999},
        weather(city="Llanfairpwllgwyngyllgogerychwyrndrobwllllantysiliogogogoch", region="A very long region, United Kingdom of Great Britain", temperature=-48,
                feels=-61, humidity=100, rain=123.4, rain_chance=100, wind=128, wind_from="NW", sight=24.1, words="Heavy freezing drizzle and thunderstorm", uv=11.95,
                moon_words="Waning gibbous"),
        {"type": "news", "topic": "business", "language": "en", "as_of": round(time.time()), "items": headlines(30, long, "The Most Extraordinary Newspaper of the Northern Territories")},
        {"type": "reminders", "items": [reminder(n, f"{long} {long}"[:200], 60 * n + 1, "weekdays") for n in range(12)], "past": []},
    ]


def bare() -> list[Event]:
    """A PC without a battery, sound, brightness and internet, right after its first start."""
    return [
        gauges(battery=None, ghz=None, swap={"percent": 0, "used": 0.0, "total": 0.0}, net={"down": 0, "up": 0, "all_down": 0, "all_up": 0}, on_for=59,
               disk={"read": 0, "write": 0}, address="", card=""),
        {"type": "usb", "items": []}, picture(picture="", name="", number=0, count=0, kind="none"), {"type": "notes", "text": ""},
        {"type": "desk", "links": [], "favourites": [], "topic": "top", "language": "en", "has_apps": False},
        {"type": "disks", "items": []}, {"type": "bin", "items": 0, "bytes": 0}, {"type": "sound", "volume": None, "muted": False},
        {"type": "brightness", "percent": None}, {"type": "playing", "title": "", "artist": "", "app": "", "on": False, "at": 0, "length": 0},
        {"type": "no_weather", "city": "New Delhi", "region": "India", "text": "The weather service can't be reached. Is the internet on?"},
        {"type": "no_news", "topic": "top", "language": "en", "text": "The news service can't be reached. Is the internet on?"},
        {"type": "reminders", "items": [], "past": []},
    ]


def apps(count: int = 60) -> Event:
    names = ["Calculator", "Google Chrome", "Notepad", "W" * 60, "Visual Studio Code", "Zoom Workplace"]
    return {"type": "apps", "items": [{"id": f"app{n}", "name": names[n % 6] if n < 6 else f"{names[n % 6]} {n}"} for n in range(count)]}


def programs() -> Event:
    return {"type": "programs", "items": [{"program": f"program{n}.exe", "name": "W" * 50 if n == 1 else f"Program {n}", "cpu": 100 if n == 0 else n,
                                           "memory": 99_900 // (n + 1) ** 3, "can_close": n % 2 == 0} for n in range(14)]}


def cities() -> Event:
    return {"type": "cities", "items": [{"name": name, "region": region} for name, region in
                                        [("Pune", "Maharashtra, India"), ("P" * 60, "A very long region, United Kingdom of Great Britain"), ("Pune", "Oecusse, Timor-Leste")]],
            "text": ""}
