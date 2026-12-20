"""Summarizer tests on realistic, messy OCR output from real-world style labels."""
import datetime

import pytest

from summarizer.allergens import build_allergen_report, find_allergens
from summarizer.ingredients import extract_ingredients, find_e_numbers, find_ingredient_list
from summarizer.label_facts import find_date_sentences, find_nutrition_values, parse_label_date
from summarizer.summarizer import build_label_summary, build_plain_summary
from summarizer.text_tools import clean_text, join_words, tidy_capitals

TODAY = datetime.date(2026, 12, 19)


def summary_of(text: str) -> str:
    return build_plain_summary(text, today=TODAY)


def headings_of(text: str) -> dict[str, str]:
    return {line.heading: line.text for line in build_label_summary(text, today=TODAY).lines}


# ---------------------------------------------------------------------------
# Sample labels (written to look like real OCR.space output)
# ---------------------------------------------------------------------------

CHOCOLATE_BAR = """Choco Bar
Ingredients: Sugar, Cocoa Butter (12%), Milk Powder, Lecithin.
Contains: Milk, Soy
Best before: 12/2027
Store in a cool dry place"""

# Duplicated heading, bullets, an unclosed bracket and a list that continues on the next line.
MESSY_YOGURT = """Nutrition Facts
Per 1/2 cup (115g)
Calories 120
Total Fat 4g
Sodium 60mg
Total Sugars 12g
Protein 5g
Ingredients: Ingredients: Whole milk • Sugars (sugar,
glucose syrup), Skim Milk Powder, Pectin, Live Cultures.
Contains: Milk.
Keep refrigerated."""

CRISPS = """SALTY WAVES CRISPS
INGREDIENTS: Potato, Sunflower Oil, Salt, Flavour Enhancer (Monosodium Glutamate E621),
Acidity Regulator (Citric Acid E330), Sugar, Onion Powder.
Contains: Milk. May contain traces of nuts.
Use by: 12/2027. Net wt 150 g."""

US_CRACKERS = """Nutrition Facts
8 servings per container
Serving size 5 crackers (16g)
Amount per serving
Calories 80
% Daily Value*
Total Fat 3.5g 4%
Saturated Fat 0.5g 3%
Trans Fat 0g
Cholesterol 0mg 0%
Sodium 135mg 6%
Total Carbohydrate 11g 4%
Dietary Fiber 0g 0%
Total Sugars 1g
Includes 1g Added Sugars 2%
Protein 1g
INGREDIENTS: ENRICHED FLOUR (WHEAT FLOUR, NIACIN, REDUCED IRON, THIAMINE
MONONITRATE, RIBOFLAVIN, FOLIC ACID), SOYBEAN OIL, SUGAR, CONTAINS 2% OR LESS
OF: SALT, BAKING SODA, SOY LECITHIN, MALTED BARLEY FLOUR.
CONTAINS: WHEAT, SOY.
NET WT 13.7 OZ (388g)"""

EU_BISCUITS = """Digestive Biscuits
Ingredients: Wheat Flour (with Calcium, Iron, Niacin, Thiamin), Vegetable Oil (Palm),
Wholemeal Wheat Flour (14%), Sugar, Glucose-Fructose Syrup, Raising Agents (Sodium
Bicarbonate, Malic Acid, Ammonium Bicarbonate), Salt.
For allergens, including cereals containing gluten, see ingredients in bold.
May contain milk.
Nutrition Typical values per 100g
Energy 2058kJ / 491kcal
Fat 21,6 g
of which saturates 10,1 g
Carbohydrate 64,9 g
of which sugars 16,2 g
Fibre 3,6 g
Protein 7,1 g
Salt 1,23 g
Best before end: see top of pack.
500 g ℮"""

PAKISTANI_BISCUITS = """CREAM SANDWICH BISCUITS
Ingredients: Wheat Flour, Sugar, Edible Vegetable Fat, Invert Syrup, Milk Solids,
Leavening Agents (500(ii), 503(ii)), Iodized Salt, Emulsifiers (322, 471),
Contains permitted synthetic food colours (102, 110) and added flavours
(nature identical flavouring substances).
Halal
Mfg. Date: 05/2026  Exp. Date: 04/2027"""

OCR_TYPO_LABEL = """lNGREDlENTS: Wheat Flo-
ur, Sugar, Hazelnuts (13%), Skimmed Milk Powder (8.7%), Fat Reduced Cocoa (7.4%),
Emulsifier: Lecithins (Soya), Vanillin.
Total Fat 1Og"""

DIET_DRINK = """Sugar free lemon drink
Ingredients: Carbonated Water, Citric Acid, Flavourings, Sweeteners (Aspartame, Acesulfame K),
Preservative (Potassium Sorbate).
Contains a source of phenylalanine.
Not suitable for children under 3 years.
Calories 5"""

