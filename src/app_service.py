"""Application service: runs the image -> report pipeline. It has no user interface code.

The work happens in two steps so the user sees results quickly:

1. `analyze_label` - OCR (web API) + summary + built-in explanations.
   While the OCR request is waiting for the server, the Wikipedia E-number table is
   downloaded at the same time (asyncio.gather), so step 2 is faster.
2. `add_online_explanations` - web scraping for the terms the built-in guide
   does not know. The interface shows step 1 first and adds these when they arrive.
"""
import asyncio
import datetime
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import httpx

import app_paths
import config
from glossary.glossary_builder import (
    GlossaryEntry,
    look_up_online,
    prefetch_e_number_table,
    resolve_locally,
)
from ocr.ocr_client import extract_text
from scraper.scrape_cache import ScrapeCache
from summarizer.ingredients import extract_ingredients, find_e_numbers
from summarizer.summarizer import LabelSummary, build_label_summary

logger = logging.getLogger(__name__)

SECTION_SUMMARY = "summary"
SECTION_EXPLANATIONS = "explanations"
SECTION_FULL_TEXT = "full"
SECTION_EVERYTHING = "all"
SPEECH_SECTIONS = (SECTION_SUMMARY, SECTION_EXPLANATIONS, SECTION_FULL_TEXT, SECTION_EVERYTHING)
NO_EXPLANATIONS_MESSAGE = (
    "No ingredient explanations were found. This usually means the ingredient list could not "
    "be read from the photo. Check the full text, or try a clearer, closer photo."
)
REPORT_SEPARATOR = "=" * 60


@dataclass
class LabelReport:
    raw_text: str
    summary: LabelSummary
    glossary: list[GlossaryEntry] = field(default_factory=list)
    unexplained_terms: list[str] = field(default_factory=list)

    @property
    def summary_text(self) -> str:
        return self.summary.as_text()


def create_scrape_cache() -> Optional[ScrapeCache]:
    """The cache file lives in the app data folder; None if that is impossible."""
    try:
        return ScrapeCache(app_paths.get_cache_file())
    except OSError:
        logger.warning("Scrape cache unavailable", exc_info=True)
        return None


def collect_glossary_terms(raw_text: str) -> list[str]:
    """Ingredient names in label order, then E-numbers."""
    ingredients = extract_ingredients(raw_text, config.MAX_INGREDIENTS_TO_EXPLAIN)
    e_numbers = find_e_numbers(raw_text, config.MAX_E_NUMBERS_TO_EXPLAIN)
    return ingredients + e_numbers


async def analyze_label(
    image_path: Path,
    api_key: str = config.DEMO_OCR_API_KEY,
    look_up_online_enabled: bool = True,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    cache: Optional[ScrapeCache] = None,
    today: Optional[datetime.date] = None,
) -> LabelReport:
    """OCR the image, summarise it and explain what the built-in guide knows."""
    ocr_step = extract_text(image_path, api_key=api_key, transport=transport)
    if look_up_online_enabled:
        raw_text, _ = await asyncio.gather(ocr_step, prefetch_e_number_table(transport, cache))
    else:
        raw_text = await ocr_step

    terms = collect_glossary_terms(raw_text)
    local_entries, unresolved = resolve_locally(terms)
    return LabelReport(
        raw_text=raw_text,
        summary=build_label_summary(raw_text, today),
        glossary=local_entries[: config.MAX_BUILT_IN_EXPLANATIONS],
        unexplained_terms=unresolved,
    )


async def find_online_explanations(
    report: LabelReport,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    cache: Optional[ScrapeCache] = None,
) -> list[GlossaryEntry]:
    """Scrape explanations for the terms the built-in guide did not know.

    Does not change the report (it runs on a worker thread); the interface merges the
    result on its own thread with `merge_explanations`.
    """
    if not report.unexplained_terms:
        return []
    try:
        return await look_up_online(report.unexplained_terms, transport=transport, cache=cache)
    except Exception:  # online lookups are a bonus; never lose the results we already have
        logger.exception("Online explanation lookup failed")
        return []


def merge_explanations(report: LabelReport, new_entries: list[GlossaryEntry]) -> list[GlossaryEntry]:
    """Add new explanations to the report, skipping duplicates. Returns what was added."""
    known_terms = {entry.term.lower() for entry in report.glossary}
    added = []
    for entry in new_entries:
        if entry.term.lower() not in known_terms:
            known_terms.add(entry.term.lower())
            added.append(entry)
    report.glossary.extend(added)
    return added


async def add_online_explanations(
    report: LabelReport,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    cache: Optional[ScrapeCache] = None,
) -> list[GlossaryEntry]:
    """Convenience for scripts and tests: find and merge in one step."""
    return merge_explanations(report, await find_online_explanations(report, transport, cache))


def format_glossary(glossary: list[GlossaryEntry]) -> str:
    """Readable text for the explanations box."""
    if not glossary:
        return NO_EXPLANATIONS_MESSAGE
    blocks = []
    for entry in glossary:
        source = f"\n(Source: {entry.source})" if entry.source else ""
        blocks.append(f"{entry.term}\n{entry.definition}{source}")
    return "\n\n".join(blocks)


def build_speech_text(report: LabelReport, section: str = SECTION_EVERYTHING) -> str:
    """Text to read aloud for one section, or for everything."""
    if section not in SPEECH_SECTIONS:
        raise ValueError(f"Unknown speech section: {section}")

    summary_text = f"Summary.\n{report.summary_text}"
    if report.glossary:
        explanation_lines = "\n".join(f"{entry.term}. {entry.definition}" for entry in report.glossary)
        explanations_text = f"Ingredient explanations.\n{explanation_lines}"
    else:
        explanations_text = f"Ingredient explanations.\n{NO_EXPLANATIONS_MESSAGE}"
    full_text = f"Full label text.\n{report.raw_text}"

    parts = {
        SECTION_SUMMARY: [summary_text],
        SECTION_EXPLANATIONS: [explanations_text],
        SECTION_FULL_TEXT: [full_text],
        SECTION_EVERYTHING: [summary_text, explanations_text, full_text],
    }
    return "\n\n".join(parts[section])


def build_report_document(report: LabelReport, image_name: str = "") -> str:
    """Plain-text report for the 'Save report' command."""
    heading = f"{config.APP_NAME} report" + (f" for {image_name}" if image_name else "")
    created = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    return "\n\n".join([
        f"{heading}\nCreated {created}",
        REPORT_SEPARATOR, "SUMMARY", report.summary_text,
        REPORT_SEPARATOR, "INGREDIENT EXPLANATIONS", format_glossary(report.glossary),
        REPORT_SEPARATOR, "FULL TEXT FROM THE PHOTO", report.raw_text,
    ]) + "\n"
