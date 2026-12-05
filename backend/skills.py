"""Built-in skills: fast, offline-first commands Jarvis answers without the AI brain.

Each skill is a function that takes the matched command and returns a Reply, or
None to let the next skill (or the AI brain) handle it.
"""

from __future__ import annotations

import ast
import datetime as dt
import operator
import os
import random
import re
import subprocess
import sys
from dataclasses import dataclass, field
from typing import Awaitable, Callable
from urllib.parse import quote_plus

import httpx

from . import memory, persona

HTTP_TIMEOUT = httpx.Timeout(8.0)
USER_AGENT = "JARVIS-assistant/2.0 (https://github.com/CodingKhiladi/J.A.R.V.I.S)"
MUSIC_DIR = os.environ.get("JARVIS_MUSIC_DIR", os.path.expanduser("~/Music"))
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".flac", ".ogg")


@dataclass
class Reply:
    """What Jarvis says, plus an optional action for the browser to perform."""

    text: str
    action: dict | None = None
    skill: str = "chat"
    extra: dict = field(default_factory=dict)
    # An action that only runs after the user confirms ("yes"); see main.handle
    pending: Callable[[], str] | None = field(default=None, repr=False)

    def to_dict(self) -> dict:
        data = {"reply": self.text, "action": self.action, "skill": self.skill, **self.extra}
        if self.pending is not None:
            data["confirm"] = True
        return data


SkillFn = Callable[[re.Match, str], Awaitable[Reply | None]]
_SKILLS: list[tuple[re.Pattern, SkillFn]] = []


_first = 0


def skill(pattern: str, first: bool = False):
    """Register a skill for commands matching `pattern` (case-insensitive).

    Skills are tried in registration order; `first=True` skills (device control)
    are tried before all the others, in the order they were registered.
    """

    def register(fn: SkillFn) -> SkillFn:
        global _first
        entry = (re.compile(pattern, re.IGNORECASE), fn)
        if first:
            _SKILLS.insert(_first, entry)
            _first += 1
        else:
            _SKILLS.append(entry)
        return fn

    return register


def normalize(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"^(hey |ok |okay )?jarvis[,!.]?\s*", "", text)
    text = re.sub(r"^(please |can you |could you |would you )+", "", text)
    return text.strip(" ?!.")


async def run_skills(text: str) -> Reply | None:
    query = normalize(text)
    if not query:
        return Reply("Yes, Boss?", skill="greeting")
    for pattern, fn in _SKILLS:
        match = pattern.search(query)
        if match:
            reply = await fn(match, query)
            if reply is not None:
                return reply
    return None


# --- Greetings and small talk -------------------------------------------------


def greeting_for(hour: int) -> str:
    if hour < 12:
        return "Good morning"
    if hour < 18:
        return "Good afternoon"
    return "Good evening"


@skill(r"^(hi|hello|hey|yo|good (morning|afternoon|evening))\b")
async def greet(_m, _q):
    return Reply(f"{greeting_for(dt.datetime.now().hour)}, Boss. How can I help?", skill="greeting")


@skill(r"^(help|what can you do|commands|what are your (skills|commands))")
async def help_(_m, _q):
    return Reply(
        "I can open and close apps, change the volume and brightness, control music, "
        "take screenshots, check the battery and system, and lock, sleep or shut down the "
        "computer. I also tell the time and date, check the weather, do maths, set timers, "
        "keep notes, open websites, search Wikipedia and tell jokes. With a local AI model "
        "or an Anthropic API key I can answer almost anything else.",
        skill="help",
    )


@skill(r"\b(thank you|thanks)\b")
async def thanks(_m, _q):
    return Reply(random.choice(["Anytime, Boss.", "Always a pleasure.", "Happy to help."]), skill="greeting")


# --- Time and date ------------------------------------------------------------


