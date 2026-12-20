"""Web scraping of Wikipedia with BeautifulSoup, for terms the built-in guide does not know.

Two kinds of page are scraped:

1. The "E number" article. It has tables with the columns Code | Name(s) | Purpose
   (or Colour) | Status. Scraping them once gives a map such as
   E1520 -> ("Propylene glycol", "humectant").
2. The article about one ingredient or additive. Its first real paragraph is turned
   into a short, plain explanation (two sentences at most).

Why Wikipedia and not Open Food Facts? Open Food Facts' robots.txt forbids robots
from its additive pages (/facets), so scraping them would break the site's rules.
Wikipedia allows normal article pages to be read by programs that identify themselves.

The parsers handle both the classic Wikipedia HTML (paragraphs directly inside
div.mw-parser-output) and the newer layout (paragraphs inside <section> elements).
"""
import logging
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote

from bs4 import BeautifulSoup, Tag

import config
from scraper.web_client import PoliteWebClient

logger = logging.getLogger(__name__)

SOURCE_NAME = "Wikipedia"
MIN_PARAGRAPH_LENGTH = 60
MIN_TABLE_CELLS = 2
E_CODE_CELL_PATTERN = re.compile(r"^E\s?(\d{3,4}[a-z]?)(?:\s?\(([ivx]+)\))?\b", re.IGNORECASE)
CITATION_PATTERN = re.compile(r"\[(?:\d+|[a-z]|note \d+|citation needed)\]", re.IGNORECASE)
PRONUNCIATION_PATTERN = re.compile(r"\s*\((?:[^()]*?(?:/[^/]+/|listen|pronounced|IPA)[^()]*?)\)")
SPACE_BEFORE_PUNCTUATION_PATTERN = re.compile(r"\s+([,.;:)])")
SENTENCE_END_PATTERN = re.compile(r"(?<=[a-z0-9)%][.!?])\s+(?=[A-Z])")
DISAMBIGUATION_WORDS = ("may refer to", "may also refer to", "can refer to")
SKIPPED_ANCESTOR_CLASSES = ("infobox", "hatnote", "navbox", "sidebar", "metadata", "mw-empty-elt",
                            "shortdescription", "thumb", "reflist", "toc")
SKIPPED_ANCESTOR_TAGS = ("table", "figure", "aside", "blockquote", "li")
NAME_SUFFIX_PATTERN = re.compile(r"\s*[(\[].*$")  # "Lecithins (Phospholipids)" -> "Lecithins"
ADJECTIVES_TO_DROP = (
    "dried", "powdered", "organic", "refined", "natural", "concentrated", "whole", "skimmed",
    "roasted", "toasted", "ground", "fresh", "pasteurised", "pasteurized", "dehydrated",
    "fortified", "enriched", "crushed", "sliced", "chopped", "frozen", "raw", "pure",
)


@dataclass(frozen=True)
class AdditiveInfo:
    code: str      # "E1520"
    name: str      # "Propylene glycol"
    purpose: str   # "humectant" (may be empty)


# ---------- parsing (pure functions: easy to test without the internet) ----------

def _cell_text(cell: Tag) -> str:
    for citation in cell.select("sup"):
        citation.decompose()
    return re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).strip()


def parse_e_number_tables(html: str) -> dict[str, AdditiveInfo]:
    """Scrape every 'Code | Name | Purpose' row of the Wikipedia E number article."""
    soup = BeautifulSoup(html, "html.parser")
    additives: dict[str, AdditiveInfo] = {}
    for table in soup.select("table.wikitable"):
        for row in table.find_all("tr"):
            cells = [_cell_text(cell) for cell in row.find_all(["td", "th"])]
            if len(cells) < MIN_TABLE_CELLS:
                continue
            code_match = E_CODE_CELL_PATTERN.match(cells[0])
            if not code_match:
                continue
            code = f"E{code_match.group(1).lower()}"
            name = NAME_SUFFIX_PATTERN.sub("", cells[1]).strip()
            purpose = cells[2] if len(cells) > MIN_TABLE_CELLS else ""
            if name and code not in additives:
                additives[code] = AdditiveInfo(code, name, purpose)
    return additives


