"""Finds the other useful facts on a label: nutrition, amounts, dates, storage, warnings.

Each `find_...` function looks at the label text and returns a short plain sentence,
or None when the fact is not on the label.
"""
import datetime
import re
from typing import Optional

from summarizer.text_tools import join_words, normalise_decimal, shorten, split_sentences

MAX_FACT_LENGTH = 110
MAX_STORAGE_LINES = 2
MAX_WARNING_LINES = 3
NUMBER = r"(\d+(?:[.,]\d+)?)"
GAP = r"[^\d\n]{0,15}?"  # up to 15 non-digit characters between a name and its number
TWO_DIGIT_YEAR_BASE = 2000
MONTHS_PER_YEAR = 12
MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June", "July",
    "August", "September", "October", "November", "December",
)
MONTH_LOOKUP = {name[:3].lower(): index for index, name in enumerate(MONTH_NAMES, start=1)}

# (name in the summary, unit, patterns tried in order). The first match wins.
NUTRIENT_RULES = (
    ("energy", "kcal", (rf"{NUMBER}\s?kcal\b",
                        rf"\bcalories\b(?!\s+from){GAP}{NUMBER}(?![ \t]?%)\b")),
    ("fat", "g", (rf"\btotal\s+fat\b{GAP}{NUMBER}\s?g\b",
                  rf"(?<!saturated\s)(?<!trans\s)\bfats?\b{GAP}{NUMBER}\s?g\b")),
    ("saturated fat", "g", (rf"\bsaturate[sd]?(?:\s+fat)?\b{GAP}{NUMBER}\s?g\b",)),
    ("carbohydrate", "g", (rf"\b(?:total\s+)?carbohydrates?\b{GAP}{NUMBER}\s?g\b",)),
    ("sugar", "g", (rf"\btotal\s+sugars?\b{GAP}{NUMBER}\s?g\b",
                    rf"(?<!added\s)\bsugars?\b{GAP}{NUMBER}\s?g\b")),
    ("fibre", "g", (rf"\b(?:dietary\s+)?fib(?:re|er)\b{GAP}{NUMBER}\s?g\b",)),
    ("protein", "g", (rf"\bproteins?\b{GAP}{NUMBER}\s?g\b",)),
    ("salt", "g", (rf"\bsalt\b{GAP}{NUMBER}\s?g\b",)),
    ("sodium", "mg", (rf"\bsodium\b{GAP}{NUMBER}\s?mg\b",)),
)
_COMPILED_NUTRIENT_RULES = tuple(
    (name, unit, tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns))
    for name, unit, patterns in NUTRIENT_RULES
)
PER_100_PATTERN = re.compile(r"\bper\s*100\s?(g|ml)\b|\b100\s?(g|ml)\b", re.IGNORECASE)

UNITS = r"(?:kg|g|mg|ml|l|cl|fl\.?\s?oz|oz|lbs?)"
NET_AMOUNT_PATTERNS = (
    re.compile(rf"\bnet{{1,2}}\.?\s*(?:wt|weight|contents?|qty|quantity|mass|vol(?:ume)?)?\b\.?\s*:?\s*"
               rf"(\d[\d.,]*\s?{UNITS})\b", re.IGNORECASE),
    re.compile(rf"(\d[\d.,]*\s?{UNITS})\s?℮", re.IGNORECASE),
    re.compile(rf"℮\s?(\d[\d.,]*\s?{UNITS})\b", re.IGNORECASE),
)
SERVING_SIZE_PATTERN = re.compile(r"\bserving\s+size\b\s*:?\s*(.+)", re.IGNORECASE)
_PER_PACK = r"(?:servings?|portions?)\s+per\s+(?:container|pack|package|packet|bag|box)\b"
SERVINGS_PER_PACK_PATTERN = re.compile(
    rf"\b{_PER_PACK}\D{{0,10}}(\d+)|\b(\d+)\s+{_PER_PACK}", re.IGNORECASE
)
PER_PORTION_LINE_PATTERN = re.compile(r"^\W*per\s+(?!100\s?(?:g|ml))(.+)", re.IGNORECASE)

