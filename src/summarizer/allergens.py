"""Finds allergens on a label: definite ones, possible traces, and "free from" claims.

Safety rules used here:
* When in doubt, report an allergen rather than hide it (a false alarm is safer
  than a missed allergen).
* If the ingredient list cannot be found, the whole text is searched instead.
* "Free from milk" is a claim, not an allergen. But "lactose-free" does NOT mean
  milk-free, so lactose is never treated as a "free from milk" claim.
* If a "free from" claim and an allergen word both appear, both are reported.
"""
import re
from dataclasses import dataclass, field

from summarizer.text_tools import split_sentences

ALLERGEN_PATTERNS = {
    "milk": r"milk|dairy|whey|caseinates?|casein|lactose|butter|buttermilk|cream|cheese|"
            r"yog(?:h)?urt|ghee|curds?|lactalbumin|milk solids",
    "egg": r"eggs?|albumen|egg whites?|egg yolks?|ovalbumin|lysozyme",
    "peanut": r"peanuts?|groundnuts?|arachis",
    "tree nuts": r"nuts?|almonds?|hazelnuts?|cashews?|walnuts?|pecans?|pistachios?|"
                 r"macadamias?|brazil nuts?|pine nuts?",
    "soy": r"soy|soya|soybeans?|soja|edamame|tofu",
    "wheat": r"wheat|spelt|kamut|durum|semolina|couscous|bulgur",
    "gluten": r"gluten|barley|rye|oats?|malt",
    "fish": r"fish|anchov(?:y|ies)|tuna|salmon|cod|sardines?|mackerel",
    "crustaceans": r"crustaceans?|shellfish|shrimps?|prawns?|crabs?|lobsters?|crayfish",
    "molluscs": r"molluscs?|mollusks?|squid|mussels?|oysters?|clams?|scallops?|octopus",
    "sesame": r"sesame|tahini|tahina",
    "mustard": r"mustard",
    "celery": r"celery|celeriac",
    "lupin": r"lupine?",
    "sulphites": r"sul(?:ph|f)ites?|sul(?:ph|f)ur dioxide|metabisul(?:ph|f)ites?|E\s?-?22[0-8]",
}
_COMPILED_ALLERGENS = {
    name: re.compile(rf"\b(?:{pattern})\b", re.IGNORECASE) for name, pattern in ALLERGEN_PATTERNS.items()
}

# Phrases that contain an allergen word but are not that allergen.
FALSE_FRIENDS = (
    (r"coconut (?:milk|cream)", "coconut drink"),
    (r"(?:cocoa|cacao|shea|mango) butter", "plant fat"),
    (r"peanut butter", "peanut spread"),
    (r"(?:nut|almond|cashew) butter", "nut spread"),
    (r"(?:almond|oat|rice|soy|soya|cashew|hemp) milk", lambda match: match.group(0).split()[0] + " drink"),
    (r"cream of tartar", "tartar"),
    (r"milk thistle", "thistle"),
    (r"butter\s?nut", "squash"),
)
TRACE_PATTERN = re.compile(
    r"may contain|may also contain|traces? of|cross.?contamination|cannot guarantee|"
    r"not suitable for (?:people|those|anyone|customers) with[^.]*allerg|manufacturing methods|"
    r"(?:made|produced|manufactured|processed|packed|prepared) (?:in|on|using)\b[^.]*?"
    r"(?:factory|facility|site|kitchen|premises|equipment|lines?)|also handles|handles? (?:nuts|milk|peanuts)",
    re.IGNORECASE,
)
FREE_FROM_PATTERNS = (
    re.compile(r"\bfree (?:from|of)\s*:?\s*([^.;\n]{1,80})", re.IGNORECASE),
    re.compile(r"\b(?:contains no|does not contain|no added)\s+([^.;\n]{1,60})", re.IGNORECASE),
    re.compile(r"\b([a-z]+)[\s-]free\b", re.IGNORECASE),
)
STATEMENT_PATTERN = re.compile(r"\bcontains?\b|\ballerg", re.IGNORECASE)
LACTOSE_PATTERN = re.compile(r"\blactose\b", re.IGNORECASE)


@dataclass
class AllergenReport:
    contains: list[str] = field(default_factory=list)
    may_contain: list[str] = field(default_factory=list)
    free_from: list[str] = field(default_factory=list)
    conflicts: dict[str, str] = field(default_factory=dict)  # allergen -> word that appeared
    searched_whole_text: bool = False


def neutralise_false_friends(text: str) -> str:
    """Replace phrases such as 'coconut milk' so they do not count as milk."""
    for pattern, replacement in FALSE_FRIENDS:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


def find_allergen_words(text: str) -> dict[str, str]:
    """Return {allergen: first matching word} for every allergen mentioned in text."""
    text = neutralise_false_friends(text)
    found: dict[str, str] = {}
    for allergen, pattern in _COMPILED_ALLERGENS.items():
        match = pattern.search(text)
        if match:
            found[allergen] = match.group(0).lower()
    return found


def find_allergens(text: str) -> list[str]:
    """Return the allergen names mentioned in the text, in a fixed order."""
    return list(find_allergen_words(text))


def extract_free_from_claims(text: str) -> tuple[list[str], str]:
    """Return (allergens the label says it is free from, text with those claims removed)."""
    claimed: list[str] = []
    remaining = text
    for pattern in FREE_FROM_PATTERNS:
        for match in pattern.finditer(text):
            claim_words = LACTOSE_PATTERN.sub(" ", match.group(1))  # lactose-free is not milk-free
            for allergen in find_allergens(claim_words):
                if allergen not in claimed:
                    claimed.append(allergen)
            remaining = remaining.replace(match.group(0), " ")
    return claimed, remaining


def build_allergen_report(lines: list[str], ingredient_text: str) -> AllergenReport:
    """Classify every allergen mention on the label."""
    sentences = [sentence for line in lines for sentence in split_sentences(line)]
    trace_sentences = [item for item in sentences if TRACE_PATTERN.search(item)]
    other_sentences = [item for item in sentences if item not in trace_sentences]

    free_from, _ = extract_free_from_claims(" ".join(sentences))
    statements = [item for item in other_sentences if STATEMENT_PATTERN.search(item)]
    _, statement_text = extract_free_from_claims(" ".join(statements))
    _, ingredient_text = extract_free_from_claims(ingredient_text)

    report = AllergenReport(free_from=free_from)
    if ingredient_text.strip():
        presence_text = f"{statement_text} {ingredient_text}"
    else:  # no ingredient list found: search everything so nothing is missed
        _, presence_text = extract_free_from_claims(" ".join(other_sentences))
        report.searched_whole_text = True

    present = find_allergen_words(presence_text)
    if "wheat" in present and "gluten" not in present:
        present["gluten"] = "wheat"  # wheat always contains gluten
    for allergen, word in present.items():
        if allergen in free_from:
            report.conflicts[allergen] = word
        else:
            report.contains.append(allergen)

    trace_words = find_allergens(" ".join(trace_sentences))
    report.may_contain = [item for item in trace_words if item not in report.contains]
    return report
