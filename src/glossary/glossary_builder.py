"""Builds the "Ingredient explanations" list for a label.

Order of sources:
1. Built-in guide (`ingredient_guide.py`): instant and offline.
2. Web scraping of Wikipedia (`scraper/wikipedia_scraper.py`) for whatever is left,
   run asynchronously and concurrently, with a time limit and a cache.
"""
import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Optional

import httpx

import config
from glossary.ingredient_guide import (
    E_CODE_PATTERN,
    SOURCE_NAME as BUILT_IN_SOURCE,
    IngredientNote,
    lookup_ingredient,
)
from scraper import wikipedia_scraper
from scraper.scrape_cache import ScrapeCache
from scraper.web_client import PoliteWebClient
from scraper.wikipedia_scraper import AdditiveInfo

logger = logging.getLogger(__name__)

E_NUMBER_TABLE_CACHE_KEY = "wikipedia:e-number-table"
MAX_PURPOSE_LENGTH = 90

_e_number_table_in_memory: dict[str, AdditiveInfo] = {}


@dataclass(frozen=True)
class GlossaryEntry:
    term: str
    definition: str
    source: str = ""


def is_e_number(term: str) -> bool:
    return E_CODE_PATTERN.fullmatch(term.strip().lower()) is not None


def display_code(term: str) -> str:
    """'e160a' -> 'E160a'"""
    return "E" + term.strip()[1:] if term.strip().lower().startswith("e") else term.strip()


def title_for(ingredient_note: IngredientNote, term: str) -> str:
    """Title for an explanation, using the words and code printed on the label.

    'E1442' -> 'Modified starch (E1442)';  'Soy Lecithin' -> 'Soy Lecithin (E322)';
    'Skim Milk Powder' -> 'Skim Milk Powder' (not the guide's general name 'Milk').
    """
    if is_e_number(term):
        return f"{ingredient_note.names[0].capitalize()} ({display_code(term)})"
    label_words = term.strip()
    label_words = label_words[:1].upper() + label_words[1:]
    code = display_code(ingredient_note.codes[0]) if ingredient_note.codes else ""
    return f"{label_words} ({code})" if code else label_words


# ---------- step 1: built-in guide ----------

def resolve_locally(terms: list[str]) -> tuple[list[GlossaryEntry], list[str]]:
    """Split terms into (entries from the built-in guide, terms still unexplained)."""
    entries: list[GlossaryEntry] = []
    unresolved: list[str] = []
    seen_notes: set[IngredientNote] = set()
    for term in terms:
        ingredient_note = lookup_ingredient(term)
        if ingredient_note is None:
            unresolved.append(term)
        elif ingredient_note not in seen_notes:
            seen_notes.add(ingredient_note)
            entries.append(GlossaryEntry(title_for(ingredient_note, term),
                                         ingredient_note.explanation, BUILT_IN_SOURCE))
    return entries, unresolved


# ---------- step 2: web scraping ----------

def _table_from_cache(cache: Optional[ScrapeCache]) -> dict[str, AdditiveInfo]:
    stored = cache.get(E_NUMBER_TABLE_CACHE_KEY) if cache else None
    if not isinstance(stored, dict):
        return {}
    try:
        return {code: AdditiveInfo(*values) for code, values in stored.items()}
    except TypeError:
        return {}


async def get_e_number_table(
    client: PoliteWebClient, cache: Optional[ScrapeCache]
) -> dict[str, AdditiveInfo]:
    """E-number table from memory, then the cache file, then by scraping Wikipedia."""
    global _e_number_table_in_memory
    if _e_number_table_in_memory:
        return _e_number_table_in_memory
    table = _table_from_cache(cache) or await wikipedia_scraper.fetch_e_number_table(client)
    if table:
        _e_number_table_in_memory = table
        if cache is not None and cache.get(E_NUMBER_TABLE_CACHE_KEY) is None:
            cache.put(E_NUMBER_TABLE_CACHE_KEY,
                      {code: [info.code, info.name, info.purpose] for code, info in table.items()})
    return table


