"""Text helpers: normalising speech transcripts and parsing spoken numbers/durations."""

from __future__ import annotations

import re

_CONTRACTIONS = {
    "what's": "what is",
    "whats": "what is",
    "it's": "it is",
    "that's": "that is",
    "there's": "there is",
    "who's": "who is",
    "how's": "how is",
    "where's": "where is",
    "i'm": "i am",
    "you're": "you are",
    "i'd": "i would",
    "i'll": "i will",
    "can't": "cannot",
    "won't": "will not",
    "don't": "do not",
    "doesn't": "does not",
    "isn't": "is not",
    "let's": "let us",
    "today's": "todays",
}

_LEADING_FILLERS = (
    "would you please",
    "could you please",
    "can you please",
    "will you please",
    "i want you to",
    "i need you to",
    "would you",
    "could you",
    "can you",
    "will you",
    "please",
    "kindly",
    "okay",
    "ok",
    "hey",
    "so",
    "um",
    "uh",
    "and",
    "just",
)
_TRAILING_FILLERS = ("please", "for me", "right now", "thanks", "thank you")


def normalize(text: str) -> str:
    """Lower-case, expand contractions, strip punctuation and politeness fillers."""
    text = text.lower().replace("’", "'").strip()
    words = []
    for word in text.split():
        stripped = word.strip(",!?;:\"()[]")
        words.append(_CONTRACTIONS.get(stripped, stripped))
    text = " ".join(words)
    text = text.replace("'", "")
    # keep letters, digits, spaces and characters useful in URLs/numbers/maths
    text = re.sub(r"[^\w\s.%+\-*/:@]", " ", text)
    text = re.sub(r"(?<!\w)\.|\.(?!\w)", " ", text)  # sentence dots, keep "github.com"
    text = re.sub(r"\s+", " ", text).strip()

    changed = True
    while changed and text:
        changed = False
        for filler in _LEADING_FILLERS:
            if text == filler:
                return ""
            if text.startswith(filler + " "):
                text = text[len(filler) + 1 :]
                changed = True
        for filler in _TRAILING_FILLERS:
            if text.endswith(" " + filler):
                text = text[: -len(filler) - 1]
                changed = True
    return text.strip()


# ----------------------------------------------------------------------- numbers
_UNITS = {
    "zero": 0, "oh": 0, "no": 0, "one": 1, "a": 1, "an": 1, "two": 2, "three": 3,
    "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}
_TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
_DIGITS = {k: v for k, v in _UNITS.items() if v < 10 and k not in ("a", "an", "no")}


def words_to_number(text: str) -> float | None:
    """Convert "twenty five", "one hundred and five", "2.5", "two point five", "half" to a number.

    Returns None if the text is not a number.
    """
    text = text.strip().lower().replace("-", " ").replace(",", "")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    if text in ("half", "a half", "one half"):
        return 0.5
    if text in ("a quarter", "quarter", "one quarter"):
        return 0.25

    tokens = [t for t in text.split() if t != "and"]
    if not tokens:
        return None

    if "point" in tokens:
        idx = tokens.index("point")
        whole = words_to_number(" ".join(tokens[:idx])) if idx else 0.0
        decimals = tokens[idx + 1 :]
        if whole is None or not decimals or any(t not in _DIGITS for t in decimals):
            return None
        frac = "".join(str(_DIGITS[t]) for t in decimals)
        return float(f"{int(whole)}.{frac}")

    total = 0
    current = 0
    seen = False
    for token in tokens:
        if token.isdigit():
            current += int(token)
        elif token in _UNITS:
            current += _UNITS[token]
        elif token in _TENS:
            current += _TENS[token]
        elif token == "hundred":
            current = (current or 1) * 100
        elif token in _SCALES:
            total += (current or 1) * _SCALES[token]
            current = 0
        else:
            return None
        seen = True
    if not seen:
        return None
    return float(total + current)


def parse_int(text: str) -> int | None:
    value = words_to_number(text)
    return None if value is None else int(round(value))


_DURATION_UNITS = {
    "second": 1, "seconds": 1, "sec": 1, "secs": 1, "s": 1,
    "minute": 60, "minutes": 60, "min": 60, "mins": 60, "m": 60,
    "hour": 3600, "hours": 3600, "hr": 3600, "hrs": 3600, "h": 3600,
}


def parse_duration(text: str) -> int | None:
    """Parse "five minutes", "1 hour and 30 minutes", "half an hour", "90 seconds" to seconds."""
    text = normalize(text) if text else ""
    text = re.sub(r"(\d)([a-z])", r"\1 \2", text)  # "5min" -> "5 min"
    if not text:
        return None
    if re.fullmatch(r"(?:a |an )?half (?:an |a )?hour", text):
        return 1800
    if re.fullmatch(r"(?:a |an )?quarter (?:of )?(?:an |a )?hour", text):
        return 900

    total = 0.0
    number_words: list[str] = []
    found = False
    tokens = text.split()
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token in _DURATION_UNITS:
            extra = 0.0
            if number_words[-3:] == ["and", "a", "half"]:  # "one and a half hours"
                number_words = number_words[:-3]
                extra = 0.5
            if number_words:
                value = words_to_number(" ".join(number_words))
            else:
                value = 1.0
            if value is None:
                return None
            total += (value + extra) * _DURATION_UNITS[token]
            number_words = []
            found = True
        elif token == "and" and not number_words:
            pass
        elif token in ("for", "of"):
            pass
        else:
            number_words.append(token)
        i += 1
    if not found:
        return None
    seconds = int(round(total))
    return seconds if seconds > 0 else None


def humanize_duration(seconds: int) -> str:
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    parts = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if secs or not parts:
        parts.append(f"{secs} second{'s' if secs != 1 else ''}")
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def format_number(value: float) -> str:
    """Format a number for speech: 4.0 -> "4", 2.5 -> "2.5", 0.333333 -> "0.33"."""
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.2f}".rstrip("0").rstrip(".")
