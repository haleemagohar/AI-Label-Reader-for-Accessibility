"""Tests for the built-in ingredient guide and the offline part of the glossary."""
import asyncio

import pytest

from glossary.glossary_builder import GlossaryEntry, look_up_online, resolve_locally
from glossary.ingredient_guide import INGREDIENT_NOTES, lookup_ingredient

MAX_EXPLANATION_LENGTH = 320


def test_lookup_by_name_and_by_e_number():
    assert lookup_ingredient("Citric Acid").title == "Citric acid (E330)"
    assert lookup_ingredient("E330") is lookup_ingredient("citric acid")


@pytest.mark.parametrize("code, expected_name", [
    ("E322(i)", "lecithin"),       # Roman numeral suffix falls back to E322
    ("e 322i", "lecithin"),
    ("INS 471", "mono- and diglycerides of fatty acids"),
    ("E160a", "beta-carotene"),
    ("E500(ii)", "sodium bicarbonate"),
    ("E1442", "modified starch"),
    ("E102", "tartrazine"),
])
def test_codes_written_in_different_ways(code, expected_name):
    assert lookup_ingredient(code).names[0] == expected_name


def test_longest_name_wins_over_generic_word():
    assert lookup_ingredient("Cocoa Butter").names[0] == "cocoa butter"
    assert lookup_ingredient("Coconut milk").names[0] == "coconut milk"
    assert lookup_ingredient("Skim Milk Powder").names[0] == "milk"
    assert lookup_ingredient("Peanut butter").names[0] == "peanut"


def test_unknown_or_generic_terms_are_not_guessed():
    assert lookup_ingredient("Zzyzx extract") is None
    assert lookup_ingredient("Salted caramel") is None
    assert lookup_ingredient("") is None
    assert lookup_ingredient("E9999") is None


def test_colours_with_the_eu_children_warning():
    for code in ("E102", "E104", "E110", "E122", "E124", "E129"):
        assert "activity and attention in children" in lookup_ingredient(code).explanation


def test_guide_entries_are_short_simple_and_unique():
    seen_names: dict[str, str] = {}
    seen_codes: dict[str, str] = {}
    for note in INGREDIENT_NOTES:
        assert note.explanation.endswith("."), note.names[0]
        assert len(note.explanation) <= MAX_EXPLANATION_LENGTH, note.names[0]
        for name in note.names:
            assert name == name.lower().strip(), name
            assert name not in seen_names, f"'{name}' is in two notes"
            seen_names[name] = note.names[0]
        for code in note.codes:
            assert code not in seen_codes, f"{code} is in two notes"
            seen_codes[code] = note.names[0]
    assert len(INGREDIENT_NOTES) >= 150


def test_resolve_locally_splits_known_and_unknown_and_removes_duplicates():
    entries, unresolved = resolve_locally(["Sugar", "sugars", "E330", "Zzyzx extract"])
    assert [entry.source for entry in entries] == ["Built-in guide", "Built-in guide"]
    assert unresolved == ["Zzyzx extract"]


def test_title_uses_the_words_and_code_printed_on_the_label():
    entries, _ = resolve_locally(["E1442", "Skim Milk Powder", "Soy Lecithin"])
    assert [entry.term for entry in entries] == ["Modified starch (E1442)", "Skim Milk Powder",
                                                 "Soy Lecithin (E322)"]


def test_bracketed_names_are_matched_sensibly():
    assert lookup_ingredient("Vegetable Oil (Palm)").names[0] == "palm oil"
    assert lookup_ingredient("Lecithins (Soya)").names[0] == "lecithin"


def test_glossary_works_without_internet_for_known_terms():
    entries, unresolved = resolve_locally(["Sugar", "Pectin", "E330"])
    assert {entry.term for entry in entries} == {"Sugar", "Pectin (E440)", "Citric acid (E330)"}
    assert unresolved == []
    assert asyncio.run(look_up_online([])) == []


def test_glossary_entry_is_a_simple_record():
    entry = GlossaryEntry("Sugar", "Sweet.", "Built-in guide")
    assert (entry.term, entry.definition, entry.source) == ("Sugar", "Sweet.", "Built-in guide")
