"""Turns raw OCR text from a product label into a short plain-language summary.

The summary is a list of `SummaryLine`s (heading + sentence) in order of importance:
safety first (allergens, warnings, dates), then what is inside, then the rest.
Keeping the structure lets the interface show headings in bold and highlight
allergen lines, while `LabelSummary.as_text()` gives plain text for speech.
"""
import datetime
from dataclasses import dataclass, field
from typing import Optional

from glossary.ingredient_guide import lookup_ingredient
from summarizer.allergens import AllergenReport, build_allergen_report
from summarizer.ingredients import (
    find_e_numbers,
    find_ingredient_list,
    split_ingredient_names,
)
from summarizer.label_facts import (
    find_amount_sentences,
    find_date_sentences,
    find_diet_sentence,
    find_nutrition_sentence,
    find_storage_sentence,
    find_warning_sentence,
)
from summarizer.text_tools import clean_text, join_words, shorten

MAX_MAIN_INGREDIENTS = 6
MAX_INGREDIENTS_PARSED = 60
MAX_E_NUMBERS_LISTED = 10
FALLBACK_LINE_COUNT = 3
FALLBACK_TEXT_LENGTH = 160
CHECK_ORIGINAL_REMINDER = (
    "Photos and OCR can miss or misread words. If you have an allergy or a medical diet, "
    "always check the original label or ask someone to confirm."
)
NO_TEXT_MESSAGE = "No readable text was found."


@dataclass(frozen=True)
class SummaryLine:
    heading: str
    text: str
    is_important: bool = False  # shown highlighted (allergens, warnings, passed dates)

    def as_sentence(self) -> str:
        return f"{self.heading}: {self.text}" if self.heading else self.text


@dataclass
class LabelSummary:
    lines: list[SummaryLine] = field(default_factory=list)

    def add(self, heading: str, text: str, is_important: bool = False) -> None:
        self.lines.append(SummaryLine(heading, text, is_important))

    def as_text(self) -> str:
        return "\n".join(line.as_sentence() for line in self.lines)


def _split_heading(sentence: str) -> tuple[str, str]:
    """'Storage: Keep cool.' -> ('Storage', 'Keep cool.')"""
    heading, separator, text = sentence.partition(": ")
    return (heading, text) if separator else ("", sentence)


def _add_allergen_lines(summary: LabelSummary, report: AllergenReport) -> None:
    if report.contains:
        where = " (found in the label text)" if report.searched_whole_text else ""
        summary.add("Allergens", f"contains {join_words(report.contains)}{where}.", is_important=True)
    if report.may_contain:
        summary.add("May contain", f"traces of {join_words(report.may_contain)}.", is_important=True)
    for allergen, word in report.conflicts.items():
        summary.add("Check this", f"the label says free from {allergen}, but the word "
                    f"'{word}' also appears in the text.", is_important=True)
    if not (report.contains or report.may_contain or report.conflicts):
        summary.add("Allergens", "no allergen words were found in the text. This does not prove "
                    "the product is allergen-free.", is_important=True)
    if report.free_from:
        summary.add("Free from", f"the label says it is free from {join_words(report.free_from)}.")


def describe_additive(code: str) -> str:
    """'E330' -> 'E330 (citric acid)' when the built-in guide knows the code."""
    note = lookup_ingredient(code)
    return f"{code} ({note.names[0]})" if note else code


def build_label_summary(raw_text: str, today: Optional[datetime.date] = None) -> LabelSummary:
    """Return the structured summary of the most important label facts."""
    summary = LabelSummary()
    cleaned = clean_text(raw_text)
    if not cleaned:
        summary.add("", NO_TEXT_MESSAGE)
        return summary

    lines = cleaned.splitlines()
    ingredient_list = find_ingredient_list(raw_text)
    # Lines outside the ingredient list (so "freeze-dried" or "salt" in the
    # ingredients is not mistaken for storage advice or a nutrition value).
    other_lines = [
        line for index, line in enumerate(lines)
        if not ingredient_list.first_line <= index <= ingredient_list.last_line
    ]
    other_text = "\n".join(other_lines)

    _add_allergen_lines(summary, build_allergen_report(lines, ingredient_list.text))

    for sentence in (find_warning_sentence(other_lines), *find_date_sentences(lines, today)):
        if sentence:
            heading, text = _split_heading(sentence)
            summary.add(heading, text, is_important="already passed" in text or heading == "Warning")

    ingredient_names = split_ingredient_names(ingredient_list.text, MAX_INGREDIENTS_PARSED)
    if ingredient_names:
        main = join_words(ingredient_names[:MAX_MAIN_INGREDIENTS])
        extra = len(ingredient_names) - MAX_MAIN_INGREDIENTS
        more = f" Plus {extra} more (see Explanations)." if extra > 0 else ""
        summary.add("Main ingredients", f"{main}.{more}")
    elif ingredient_list.found:
        summary.add("Ingredients", "the list was found but could not be read clearly. "
                    "See the full text.")

    e_numbers = find_e_numbers(cleaned, MAX_E_NUMBERS_LISTED)
    if e_numbers:
        summary.add("Additives (E-numbers)", ", ".join(describe_additive(code) for code in e_numbers) + ".")

    for sentence in (find_nutrition_sentence(other_text), *find_amount_sentences(other_lines, other_text),
                     find_storage_sentence(other_lines), find_diet_sentence(cleaned)):
        if sentence:
            summary.add(*_split_heading(sentence))

    has_content = ingredient_names or e_numbers or len(summary.lines) > 1
    if not has_content:
        start = shorten(" ".join(lines[:FALLBACK_LINE_COUNT]), FALLBACK_TEXT_LENGTH)
        summary.add("Note", f"no standard label sections were recognised. The text starts: {start}")

    summary.add("Reminder", CHECK_ORIGINAL_REMINDER)
    return summary


def build_plain_summary(raw_text: str, today: Optional[datetime.date] = None) -> str:
    """Plain-text version of the summary (one fact per line)."""
    return build_label_summary(raw_text, today).as_text()
