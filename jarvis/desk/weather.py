"""The weather of one place, from Open-Meteo. It needs no account."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from jarvis.desk.web import WebProblem, fetch

FORECAST = "https://api.open-meteo.com/v1/forecast"
PLACES = "https://geocoding-api.open-meteo.com/v1/search"
DAYS = 8
MOST_CITIES = 6
NOW = (
    "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,is_day,pressure_msl,"
    "wind_speed_10m,wind_direction_10m,visibility"
)
EACH_DAY = (
    "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset,precipitation_probability_max,uv_index_max"
)

# The numbers of the World Meteorological Organization: which picture, and in words
SKIES = {
    0: ("clear", "Clear"),
    1: ("clear", "Mostly clear"),
    2: ("partly", "Partly cloudy"),
    3: ("cloud", "Overcast"),
    45: ("fog", "Fog"),
    48: ("fog", "Freezing fog"),
    51: ("drizzle", "Light drizzle"),
    53: ("drizzle", "Drizzle"),
    55: ("drizzle", "Heavy drizzle"),
    56: ("drizzle", "Freezing drizzle"),
    57: ("drizzle", "Freezing drizzle"),
    61: ("rain", "Light rain"),
    63: ("rain", "Rain"),
    65: ("rain", "Heavy rain"),
    66: ("rain", "Freezing rain"),
    67: ("rain", "Freezing rain"),
    71: ("snow", "Light snow"),
    73: ("snow", "Snow"),
    75: ("snow", "Heavy snow"),
    77: ("snow", "Snow grains"),
    80: ("rain", "Light showers"),
    81: ("rain", "Showers"),
    82: ("rain", "Heavy showers"),
    85: ("snow", "Snow showers"),
    86: ("snow", "Heavy snow showers"),
    95: ("storm", "Thunderstorm"),
    96: ("storm", "Storm with hail"),
    99: ("storm", "Storm with hail"),
}
UNKNOWN = ("cloud", "Unknown")
WINDS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

# What people still call them. The service knows only today's names, and offers villages elsewhere instead.
CALLED = {
    "allahabad": "Prayagraj",
    "banaras": "Varanasi",
    "bangalore": "Bengaluru",
    "belgaum": "Belagavi",
    "benares": "Varanasi",
    "bombay": "Mumbai",
    "calcutta": "Kolkata",
    "calicut": "Kozhikode",
    "cochin": "Kochi",
    "goa": "Panjim",
    "gulbarga": "Kalaburagi",
    "gurgaon": "Gurugram",
    "hubli": "Hubballi",
    "madras": "Chennai",
    "mangalore": "Mangaluru",
    "mysore": "Mysuru",
    "panaji": "Panjim",
    "pondicherry": "Puducherry",
    "tanjore": "Thanjavur",
    "trichy": "Tiruchirappalli",
    "trivandrum": "Thiruvananthapuram",
    "tuticorin": "Thoothukudi",
    "\u0917\u0941\u0921\u093c\u0917\u093e\u0902\u0935": "Gurugram",
    "\u092c\u0947\u0902\u0917\u0932\u0941\u0930\u0941": "Bengaluru",
    "\u092c\u0948\u0902\u0917\u0932\u094b\u0930": "Bengaluru",
    "\u092e\u0941\u0902\u092c\u0908": "Mumbai",
}

NEW_MOON = datetime(2000, 1, 6, 18, 14, tzinfo=UTC)
MONTH_OF_THE_MOON = 29.530588853
MOONS = (
    "New moon",
    "Waxing crescent",
    "First quarter",
    "Waxing gibbous",
    "Full moon",
    "Waning gibbous",
    "Last quarter",
    "Waning crescent",
)


@dataclass(frozen=True)
class City:
    name: str
    region: str
    latitude: float
    longitude: float


def find_cities(name: str) -> list[City]:
    """The best known one first. The country or the state may stand behind a comma."""
    typed, _, where = (part.strip() for part in name.partition(","))
    if typed.lower() in CALLED:
        name = f"{CALLED[typed.lower()]}, {where or 'India'}"
    language = "hi" if any("\u0900" <= letter <= "\u097f" for letter in name) else "en"
    answer = _ask(PLACES, {"name": name, "count": MOST_CITIES, "language": language, "format": "json"})
    try:
        return [_city_from(found) for found in answer.get("results") or []]
    except (KeyError, TypeError, ValueError) as strange:
        raise WebProblem("The list of cities can't be read.") from strange


def forecast(city: City) -> dict[str, Any]:
    answer = _ask(
        FORECAST,
        {
            "latitude": city.latitude,
            "longitude": city.longitude,
            "timezone": "auto",
            "forecast_days": DAYS,
            "current": NOW,
            "daily": EACH_DAY,
        },
    )
    try:
        return _put_together(city, answer)
    except (KeyError, IndexError, TypeError, ValueError) as strange:
        raise WebProblem("The weather report can't be read.") from strange


def in_words(report: dict[str, Any]) -> str:
    """What the window shows, for Claude."""
    now = [
        f"{report['temperature']} degrees Celsius, feels like {report['feels']}",
        report["words"].lower(),
        f"humidity {report['humidity']} percent",
        f"wind {report['wind']} km/h from {report['wind_from']}",
        f"pressure {report['pressure']} hPa",
    ]
    if report["sight"] is not None:
        now.append(f"visibility {report['sight']} km")
    lines = [
        f"Weather in {_place(report['city'], report['region'])}, as of {report['as_of']} there",
        f"Now: {', '.join(now)}",
        f"Sunrise {report['sunrise']}, sunset {report['sunset']}, highest UV index {report['uv']}, {report['moon_words'].lower()}",
    ]
    for day in report["days"]:
        chance = "" if day["rain_chance"] is None else f", {day['rain_chance']} percent chance of rain"
        lines.append(f"{day['name']} ({day['date']}): {day['low']} to {day['high']} degrees, {day['words'].lower()}{chance}")
    return "\n".join(lines)


def moon_age(moment: datetime) -> float:
    """From 0 at new moon over 0.5 at full moon to 1."""
    return (moment - NEW_MOON).total_seconds() / 86_400 / MONTH_OF_THE_MOON % 1


def _place(name: str, region: str) -> str:
    return f"{name}, {region}" if region else name


def _ask(address: str, query: dict[str, str | int | float]) -> dict[str, Any]:
    try:
        answer = json.loads(fetch(address, query))
    except ValueError as strange:
        raise WebProblem("The weather service gave a strange answer.") from strange
    if not isinstance(answer, dict):
        raise WebProblem("The weather service gave a strange answer.")
    return answer


def _city_from(found: dict[str, Any]) -> City:
    parts = [str(found[part]) for part in ("admin1", "country") if found.get(part)]
    # A place is all that goes out, so two digits are enough: that is about a kilometre.
    return City(str(found["name"]), ", ".join(parts), round(float(found["latitude"]), 2), round(float(found["longitude"]), 2))


def _put_together(city: City, answer: dict[str, Any]) -> dict[str, Any]:
    now, days = answer["current"], answer["daily"]
    sky, words = SKIES.get(now["weather_code"], UNKNOWN)
    age = moon_age(datetime.now(UTC))
    seen = now.get("visibility")
    return {
        "type": "weather",
        "city": city.name,
        "region": city.region,
        "as_of": now["time"][11:16],
        "temperature": round(now["temperature_2m"]),
        "feels": round(now["apparent_temperature"]),
        "humidity": round(now["relative_humidity_2m"]),
        "rain": now["precipitation"],
        "rain_chance": days["precipitation_probability_max"][0],
        "pressure": round(now["pressure_msl"]),
        "wind": round(now["wind_speed_10m"]),
        "wind_from": WINDS[round(now["wind_direction_10m"] / 45) % 8],
        "sight": None if seen is None else round(seen / 1000, 1),
        "is_day": bool(now["is_day"]),
        "sky": sky,
        "words": words,
        "sunrise": days["sunrise"][0][11:16],
        "sunset": days["sunset"][0][11:16],
        "uv": days["uv_index_max"][0],
        "moon": round(age, 3),
        "moon_words": MOONS[math.floor(age * 8 + 0.5) % 8],
        "days": [_day(days, n) for n in range(len(days["time"]))],
        "trouble": "",
    }


def _day(days: dict[str, Any], n: int) -> dict[str, Any]:
    day = date.fromisoformat(days["time"][n])
    sky, words = SKIES.get(days["weather_code"][n], UNKNOWN)
    return {
        "name": "Today" if n == 0 else "Tomorrow" if n == 1 else f"{day:%A}",
        "date": f"{day.day} {day:%b}",
        "high": round(days["temperature_2m_max"][n]),
        "low": round(days["temperature_2m_min"][n]),
        "sky": sky,
        "words": words,
        "rain_chance": days["precipitation_probability_max"][n],
    }