def _is_inside_skipped_area(paragraph: Tag) -> bool:
    for ancestor in paragraph.parents:
        if ancestor.name in SKIPPED_ANCESTOR_TAGS:
            return True
        classes = " ".join(ancestor.get("class") or [])
        if any(word in classes for word in SKIPPED_ANCESTOR_CLASSES):
            return True
    return False


def tidy_wikipedia_text(text: str) -> str:
    """Remove citation marks [1], pronunciation guides and stray spaces."""
    text = CITATION_PATTERN.sub("", text)
    text = PRONUNCIATION_PATTERN.sub("", text)
    text = re.sub(r"\s+", " ", text)
    return SPACE_BEFORE_PUNCTUATION_PATTERN.sub(r"\1", text).strip()


def shorten_to_sentences(text: str, max_sentences: int, max_characters: int) -> str:
    """Keep whole sentences only, so the explanation never stops mid-sentence."""
    sentences = SENTENCE_END_PATTERN.split(text)
    kept = ""
    for sentence in sentences[:max_sentences]:
        candidate = f"{kept} {sentence}".strip()
        if len(candidate) > max_characters and kept:
            break
        kept = candidate
    if len(kept) > max_characters:  # one very long first sentence
        cut = kept.rfind(" ", 0, max_characters)
        kept = kept[:cut].rstrip(",;:") + "..."
    return kept


def extract_wikipedia_paragraph(html: str) -> Optional[str]:
    """Scrape the first meaningful paragraph of a Wikipedia article (None if not found)."""
    soup = BeautifulSoup(html, "html.parser")
    content = soup.select_one("div.mw-parser-output") or soup.select_one("#mw-content-text") or soup.body
    if content is None:
        return None
    for unwanted in content.select("style, script, sup.reference, span.mw-editsection, .noprint"):
        unwanted.decompose()

    for paragraph in content.find_all("p"):
        if _is_inside_skipped_area(paragraph):
            continue
        text = tidy_wikipedia_text(paragraph.get_text(" ", strip=True))
        if len(text) < MIN_PARAGRAPH_LENGTH:
            continue
        if any(phrase in text.lower() for phrase in DISAMBIGUATION_WORDS):
            return None  # a "may refer to" page does not explain anything
        return shorten_to_sentences(text, config.MAX_DEFINITION_SENTENCES, config.MAX_DEFINITION_CHARACTERS)
    return None


def article_url(title: str) -> str:
    """'skim milk powder' -> https://en.wikipedia.org/wiki/Skim_milk_powder"""
    cleaned = re.sub(r"\s+", " ", title.strip())
    cleaned = cleaned[:1].upper() + cleaned[1:].lower() if not cleaned.isupper() else cleaned
    return config.WIKIPEDIA_BASE_URL + quote(cleaned.replace(" ", "_"))


def title_candidates(term: str) -> list[str]:
    """The term itself, then the term without words like 'dried' or 'organic'."""
    words = term.split()
    simpler = " ".join(word for word in words if word.lower() not in ADJECTIVES_TO_DROP)
    candidates = [term]
    if simpler and simpler.lower() != term.lower():
        candidates.append(simpler)
    return candidates


# ---------- downloading (async) ----------

async def fetch_e_number_table(client: PoliteWebClient) -> dict[str, AdditiveInfo]:
    """Download and scrape the E number article. Empty dict if it is unavailable."""
    html = await client.fetch_html(config.WIKIPEDIA_BASE_URL + config.WIKIPEDIA_E_NUMBER_PAGE)
    if not html:
        return {}
    additives = parse_e_number_tables(html)
    logger.info("Scraped %d additives from the Wikipedia E number tables", len(additives))
    return additives


async def fetch_article_summary(client: PoliteWebClient, term: str) -> Optional[str]:
    """Return a short explanation of the term from its Wikipedia article, or None."""
    for title in title_candidates(term):
        html = await client.fetch_html(article_url(title))
        paragraph = extract_wikipedia_paragraph(html) if html else None
        if paragraph:
            return paragraph
    return None