@skill(r"\b(what('s| is) the time|time is it|current time|tell me the time)\b|^time$")
async def time_(_m, _q):
    now = dt.datetime.now()
    return Reply(f"It's {now.strftime('%I:%M %p').lstrip('0')}.", skill="time")


@skill(r"\b(what('s| is) (the |today's )?date|what day is (it|today)|today's date)\b")
async def date_(_m, _q):
    now = dt.datetime.now()
    return Reply(f"Today is {now.strftime('%A')}, {now.day} {now.strftime('%B %Y')}.", skill="date")


# --- Maths --------------------------------------------------------------------

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
_WORDS = [
    (r"\bmultiplied by\b|\btimes\b|\bx\b|×", "*"),
    (r"\bdivided by\b|÷", "/"),
    (r"\bplus\b", "+"),
    (r"\bminus\b", "-"),
    (r"\bto the power of\b|\braised to\b", "**"),
    (r"\bmod(ulo)?\b", "%"),
    (r"\bsquared\b", "**2"),
    (r"\bcubed\b", "**3"),
]


def safe_eval(expression: str) -> float:
    """Evaluate arithmetic only: numbers and + - * / // % **. Raises ValueError otherwise."""
    expr = expression.lower()
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s*of\b", r" (\1/100) * ", expr)
    for pattern, symbol in _WORDS:
        expr = re.sub(pattern, f" {symbol} ", expr)
    expr = expr.replace(",", "")
    if not re.fullmatch(r"[\d\s.+\-*/%()]+", expr) or not re.search(r"\d", expr):
        raise ValueError("not arithmetic")
    tree = ast.parse(expr.strip(), mode="eval")

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("exponent too large")
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        raise ValueError("unsupported expression")

    return ev(tree)


def format_number(value: float) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, float):
        return f"{value:,.6g}"
    return f"{value:,}"


@skill(r"^(?:calculate|compute|what(?:'s| is)|how much is|solve)\s+(.+)$")
async def calculate(m, _q):
    try:
        result = safe_eval(m.group(1))
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError):
        return None  # not maths: let another skill or the brain answer
    return Reply(f"That's {format_number(result)}.", skill="math")


# --- Weather (Open-Meteo, no API key) -----------------------------------------

WEATHER_CODES = {
    0: "clear skies", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "freezing fog", 51: "light drizzle", 53: "drizzle", 55: "heavy drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow",
    75: "heavy snow", 80: "rain showers", 81: "heavy showers", 82: "violent showers",
    95: "thunderstorms", 96: "thunderstorms with hail", 99: "severe thunderstorms",
}


@skill(r"\b(?:weather|temperature|forecast)\b(?:.*?\b(?:in|at|for)\s+(?P<place>[a-z .'-]+))?")
async def weather(m, _q):
    place = (m.group("place") or os.environ.get("JARVIS_CITY", "")).strip()
    if not place:
        return Reply("Which city, Boss? Try \"weather in Mumbai\", or set JARVIS_CITY.", skill="weather")
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        try:
            geo = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": place, "count": 1},
            )
            results = geo.json().get("results")
            if not results:
                return Reply(f"I couldn't find a place called {place}.", skill="weather")
            loc = results[0]
            fc = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": loc["latitude"],
                    "longitude": loc["longitude"],
                    "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                    "daily": "temperature_2m_max,temperature_2m_min",
                    "timezone": "auto",
                    "forecast_days": 1,
                },
            )
            data = fc.json()
        except (httpx.HTTPError, ValueError):
            return Reply("I can't reach the weather service right now.", skill="weather")
    cur, daily = data["current"], data["daily"]
    sky = WEATHER_CODES.get(cur["weather_code"], "mixed conditions")
    text = (
        f"In {loc['name']} it's {round(cur['temperature_2m'])}°C with {sky}, "
        f"feels like {round(cur['apparent_temperature'])}°C. "
        f"Today's high is {round(daily['temperature_2m_max'][0])}° and low "
        f"{round(daily['temperature_2m_min'][0])}°."
    )
    card = {
        "place": f"{loc['name']}, {loc.get('country', '')}".strip(", "),
        "temp": round(cur["temperature_2m"]),
        "sky": sky,
        "high": round(daily["temperature_2m_max"][0]),
        "low": round(daily["temperature_2m_min"][0]),
        "wind": round(cur["wind_speed_10m"]),
    }
    return Reply(text, skill="weather", extra={"card": {"type": "weather", **card}})