GLUTEN_FREE_OATS = """Ingredients: Gluten free oats (100%).
Free from: wheat, milk.
Produced in a factory that also handles nuts.
Suitable for vegans."""

FALSE_FRIENDS = """Ingredients: Coconut milk, Cocoa Butter, Buckwheat flour, Cream of Tartar,
Water chestnuts, Shea Butter."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def test_clean_text_removes_blank_lines_and_extra_spaces():
    assert clean_text("a   b\n\n  c ") == "a b\nc"


def test_join_words_reads_naturally():
    assert join_words(["milk"]) == "milk"
    assert join_words(["milk", "soy", "wheat"]) == "milk, soy and wheat"


def test_tidy_capitals_keeps_known_acronyms():
    assert tidy_capitals("COCOA BUTTER") == "Cocoa butter"
    assert tidy_capitals("MSG") == "MSG"
    assert tidy_capitals("Sea Salt") == "Sea Salt"


# ---------------------------------------------------------------------------
# Ingredients
# ---------------------------------------------------------------------------

def test_extract_ingredients_returns_clean_names():
    assert extract_ingredients(CHOCOLATE_BAR, limit=5)[:3] == ["Sugar", "Cocoa Butter", "Milk Powder"]


def test_messy_label_ingredients_are_found():
    names = [name.lower() for name in extract_ingredients(MESSY_YOGURT, limit=20)]
    for expected in ("whole milk", "sugars", "glucose syrup", "skim milk powder", "pectin", "live cultures"):
        assert expected in names
    assert not any("ingredients" in name for name in names)


def test_category_words_are_not_treated_as_ingredients():
    names = [name.lower() for name in extract_ingredients(CRISPS, limit=20)]
    assert "flavour enhancer" not in names and "acidity regulator" not in names
    assert "monosodium glutamate" in names and "citric acid" in names


def test_us_contains_two_percent_or_less_is_part_of_the_ingredient_list():
    names = [name.lower() for name in extract_ingredients(US_CRACKERS, limit=30)]
    for expected in ("enriched flour", "soybean oil", "salt", "baking soda", "soy lecithin",
                     "malted barley flour"):
        assert expected in names
    assert not any("contains" in name or "%" in name for name in names)


def test_ingredient_list_stops_before_allergen_and_nutrition_sections():
    ingredient_text = find_ingredient_list(EU_BISCUITS).text.lower()
    assert "salt" in ingredient_text
    assert "see ingredients in bold" not in ingredient_text
    assert "energy" not in ingredient_text and "may contain" not in ingredient_text


def test_single_item_brackets_stay_attached_but_lists_are_split():
    names = extract_ingredients(EU_BISCUITS, limit=30)
    assert "Vegetable Oil (Palm)" in names
    assert "Malic Acid" in names and "Ammonium Bicarbonate" in names


def test_ocr_typos_in_heading_and_hyphenated_line_breaks_are_handled():
    names = extract_ingredients(OCR_TYPO_LABEL, limit=20)
    assert names[:2] == ["Wheat Flour", "Sugar"]
    assert "Lecithins (Soya)" in names or "Lecithins" in names


def test_heading_is_found_mid_line():
    names = extract_ingredients("Product of UK. Ingredients: Rice, Salt.", limit=5)
    assert names == ["Rice", "Salt"]


def test_no_ingredient_heading_gives_empty_list():
    assert extract_ingredients("Just some words on a box", limit=5) == []


# ---------------------------------------------------------------------------
# E-numbers and INS codes
# ---------------------------------------------------------------------------

def test_find_e_numbers_returns_distinct_codes_in_order():
    assert find_e_numbers("Contains E330, e 322i and E330", limit=5) == ["E330", "E322(i)"]


@pytest.mark.parametrize("text, expected", [
    ("Emulsifiers (322, 471)", ["E322", "E471"]),
    ("Leavening Agents (500(ii), 503(ii))", ["E500(ii)", "E503(ii)"]),
    ("colours (102, 110)", ["E102", "E110"]),
    ("INS 330", ["E330"]),
    ("E-160a and E 150d", ["E160a", "E150d"]),
])
def test_e_numbers_written_in_different_ways(text, expected):
    assert find_e_numbers(text, limit=10) == expected


@pytest.mark.parametrize("text", [
    "e 500g net weight",      # the ℮ mark read as 'e', not E500
    "Energy 2058kJ",          # 'Energy' is not an E-number
    "Best before E 2027",     # outside the E100-E1599 range
    "Serving 330 ml",         # a number without E, INS or additive category
])
def test_things_that_are_not_e_numbers(text):
    assert find_e_numbers(text, limit=10) == []


def test_pakistani_label_codes_are_found():
    codes = find_e_numbers(PAKISTANI_BISCUITS, limit=20)
    assert codes == ["E500(ii)", "E503(ii)", "E322", "E471", "E102", "E110"]


# ---------------------------------------------------------------------------
# Allergens
# ---------------------------------------------------------------------------

def test_coconut_milk_is_not_a_milk_allergen():
    assert find_allergens("coconut milk, sugar") == []
    assert find_allergens("whole milk") == ["milk"]


def test_false_friends_are_not_reported_as_allergens():
    report = build_allergen_report(FALSE_FRIENDS.splitlines(), find_ingredient_list(FALSE_FRIENDS).text)
    assert "milk" not in report.contains
    assert "wheat" not in report.contains  # buckwheat is not wheat
    assert "tree nuts" not in report.contains  # water chestnuts are not nuts


def test_allergens_are_found_in_ingredients_even_without_a_contains_line():
    assert "contains milk" in summary_of("Ingredients: Sugar, Whey Powder, Cocoa.")


def test_missing_ingredient_heading_still_finds_allergens():
    """Safety: OCR may miss the heading; the whole text must then be searched."""
    summary = summary_of("Sugar, Cocoa Butter, Milk Powder, Hazelnuts.")
    assert "contains milk and tree nuts (found in the label text)" in summary


def test_wheat_implies_gluten():
    assert "contains wheat and gluten" in summary_of("Ingredients: Wheat flour, Water.")


def test_free_from_claims_are_not_reported_as_allergens():
    summary = summary_of("Ingredients: Rice, Sugar. Free from milk and gluten.")
    assert "Free from: the label says it is free from milk and gluten." in summary
    assert "contains milk" not in summary


def test_lactose_free_is_not_milk_free():
    summary = summary_of("Lactose free milk. Ingredients: Milk, lactase enzyme.")
    assert "contains milk" in summary
    assert "free from milk" not in summary


def test_conflicting_free_from_claim_is_flagged():
    headings = headings_of(GLUTEN_FREE_OATS)
    assert "Check this" in headings and "gluten" in headings["Check this"]
    assert "milk" in headings["Free from"] and "wheat" in headings["Free from"]
    assert headings["May contain"] == "traces of tree nuts."


def test_no_allergens_message_warns_it_is_not_a_guarantee():
    summary = summary_of("Ingredients: Water, Salt.")
    assert "does not prove the product is allergen-free" in summary


def test_contains_and_may_contain_on_one_line_are_separated():
    headings = headings_of("Ingredients: Sugar. Contains: Milk. May contain nuts and sesame.")
    assert headings["Allergens"] == "contains milk."
    assert headings["May contain"] == "traces of tree nuts and sesame."


@pytest.mark.parametrize("trace_sentence", [
    "Made in a factory that also handles peanuts.",
    "Produced on equipment that processes peanuts.",
    "May also contain peanuts.",
    "Not suitable for people with an allergy to peanuts due to manufacturing methods. "
    "Risk of cross-contamination with peanuts.",
])
def test_may_contain_variants(trace_sentence):
    headings = headings_of(f"Ingredients: Sugar, Salt.\n{trace_sentence}")
    assert headings.get("May contain") == "traces of peanut."


def test_sulphite_e_numbers_count_as_sulphites():
    assert "sulphites" in summary_of("Ingredients: Dried apricots, Preservative (E220).")


# ---------------------------------------------------------------------------
# Nutrition, amounts, dates, storage, warnings, diet
# ---------------------------------------------------------------------------

def test_us_nutrition_facts_panel():
    headings = headings_of(US_CRACKERS)
    nutrition = headings["Nutrition"]
    for expected in ("80 kcal", "3.5 g fat", "0.5 g saturated fat", "11 g carbohydrate", "1 g sugar",
                     "0 g fibre", "1 g protein", "135 mg sodium"):
        assert expected in nutrition
    assert headings["Serving size"].startswith("5 crackers (16g)")
    assert headings["Servings per pack"] == "8."
    assert headings["Net amount"] == "13.7 OZ."


def test_eu_nutrition_with_decimal_commas_and_kcal():
    headings = headings_of(EU_BISCUITS)
    assert "Nutrition (per 100 g)" in headings
    nutrition = headings["Nutrition (per 100 g)"]
    for expected in ("491 kcal", "21.6 g fat", "10.1 g saturated fat", "64.9 g carbohydrate",
                     "16.2 g sugar", "3.6 g fibre", "7.1 g protein", "1.23 g salt"):
        assert expected in nutrition
    assert headings["Net amount"] == "500 g."
    assert headings["Best before"] == "see top of pack."
    assert headings["May contain"] == "traces of milk."


def test_salt_in_the_ingredient_list_is_not_a_nutrition_value():
    assert find_nutrition_values("Salt 5g") == ["5 g salt"]
    assert "Nutrition" not in summary_of("Ingredients: Salt 2%, Sugar 5g sachet.")


def test_number_typos_in_nutrition_are_fixed():
    assert "10 g fat" in find_nutrition_values("Total Fat 1Og")
    assert "12 g sugar" in find_nutrition_values("Sugars 12q")


def test_pakistani_label_dates_and_halal():
    headings = headings_of(PAKISTANI_BISCUITS)
    assert headings["Expiry date"] == "April 2027."
    assert headings["Made on"] == "May 2026."
    assert "halal" in headings["Diet labels"]
    assert "E102 (tartrazine)" in headings["Additives (E-numbers)"]


def test_expired_date_is_flagged_as_important():
    lines = build_label_summary("Ingredients: Rice.\nEXP. 04/2026", today=TODAY).lines
    expiry = next(line for line in lines if line.heading == "Expiry date")
    assert "already passed" in expiry.text and expiry.is_important


@pytest.mark.parametrize("value, expected", [
    ("12/2027", (datetime.date(2027, 12, 1), True)),
    ("25/03/2027", (datetime.date(2027, 3, 25), False)),   # day/month/year
    ("03/25/2027", (datetime.date(2027, 3, 25), False)),   # US month/day/year
    ("12 MAR 2027", (datetime.date(2027, 3, 12), False)),
    ("MAR 2027", (datetime.date(2027, 3, 1), True)),
    ("2027-03-25", (datetime.date(2027, 3, 25), False)),
    ("03/04/2027", None),   # ambiguous: 3 April or March 4
    ("31/02/2027", None),   # impossible date
])
def test_parse_label_date(value, expected):
    assert parse_label_date(value) == expected


def test_date_words_do_not_match_inside_other_words():
    assert find_date_sentences(["Exported by Foods Ltd"], TODAY) == []


def test_storage_ignores_freeze_dried_ingredients_and_other_sentences():
    headings = headings_of("Ingredients: Oats, Freeze-dried Strawberries.\nStore in a cool dry place. Halal")
    assert headings["Storage"] == "Store in a cool dry place."


def test_warnings_for_phenylalanine_and_children():
    headings = headings_of(DIET_DRINK)
    assert "phenylalanine" in headings["Warning"]
    assert "Not suitable for children" in headings["Warning"]
    assert "Sugar free" not in headings.get("Allergens", "")


def test_not_suitable_for_vegetarians_is_not_a_diet_claim():
    headings = headings_of("Ingredients: Gelatine, Sugar.\nNot suitable for vegetarians.")
    assert "Diet labels" not in headings
    assert "Not suitable for vegetarians" in headings["Warning"]


def test_vegan_claim_is_reported():
    assert "vegan" in headings_of(GLUTEN_FREE_OATS)["Diet labels"]


# ---------------------------------------------------------------------------
# Whole summaries
# ---------------------------------------------------------------------------

def test_summary_lists_allergens_ingredients_and_expiry():
    summary = summary_of(CHOCOLATE_BAR)
    assert "contains milk and soy" in summary
    assert "Main ingredients: Sugar, Cocoa Butter, Milk Powder and Lecithin" in summary
    assert "Best before: December 2027" in summary
    assert "Storage:" in summary


def test_summary_of_messy_label_has_nutrition_and_allergens():
    summary = summary_of(MESSY_YOGURT)
    assert "contains milk" in summary
    assert "120 kcal" in summary
    assert "12 g sugar" in summary
    assert "Serving size:" in summary
    assert "Ingredients: Ingredients" not in summary


def test_summary_reports_traces_and_additives():
    summary = summary_of(CRISPS)
    assert "Allergens: contains milk." in summary
    assert "May contain: traces of tree nuts" in summary
    assert "E621 (monosodium glutamate)" in summary and "E330 (citric acid)" in summary
    assert "Net amount: 150 g" in summary


def test_safety_information_comes_first():
    lines = build_label_summary(CRISPS, today=TODAY).lines
    assert lines[0].heading == "Allergens" and lines[0].is_important
    assert lines[-1].heading == "Reminder"


def test_summary_handles_empty_text():
    assert summary_of("   ") == "No readable text was found."


def test_summary_of_unrecognised_text_falls_back_to_first_lines():
    summary = summary_of("Hello there\nrandom words")
    assert "Hello there" in summary


def test_long_list_mentions_how_many_more_ingredients():
    assert "Plus " in summary_of(US_CRACKERS) and "more (see Explanations)" in summary_of(US_CRACKERS)