def find_additive_info(table: dict[str, AdditiveInfo], term: str) -> Optional[AdditiveInfo]:
    """Find 'E322(i)' under E322i or E322."""
    match = E_CODE_PATTERN.fullmatch(term.strip().lower())
    if not match:
        return None
    digits, letter = match.group(1), match.group(2)
    for key in (f"E{digits}{letter}", f"E{digits}"):
        if key in table:
            return table[key]
    return None


async def explain_e_number(
    client: PoliteWebClient, table: dict[str, AdditiveInfo], term: str
) -> Optional[GlossaryEntry]:
    info = find_additive_info(table, term)
    if info is None:
        return None
    summary = await wikipedia_scraper.fetch_article_summary(client, info.name)
    purpose = info.purpose[:MAX_PURPOSE_LENGTH].strip(" ,;")
    parts = [part for part in (summary, f"Used as: {purpose}." if purpose else None) if part]
    if not parts:
        return None
    return GlossaryEntry(f"{info.name} ({display_code(term)})", " ".join(parts), wikipedia_scraper.SOURCE_NAME)


async def explain_ingredient(client: PoliteWebClient, term: str) -> Optional[GlossaryEntry]:
    summary = await wikipedia_scraper.fetch_article_summary(client, term)
    return GlossaryEntry(term, summary, wikipedia_scraper.SOURCE_NAME) if summary else None


def _cache_key(term: str) -> str:
    return "term:" + re.sub(r"\s+", " ", term.strip().lower())


async def look_up_online(
    terms: list[str],
    limit: int = config.MAX_ONLINE_LOOKUPS,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    cache: Optional[ScrapeCache] = None,
    total_timeout_seconds: float = config.ONLINE_LOOKUP_TOTAL_SECONDS,
) -> list[GlossaryEntry]:
    """Scrape explanations for terms the built-in guide does not know.

    Cached answers are used first. New lookups run concurrently (asyncio.gather) and
    are given `total_timeout_seconds` in total, so a slow website cannot freeze the scan.
    """
    entries: list[GlossaryEntry] = []
    to_fetch: list[str] = []
    for term in terms:
        cached = cache.get(_cache_key(term)) if cache else None
        if isinstance(cached, list) and len(cached) == len(GlossaryEntry.__dataclass_fields__):
            entries.append(GlossaryEntry(*cached))
        elif len(to_fetch) < limit:
            to_fetch.append(term)
    if not to_fetch:
        return entries

    async def fetch_all() -> list[Optional[GlossaryEntry]]:
        async with PoliteWebClient(transport=transport) as client:
            needs_table = any(is_e_number(term) for term in to_fetch)
            table = await get_e_number_table(client, cache) if needs_table else {}
            return await asyncio.gather(*(
                explain_e_number(client, table, term) if is_e_number(term)
                else explain_ingredient(client, term)
                for term in to_fetch
            ))

    try:
        results = await asyncio.wait_for(fetch_all(), timeout=total_timeout_seconds)
    except asyncio.TimeoutError:
        logger.warning("Online lookups took longer than %s seconds; skipped", total_timeout_seconds)
        results = []

    for term, entry in zip(to_fetch, results):
        if entry is not None:
            entries.append(entry)
            if cache is not None:
                cache.put(_cache_key(term), [entry.term, entry.definition, entry.source])
    if cache is not None:
        cache.save()
    return entries


async def prefetch_e_number_table(
    transport: Optional[httpx.AsyncBaseTransport] = None, cache: Optional[ScrapeCache] = None
) -> None:
    """Warm up the E-number table while OCR is still running. Never raises."""
    try:
        async with PoliteWebClient(transport=transport) as client:
            await get_e_number_table(client, cache)
        if cache is not None:
            cache.save()
    except Exception:  # a warm-up is optional; the real lookup will try again
        logger.warning("E-number table prefetch failed", exc_info=True)


def reset_memory_cache() -> None:
    """Used by the tests to start from a clean state."""
    global _e_number_table_in_memory
    _e_number_table_in_memory = {}