# --- Wikipedia ----------------------------------------------------------------


async def wikipedia_summary(topic: str) -> Reply:
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as client:
        try:
            search = await client.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "opensearch", "search": topic, "limit": 1, "format": "json"},
            )
            titles = search.json()[1]
            if not titles:
                return Reply(f"Wikipedia has nothing on {topic}.", skill="wikipedia")
            page = await client.get(
                "https://en.wikipedia.org/api/rest_v1/page/summary/" + quote_plus(titles[0].replace(" ", "_"))
            )
            data = page.json()
        except (httpx.HTTPError, ValueError, IndexError):
            return Reply("I can't reach Wikipedia right now.", skill="wikipedia")
    extract = data.get("extract", "")
    sentences = re.split(r"(?<=[.!?])\s+", extract)
    text = " ".join(sentences[:2]) or f"I found {titles[0]} but it has no summary."
    card = {
        "type": "wiki",
        "title": data.get("title", titles[0]),
        "url": data.get("content_urls", {}).get("desktop", {}).get("page"),
        "image": data.get("thumbnail", {}).get("source"),
    }
    return Reply(text, skill="wikipedia", extra={"card": card})


@skill(r"^(?:search )?wikipedia (?:for |about )?(.+)$|^(.+?) on wikipedia$")
async def wikipedia(m, _q):
    return await wikipedia_summary(m.group(1) or m.group(2))


# --- Web ----------------------------------------------------------------------

SITES = {
    "youtube": "https://youtube.com",
    "google": "https://google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "linkedin": "https://linkedin.com",
    "instagram": "https://instagram.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "spotify": "https://open.spotify.com",
    "netflix": "https://netflix.com",
    "whatsapp": "https://web.whatsapp.com",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
    "stack overflow": "https://stackoverflow.com",
    "stackoverflow": "https://stackoverflow.com",
    "maps": "https://maps.google.com",
    "amazon": "https://amazon.in",
}


@skill(r"^(?:play|search youtube for|youtube) (.+?)(?: on youtube)?$")
async def youtube(m, q):
    if not ("youtube" in q or q.startswith("play")) or q.strip() in ("play music", "play some music", "play a song"):
        return None
    term = m.group(1).removesuffix(" on youtube")
    return Reply(
        f"Searching YouTube for {term}.",
        action={"type": "open_url", "url": f"https://www.youtube.com/results?search_query={quote_plus(term)}"},
        skill="web",
    )


@skill(r"^(?:search|google|search google|look up)(?: for)? (.+)$")
async def google(m, _q):
    term = m.group(1)
    return Reply(
        f"Here's what Google has on {term}.",
        action={"type": "open_url", "url": f"https://www.google.com/search?q={quote_plus(term)}"},
        skill="web",
    )


@skill(r"^(?:open|launch|go to) (.+)$")
async def open_site(m, _q):
    target = m.group(1).strip()
    url = SITES.get(target)
    if not url and re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?", target):
        url = "https://" + target
    if not url:
        return None
    return Reply(f"Opening {target}.", action={"type": "open_url", "url": url}, skill="web")


# --- Timers -------------------------------------------------------------------

_UNITS = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600}


@skill(r"\b(?:set )?(?:a )?timer (?:for )?(\d+(?:\.\d+)?) ?(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b|"
       r"\bremind me in (\d+(?:\.\d+)?) ?(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b")
