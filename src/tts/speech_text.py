"""Prepares text so a speech engine reads it naturally.

Labels are full of short forms that voices read badly: "12g" can come out as
"twelve gee", "1/2" as a fraction of a year, and "INGREDIENTS" may be spelled out.
"""
import re

MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December",
)
MAX_CHUNK_CHARACTERS_DEFAULT = 180
MIN_CAPITAL_WORD_TO_LOWER = 5  # shorter all-capital words may be acronyms (MSG, UHT)

UNIT_WORDS = (
    (r"kcal", "kilocalories"),
    (r"kj", "kilojoules"),
    (r"mg", "milligrams"),
    (r"mcg|µg", "micrograms"),
    (r"kg", "kilograms"),
    (r"ml", "millilitres"),
    (r"g", "grams"),
)
FRACTION_WORDS = {"1/2": "half", "1/3": "a third", "2/3": "two thirds", "1/4": "a quarter",
                  "3/4": "three quarters"}
SYMBOL_WORDS = {"&": " and ", "%": " percent", "+": " plus ", "℮": " "}


def _month_year(match: re.Match) -> str:
    return f"{MONTH_NAMES[int(match.group(1)) - 1]} {match.group(2)}"


def prepare_for_speech(text: str) -> str:
    """Return text with units, fractions, dates and symbols written as words."""
    for fraction, words in FRACTION_WORDS.items():
        text = re.sub(rf"(?<![\d/]){re.escape(fraction)}(?![\d/])", words, text)
    text = re.sub(r"(?<![\d/])\b(0?[1-9]|1[0-2])/(\d{4})\b", _month_year, text)  # 12/2027 -> December 2027
    for unit, words in UNIT_WORDS:
        text = re.sub(rf"(\d)\s?(?:{unit})\b", rf"\1 {words}", text, flags=re.IGNORECASE)
    text = re.sub(r"\bE\s?-?(\d{3,4})", r"E \1", text)  # E330 -> "E 330"
    for symbol, words in SYMBOL_WORDS.items():
        text = text.replace(symbol, words)
    text = re.sub(r"[•·●*|_#]+", " ", text)
    text = re.sub(
        rf"\b[A-Z]{{{MIN_CAPITAL_WORD_TO_LOWER},}}\b", lambda match: match.group(0).lower(), text
    )
    return re.sub(r"[ \t]+", " ", text).strip()


def split_into_chunks(text: str, max_length: int = MAX_CHUNK_CHARACTERS_DEFAULT) -> list[str]:
    """Split text into short speakable pieces so progress, pause and stop stay responsive."""
    chunks: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        sentence = sentence.strip()
        while len(sentence) > max_length:
            cut = sentence.rfind(",", 0, max_length)
            if cut <= 0:
                cut = sentence.rfind(" ", 0, max_length)
            if cut <= 0:
                cut = max_length
            chunks.append(sentence[:cut].strip(" ,"))
            sentence = sentence[cut:].lstrip(" ,")
        chunks.append(sentence)
    return [chunk for chunk in chunks if re.search(r"\w", chunk)]