DATE_LABELS = (
    ("Best before", r"best\s+before(?:\s+end)?|bbe|bb\b"),
    ("Best by", r"best\s+by"),
    ("Use by", r"use\s+by"),
    ("Expiry date", r"exp(?:iry|iration|ires)?(?:\s+date)?\.?|expiry"),
    ("Made on", r"mfg\.?(?:\s+date)?|mfd\.?|manufactured\s+on|date\s+of\s+manufacture|"
                r"packed\s+on|pkd\.?|production\s+date"),
)
DATE_VALUE_PATTERN = re.compile(
    r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{1,2}[./-]\d{4}|\d{1,2}\s?[a-z]{3,9}\.?\s?\d{2,4}|"
    r"[a-z]{3,9}\.?\s?\d{4}|\d{4}[./-]\d{1,2}[./-]\d{1,2})\b",
    re.IGNORECASE,
)
SEE_PACK_PATTERN = re.compile(r"\bsee\b[^.\n]{0,40}", re.IGNORECASE)

STORAGE_PATTERN = re.compile(
    r"\b(?:store|storage|refrigerat\w*|keep\s+(?:in|cool|dry|refrigerated|frozen|chilled|away)|"
    r"once opened|after opening|consume within|do not (?:re)?freeze|suitable for (?:home )?freezing|"
    r"keep frozen|defrost)\b",
    re.IGNORECASE,
)
WARNING_PATTERN = re.compile(
    r"\b(?:warning|caution|keep out of (?:the )?reach|choking|not suitable for|"
    r"not recommended for|phenylalanine|laxative|high caffeine|caffeine content|"
    r"pregnant|breast.?feeding|adverse effect on activity|contains alcohol|do not exceed)\b",
    re.IGNORECASE,
)
HALAL_PATTERN = re.compile(r"\bhalal\b", re.IGNORECASE)
VEGAN_PATTERN = re.compile(r"\bvegans?\b", re.IGNORECASE)
VEGETARIAN_PATTERN = re.compile(r"\bvegetarians?\b", re.IGNORECASE)
NOT_SUITABLE_PATTERN = re.compile(r"\bnot suitable for (?:vegans?|vegetarians?)(?: or (?:vegans?|vegetarians?))?",
                                  re.IGNORECASE)


# ---------- nutrition ----------

def fix_number_typos(text: str) -> str:
    """Common OCR slips in numbers: 'O' for zero, 'q' or '9' after a number for 'g'."""
    text = re.sub(r"(?<=\d)[oO](?=\d|\s?g\b)", "0", text)
    text = re.sub(r"(?<=\d)\s?q\b", "g", text)
    return text


def find_nutrition_values(text: str) -> list[str]:
    """Return phrases such as '250 kcal energy' or '12.5 g fat' in a fixed order."""
    text = fix_number_typos(text)
    values = []
    for name, unit, patterns in _COMPILED_NUTRIENT_RULES:
        for pattern in patterns:
            match = pattern.search(text)
            if match:
                amount = normalise_decimal(match.group(1))
                values.append(f"{amount} kcal" if name == "energy" else f"{amount} {unit} {name}")
                break
    return values


def find_nutrition_sentence(text: str) -> Optional[str]:
    values = find_nutrition_values(text)
    if not values:
        return None
    basis_match = PER_100_PATTERN.search(text)
    basis = f" (per 100 {(basis_match.group(1) or basis_match.group(2)).lower()})" if basis_match else ""
    return f"Nutrition{basis}: {', '.join(values)}."


# ---------- amounts ----------

def find_amount_sentences(lines: list[str], text: str) -> list[str]:
    """Net amount, serving size and servings per pack, when printed."""
    sentences = []
    for pattern in NET_AMOUNT_PATTERNS:
        match = pattern.search(text)
        if match:
            sentences.append(f"Net amount: {match.group(1).strip()}.")
            break

    serving = next((SERVING_SIZE_PATTERN.search(line) for line in lines if SERVING_SIZE_PATTERN.search(line)), None)
    if serving is None:
        serving = next((PER_PORTION_LINE_PATTERN.match(line) for line in lines
                        if PER_PORTION_LINE_PATTERN.match(line)), None)
    if serving:
        sentences.append(f"Serving size: {shorten(serving.group(1), MAX_FACT_LENGTH).rstrip('.')}.")

    servings = SERVINGS_PER_PACK_PATTERN.search(text)
    if servings:
        sentences.append(f"Servings per pack: {servings.group(1) or servings.group(2)}.")
    return sentences


# ---------- dates ----------

def _expand_year(year: int) -> int:
    return year + TWO_DIGIT_YEAR_BASE if year < 100 else year