async def timer(m, _q):
    amount = float(m.group(1) or m.group(3))
    unit = (m.group(2) or m.group(4)).rstrip("s")
    seconds = int(amount * _UNITS[unit])
    if not 0 < seconds <= 24 * 3600:
        return Reply("Timers can run from one second up to 24 hours.", skill="timer")
    label = f"{format_number(amount)} {unit}{'' if amount == 1 else 's'}"
    return Reply(f"Timer set for {label}.", action={"type": "timer", "seconds": seconds, "label": label}, skill="timer")


# --- Notes --------------------------------------------------------------------


@skill(r"^(?:remember|note|take a note|make a note)(?: that| to)?[: ]+(.+)$")
async def add_note(m, _q):
    memory.add_note(m.group(1))
    return Reply("Noted, Boss.", skill="notes")


@skill(r"\b(clear|delete|erase) (all )?(my )?notes\b")
async def clear_notes(_m, _q):
    count = memory.clear_notes()
    return Reply(f"Cleared {count} note{'s' if count != 1 else ''}.", skill="notes")


@skill(r"\b(what are my notes|read (me )?my notes|show (me )?my notes|list notes|my notes)\b")
async def list_notes(_m, _q):
    notes = memory.list_notes()
    if not notes:
        return Reply("You don't have any notes yet.", skill="notes")
    spoken = "; ".join(n["text"] for n in notes[-5:])
    return Reply(f"You have {len(notes)} note{'s' if len(notes) != 1 else ''}. {spoken}.", skill="notes",
                 extra={"card": {"type": "notes", "notes": notes}})


# --- Music (plays on the computer running the backend) --------------------------


def open_file(path: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


@skill(r"^play (some )?(music|a song|songs)$")
async def play_music(_m, _q):
    if not os.path.isdir(MUSIC_DIR):
        return Reply("I couldn't find your music folder. Set JARVIS_MUSIC_DIR.", skill="music")
    songs = [f for f in os.listdir(MUSIC_DIR) if f.lower().endswith(AUDIO_EXTS)]
    if not songs:
        return Reply("Your music folder has no songs in it.", skill="music")
    song = random.choice(songs)
    open_file(os.path.join(MUSIC_DIR, song))
    return Reply(f"Playing {os.path.splitext(song)[0]}.", skill="music")


# --- Jokes --------------------------------------------------------------------

JOKES = [
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "I would tell you a UDP joke, but you might not get it.",
    "There are 10 kinds of people: those who understand binary and those who don't.",
    "A SQL query walks into a bar, goes up to two tables and asks: can I join you?",
    "Why did the developer go broke? He used up all his cache.",
    "I told my computer I needed a break. It said: no problem, I'll go to sleep.",
]


@skill(r"\b(tell me a joke|a joke|make me laugh|something funny)\b")
async def joke(_m, _q):
    return Reply(random.choice(JOKES), skill="joke")


# --- Stop ---------------------------------------------------------------------

@skill(r"^(stop|stop talking|quiet|be quiet|shut up|enough|never ?mind|cancel|that'?s all|nothing)$")
async def stop_talking(_m, _q):
    return Reply("Okay.", skill="stop")


# --- What Jarvis knows about you ---------------------------------------------

@skill(r"\bwhat (?:do|else do) you (?:know|remember) about me\b")
async def about_me(_m, _q):
    known = persona.facts()
    if not known:
        return Reply("Honestly? Not much yet. Tell me about yourself.", skill="profile")
    return Reply("Here's what I know: " + "; ".join(known[-8:]) + ".", skill="profile",
                 extra={"card": {"type": "notes", "notes": [{"text": f} for f in known]}})


@skill(r"\bforget (?:everything|all) (?:about me|you know)\b")
async def forget_me(_m, _q):
    count = persona.forget()
    return Reply(f"Done. I forgot {count} thing{'s' if count != 1 else ''} about you. Fresh start.",
                 skill="profile")
