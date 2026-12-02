"""Web searches and the weather."""

from __future__ import annotations

import logging
import re
import urllib.parse
import urllib.request

from voxpilot.commands.base import Context, Registry
from voxpilot.platform_utils import open_target

log = logging.getLogger(__name__)


def _q(text: str) -> str:
    return urllib.parse.quote_plus(text.strip())


def search_google(ctx: Context, query: str) -> str:  # noqa: ARG001
    open_target(f"https://www.google.com/search?q={_q(query)}")
    return f"Searching for {query}."


def search_youtube(ctx: Context, query: str) -> str:  # noqa: ARG001
    open_target(f"https://www.youtube.com/results?search_query={_q(query)}")
    return f"Searching YouTube for {query}."


def search_wikipedia(ctx: Context, query: str) -> str:  # noqa: ARG001
    open_target(f"https://en.wikipedia.org/wiki/Special:Search?search={_q(query)}")
    return f"Looking up {query} on Wikipedia."


def search_maps(ctx: Context, query: str) -> str:  # noqa: ARG001
    open_target(f"https://www.google.com/maps/search/{_q(query)}")
    return f"Showing {query} on the map."


def _speak_temperature(text: str) -> str:
    def repl(m: re.Match) -> str:
        value = int(m.group(1))
        unit = "Celsius" if m.group(2) == "C" else "Fahrenheit"
        return f"{value} degrees {unit}"
    return re.sub(r"([+-]?\d+)\s*°\s*([CF])", repl, text)


def weather(ctx: Context, city: str | None = None) -> str:
    city = (city or ctx.config.get("weather.city") or "").strip()
    location = urllib.parse.quote(city) if city else ""
    url = f"https://wttr.in/{location}?format=%C,+%t,+feels+like+%f&m"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "curl/8 VoxPilot"})
        with urllib.request.urlopen(req, timeout=8) as resp:
            text = resp.read(500).decode("utf-8", errors="replace").strip()
    except Exception as exc:  # noqa: BLE001
        log.info("Weather request failed: %s", exc)
        return "I couldn't get the weather right now. Are you connected to the internet?"
    if not text or "unknown location" in text.lower() or "<" in text or len(text) > 200:
        return f"I couldn't find the weather for {city}." if city else "I couldn't get the weather."
    where = f" in {city}" if city else ""
    return f"The weather{where} is {_speak_temperature(text).lower()}."


def register(reg: Registry) -> None:
    reg.add("youtube", [
        r"(?:play|search(?: for)?|find|look up|watch|show me) (?P<query>.+?) on youtube",
        r"(?:search )?youtube (?:for )?(?P<query2>.+)",
        r"(?:search|look) (?:on )?youtube (?:for )?(?P<query3>.+)",
    ], "Search YouTube", ["play lofi music on youtube", "youtube python tutorial"], "Web")(search_youtube)
    reg.add("wikipedia", [
        r"(?:search |look up )?(?:on )?wikipedia (?:for )?(?P<query>.+)",
        r"(?:search(?: for)?|look up|find) (?P<query2>.+?) on wikipedia",
    ], "Search Wikipedia", ["wikipedia albert einstein"], "Web")(search_wikipedia)
    reg.add("maps", [
        r"(?:where is|show me|find|search for) (?P<query>.+?) on (?:the )?maps?",
        r"(?:show me )?(?:directions|the way|a map) to (?P<query2>.+)",
    ], "Search Google Maps", ["show me cairo on the map"], "Web")(search_maps)
    reg.add("weather", [
        r"(?:what is |how is |tell me |give me )?(?:the )?weather(?: like)?(?: today| now| outside)?"
        r"(?: (?:in|for|at) (?P<city>[a-z .\-]+?))?(?: today| now| like)?",
        r"what is it like outside",
        r"(?:is it|will it) (?:going to )?(?:be )?(?:rain|raining|cold|hot|sunny)(?: today| outside)?",
    ], "Current weather", ["what's the weather", "weather in cairo"], "Web")(weather)
    reg.add("google", [
        r"(?:search the web for|search google for|search online for|search for|search|"
        r"google|look up|find information about|look online for) (?P<query>.+)",
    ], "Search Google", ["search for best python books", "google the weather in paris"], "Web")(search_google)