def parse_label_date(value: str) -> Optional[tuple[datetime.date, bool]]:
    """Return (date, is_month_only) when the date is unambiguous, otherwise None.

    '03/04/2027' is skipped because it could be 3 April or March 4. Dates such as
    '12/2027', '25/03/2027' and '12 MAR 2027' are clear.
    """
    cleaned = value.strip().lower().replace(".", "/").replace("-", "/")
    parts = re.split(r"[/\s]+", cleaned)
    try:
        if len(parts) == 2 and parts[0][:3] in MONTH_LOOKUP:  # "mar 2027"
            return datetime.date(_expand_year(int(parts[1])), MONTH_LOOKUP[parts[0][:3]], 1), True
        if len(parts) == 2:  # "12/2027"
            month, year = int(parts[0]), int(parts[1])
            if year >= 100 or len(parts[1]) == 4:
                return datetime.date(_expand_year(year), month, 1), True
            return None
        if len(parts) == 3 and parts[1][:3] in MONTH_LOOKUP:  # "12 mar 2027"
            return datetime.date(_expand_year(int(parts[2])), MONTH_LOOKUP[parts[1][:3]], int(parts[0])), False
        if len(parts) == 3 and len(parts[0]) == 4:  # "2027/03/25"
            return datetime.date(int(parts[0]), int(parts[1]), int(parts[2])), False
        if len(parts) == 3:
            first, second, year = int(parts[0]), int(parts[1]), _expand_year(int(parts[2]))
            if first > MONTHS_PER_YEAR >= second:
                return datetime.date(year, second, first), False  # day/month/year
            if second > MONTHS_PER_YEAR >= first:
                return datetime.date(year, first, second), False  # US month/day/year
    except ValueError:  # impossible dates such as 31/02/2027
        return None
    return None


def describe_date(value: str, today: datetime.date, check_if_passed: bool = True) -> str:
    """Spell the date out ('December 2027') and say whether it has passed."""
    parsed = parse_label_date(value)
    if parsed is None:
        return value
    date, is_month_only = parsed
    spoken = (f"{MONTH_NAMES[date.month - 1]} {date.year}" if is_month_only
              else f"{date.day} {MONTH_NAMES[date.month - 1]} {date.year}")
    if not check_if_passed:
        return spoken
    has_passed = (date.year, date.month) < (today.year, today.month) if is_month_only else date < today
    return f"{spoken} - this date has already passed" if has_passed else spoken


def find_date_sentences(lines: list[str], today: Optional[datetime.date] = None) -> list[str]:
    """Best-before / use-by / expiry and manufacture dates, spelled out clearly."""
    today = today or datetime.date.today()
    sentences = []
    text = "\n".join(lines)
    for heading, label_pattern in DATE_LABELS:
        match = re.search(rf"\b(?:{label_pattern})(?!\w)(?:\s*date)?\s*[:.]?\s*(.{{0,40}})", text, re.IGNORECASE)
        if not match:
            continue
        following = match.group(1)
        date_match = DATE_VALUE_PATTERN.search(following)
        if date_match:
            value = describe_date(date_match.group(1), today, check_if_passed=heading != "Made on")
        else:
            see_match = SEE_PACK_PATTERN.search(following)
            value = see_match.group(0).strip(" .") if see_match else "printed elsewhere on the pack"
        sentences.append(f"{heading}: {value}.")
    return sentences


# ---------- storage, warnings, diet ----------

def find_matching_sentences(lines: list[str], pattern: re.Pattern, limit: int) -> list[str]:
    """Sentences (not whole lines) that match, so unrelated text on the same line is left out."""
    matches: list[str] = []
    for line in lines:
        for sentence in split_sentences(line):
            if pattern.search(sentence):
                short_sentence = shorten(sentence, MAX_FACT_LENGTH).strip(" .")
                if short_sentence not in matches:
                    matches.append(short_sentence)
            if len(matches) >= limit:
                return matches
    return matches


def find_storage_sentence(lines: list[str]) -> Optional[str]:
    found = find_matching_sentences(lines, STORAGE_PATTERN, MAX_STORAGE_LINES)
    return f"Storage: {'. '.join(found)}." if found else None


def find_warning_sentence(lines: list[str]) -> Optional[str]:
    found = find_matching_sentences(lines, WARNING_PATTERN, MAX_WARNING_LINES)
    return f"Warning: {'. '.join(found)}." if found else None


def find_diet_sentence(text: str) -> Optional[str]:
    """Halal / vegan / vegetarian claims ('not suitable for vegetarians' is a warning, not a claim)."""
    text = NOT_SUITABLE_PATTERN.sub(" ", text)
    claims = []
    if HALAL_PATTERN.search(text):
        claims.append("halal")
    if VEGAN_PATTERN.search(text):
        claims.append("vegan")
    elif VEGETARIAN_PATTERN.search(text):
        claims.append("vegetarian")
    return f"Diet labels: the label mentions {join_words(claims)}." if claims else None
