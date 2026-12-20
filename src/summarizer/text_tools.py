"""Small text helpers shared by the summarizer modules."""
import re

KNOWN_ACRONYMS = {"MSG", "UHT", "DHA", "EPA", "HFCS", "BHA", "BHT", "TBHQ", "PGPR", "CMC", "HVP"}
SENTENCE_SPLIT_PATTERN = re.compile(r"(?<=[.!?])\s+")


def clean_text(raw_text: str) -> str:
    """Normalise OCR output: tidy spaces, drop empty lines, unify odd characters."""
    text = raw_text.replace("\r", "\n").replace("\u00a0", " ")
    text = text.replace("’", "'").replace("‘", "'").replace("–", "-").replace("—", "-")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def join_words(words: list[str]) -> str:
    """['milk', 'soy', 'wheat'] -> 'milk, soy and wheat'."""
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def split_sentences(text: str) -> list[str]:
    return [sentence.strip() for sentence in SENTENCE_SPLIT_PATTERN.split(text) if sentence.strip()]


def tidy_capitals(name: str) -> str:
    """'COCOA BUTTER' -> 'Cocoa butter', but keep short acronyms such as 'MSG'."""
    if not name.isupper():
        return name
    tidied = [word if word in KNOWN_ACRONYMS else word.lower() for word in name.split()]
    tidied[0] = tidied[0][:1].upper() + tidied[0][1:]
    return " ".join(tidied)


def normalise_decimal(number_text: str) -> str:
    """'12,5' -> '12.5' (European labels use a decimal comma)."""
    return number_text.replace(",", ".")


def shorten(text: str, max_length: int) -> str:
    """Cut text at a word boundary so it is never longer than max_length."""
    text = text.strip()
    if len(text) <= max_length:
        return text
    cut = text.rfind(" ", 0, max_length)
    return text[: cut if cut > 0 else max_length].rstrip(" ,;:") + "..."
