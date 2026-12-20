"""Finds the ingredient list and the additive codes (E-numbers) in messy OCR text.

Real labels are untidy, so this module deals with:
* OCR typos in the heading ("lngredients", "INGREDlENTS") and bilingual headings;
* lists that continue over several lines and stop at the next label section;
* US wording "Contains 2% or less of: ..." (this is still the ingredient list);
* categories such as "Emulsifier: soy lecithin" or "Emulsifiers (322, 471)";
* E-numbers written as E330, E 330, E-330, E322(i), INS 330 or just (330) after a
  category word, as on many South Asian labels.
"""
import re
from dataclasses import dataclass

from summarizer.text_tools import clean_text, tidy_capitals

MAX_INGREDIENT_LINES = 15
MIN_INGREDIENT_LENGTH = 3
MAX_INGREDIENT_LENGTH = 45
MAX_INGREDIENT_WORDS = 6
MIN_LETTERS_IN_NAME = 3
LOWEST_E_NUMBER = 100
HIGHEST_E_NUMBER = 1599

# "Ingredients", allowing common OCR mix-ups of i / l / 1 / | and e / é.
INGREDIENT_HEADING_PATTERN = re.compile(
    r"(?<![a-z])(?:[il1|]ngr[eé]d[il1|!][eé]nt[s5]?|composition)\b\s*[:.;\-]?",
    re.IGNORECASE,
)
# "contains" that starts the allergen statement, but NOT "contains 2% or less of",
# "contains permitted colours" or "contains added flavours" (those are ingredients).
_ALLERGEN_CONTAINS = (
    r"contains?\b(?!\s*(?:\d|less|not more|one or more|permitted|added|natural|nature|artificial))"
)
INGREDIENT_STOP_PATTERN = re.compile(
    rf"^\W*(?:{_ALLERGEN_CONTAINS}|may (?:also )?contain|allerg\w*|not suitable|suitable for|risk of|"
    r"nutrition\w*|typical values|"
    r"energy\b|storage|store\b|keep\b|once opened|best before|best by|use by|exp\b|expiry|"
    r"distributed|manufactured|produced|packed|directions|preparation|serving|net\b|"
    r"calories|amount per|per 100|warning|caution|made in|product of|mfg|mfd)",
    re.IGNORECASE,
)
# Sentences that often follow the ingredient list on the same line.
NON_INGREDIENT_SENTENCE_STARTS = (
    r"free (?:from|of)\b|[a-z]+[\s-]free\b|(?:not )?suitable for|halal|kosher|vegan\b|vegetarian\b|"
    r"store\b|keep\b|best before|use by|exp\b|net\b|produced|made in|manufactured|packed|"
    r"distributed|nutrition|warning|caution|directions|serving|once opened|refrigerate|"
    r"no added|no artificial|product of|certified"
)
INGREDIENT_END_PATTERN = re.compile(
    rf"\b(?:allergy advice|allergen information|allergens?\s*:|may (?:also )?contain|{_ALLERGEN_CONTAINS}\s*:)"
    rf"|[.;]\s*(?:{_ALLERGEN_CONTAINS}|{NON_INGREDIENT_SENTENCE_STARTS})",
    re.IGNORECASE,
)
ALLERGEN_BOLD_NOTE_PATTERN = re.compile(
    r"for allergens?[^.]*?(?:in bold|in capitals|in capital letters|underlined)\.?", re.IGNORECASE
)
LESS_THAN_PATTERN = re.compile(
    r"\b(?:contains?\s+)?(?:\d+(?:[.,]\d+)?\s?%\s+or less|less than\s+\d+(?:[.,]\d+)?\s?%)"
    r"(?:\s+of)?(?:\s+each of)?(?:\s+the following)?\s*:?",
    re.IGNORECASE,
)
PERCENT_PATTERN = re.compile(r"\d+(?:[.,]\d+)?\s?%")
LEADING_FILLER_PATTERN = re.compile(
    r"^(?:and|of|with|contains?|containing|including|from)\s+", re.IGNORECASE
)
NAME_CHARACTERS_PATTERN = re.compile(r"[^\W\d_][\w' &\-]*(?: \([\w' &\-]+\))?")
SINGLE_ITEM_BRACKET_PATTERN = re.compile(r"([^,;:()\[\]]*?)\s*\(([^(),;:\[\]]{1,30})\)")

# A code is 3-4 digits plus an optional letter (E160a) or Roman numeral (E322i, E500(ii)).
_CODE_SUFFIX = r"(?:([a-f])|\s?\(?\s?(i{1,3}|iv|v|vi{1,3})\s?\)?)?(?![a-z0-9])"
E_NUMBER_PATTERN = re.compile(
    rf"\bE[\s\-]?(\d{{3,4}}){_CODE_SUFFIX}(?!\s?(?:k?g|m?l|cl)\b)", re.IGNORECASE
)
INS_NUMBER_PATTERN = re.compile(rf"\bINS\s*:?\s*(\d{{3,4}}){_CODE_SUFFIX}", re.IGNORECASE)
ADDITIVE_CATEGORY_ALTERNATIVES = (
    r"emulsifiers?|stabili[sz]ers?|acidity regulators?|preservatives?|antioxidants?|"
    r"colou?rs?|colou?rings?|flavou?r enhancers?|raising agents?|leavening agents?|"
    r"sweeteners?|thickeners?|gelling agents?|humectants?|anti-?caking agents?|"
    r"glazing agents?|firming agents?|acids?|improvers?|flour treatment agents?|"
    r"(?:anti-?)?foaming agents?|sequestrants?|carriers?"
)
CATEGORY_CODES_PATTERN = re.compile(
    rf"\b(?:{ADDITIVE_CATEGORY_ALTERNATIVES})\s*[(:]\s*"
    r"((?:\d{3,4}(?:[a-f]|\s?\(?[ivx]{1,4}\)?)?\s*(?:,|&|and|/)?\s*)+)",
    re.IGNORECASE,
)
BARE_CODE_PATTERN = re.compile(rf"(\d{{3,4}}){_CODE_SUFFIX}", re.IGNORECASE)

# Words that name a group of ingredients rather than an ingredient (compared in singular).
CATEGORY_SINGULARS = {
    "emulsifier", "stabiliser", "stabilizer", "acidity regulator", "acid", "preservative",
    "antioxidant", "colour", "color", "food colour", "food color", "natural colour",
    "permitted colour", "permitted natural colour", "permitted synthetic colour",
    "permitted synthetic food colour", "synthetic food colour", "colouring", "coloring",
    "flavour enhancer", "flavor enhancer", "raising agent", "leavening agent", "leavening",
    "sweetener", "artificial sweetener", "thickener", "thickening agent", "gelling agent",
    "firming agent", "humectant", "anti-caking agent", "anticaking agent", "glazing agent",
    "flour treatment agent", "bulking agent", "improver", "dough conditioner", "vitamin",
    "foaming agent", "anti-foaming agent", "antifoaming agent", "carrier", "sequestrant",
    "propellant", "packaging gas", "colour retention agent", "modified starch agent",
    "mineral", "vitamins and mineral", "and", "or", "contain", "of", "less than",
    "the following", "each of the following", "ingredient", "ingredients",
}


@dataclass(frozen=True)
class IngredientList:
    """The ingredient section of a label: its text and the line numbers it used."""
    text: str
    first_line: int = -1
    last_line: int = -1

    @property
    def found(self) -> bool:
        return bool(self.text)


def join_broken_lines(parts: list[str]) -> str:
    """Join lines; 'Wheat Flo-' + 'ur, Sugar' becomes 'Wheat Flour, Sugar'."""
    joined = ""
    for part in parts:
        if joined.endswith("-") and part[:1].islower():
            joined = joined[:-1] + part
        else:
            joined = f"{joined} {part}" if joined else part
    return joined


def find_ingredient_list(raw_text: str) -> IngredientList:
    """Return the ingredient list as one string, even if OCR split it over lines."""
    lines = clean_text(raw_text).splitlines()
    for index, line in enumerate(lines):
        heading = INGREDIENT_HEADING_PATTERN.search(line)
        if heading:
            start_index = index
            break
    else:
        return IngredientList("")

    parts = [lines[start_index][heading.end():]]
    last_index = start_index
    for offset, following_line in enumerate(lines[start_index + 1:][:MAX_INGREDIENT_LINES], start=1):
        if INGREDIENT_STOP_PATTERN.match(following_line):
            break
        # A list that already ended with "." followed by a line without commas is a new section.
        if parts[-1].rstrip().endswith(".") and "," not in following_line:
            break
        parts.append(following_line)
        last_index = start_index + offset

    block = join_broken_lines(parts)
    block = ALLERGEN_BOLD_NOTE_PATTERN.sub(" ", block)
    while True:  # drop repeated or bilingual headings: "Ingredients: Ingrédients:"
        repeated = INGREDIENT_HEADING_PATTERN.match(block.lstrip(" :./"))
        if not repeated:
            break
        block = block.lstrip(" :./")[repeated.end():]
    block = INGREDIENT_END_PATTERN.split(block)[0]
    return IngredientList(block.strip(" .:;"), start_index, last_index)


def _is_category_word(lowered_name: str) -> bool:
    singular = lowered_name[:-1] if lowered_name.endswith("s") else lowered_name
    return lowered_name in CATEGORY_SINGULARS or singular in CATEGORY_SINGULARS


def _clean_name(part: str) -> str:
    name = re.sub(r"\s+", " ", part).replace(KEPT_OPEN, "(").replace(KEPT_CLOSE, ")")
    name = name.strip(" .:-_/*†‡'\"")
    name = LEADING_FILLER_PATTERN.sub("", name)
    return tidy_capitals(name)


def _is_valid_name(name: str) -> bool:
    letters = sum(character.isalpha() for character in name)
    return (
        MIN_INGREDIENT_LENGTH <= len(name) <= MAX_INGREDIENT_LENGTH
        and len(name.split()) <= MAX_INGREDIENT_WORDS
        and letters >= MIN_LETTERS_IN_NAME
        and NAME_CHARACTERS_PATTERN.fullmatch(name) is not None
        and not _is_category_word(name.lower())
    )


KEPT_OPEN, KEPT_CLOSE = "\u27e8", "\u27e9"  # placeholders that survive the bracket flattening


def _keep_single_item_bracket(match: re.Match) -> str:
    """'Vegetable Oil (Palm)' stays one ingredient; 'Emulsifier (Lecithin)' becomes 'Lecithin'."""
    outer, inner = match.group(1).strip(), match.group(2).strip()
    if not inner:
        return f" {outer}"
    if not outer or _is_category_word(outer.lower()):
        return f" {inner}"
    return f" {outer} {KEPT_OPEN}{inner}{KEPT_CLOSE}"


def split_ingredient_names(block: str, limit: int) -> list[str]:
    """Split an ingredient block into clean, distinct ingredient names."""
    text = LESS_THAN_PATTERN.sub(",", block)
    text = PERCENT_PATTERN.sub(" ", text)
    text = E_NUMBER_PATTERN.sub(" ", text)
    text = INS_NUMBER_PATTERN.sub(" ", text)
    text = re.sub(r"\(\s*\)", " ", text)  # "(6%)" became "()" once the percentage was removed
    text = SINGLE_ITEM_BRACKET_PATTERN.sub(_keep_single_item_bracket, text)
    text = re.sub(r"[()\[\]{}]", ",", text)  # flatten lists of sub-ingredients; fixes unclosed brackets
    parts = re.split(r"[,;:•·●*|]|\s-\s|\.(?=\s|$)", text)

    names: list[str] = []
    seen: set[str] = set()
    for part in parts:
        name = _clean_name(part)
        if _is_valid_name(name) and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
            if len(names) >= limit:
                break
    return names


def extract_ingredients(raw_text: str, limit: int) -> list[str]:
    """Return up to `limit` ingredient names found on the label, in label order."""
    return split_ingredient_names(find_ingredient_list(raw_text).text, limit)


def _format_code(digits: str, letter: str = "", roman: str = "") -> str:
    """('322', '', 'i') -> 'E322(i)';  ('160', 'a', '') -> 'E160a'."""
    return f"E{digits}{(letter or '').lower()}{('(' + roman.lower() + ')') if roman else ''}"


def find_e_numbers(raw_text: str, limit: int) -> list[str]:
    """Return distinct additive codes (E330, E322(i), E160a ...) in the order they appear."""
    found: list[tuple[int, str]] = []
    for match in E_NUMBER_PATTERN.finditer(raw_text):
        found.append((match.start(), _format_code(*match.groups(default=""))))
    for match in INS_NUMBER_PATTERN.finditer(raw_text):
        found.append((match.start(), _format_code(*match.groups(default=""))))
    for match in CATEGORY_CODES_PATTERN.finditer(raw_text):
        for code_match in BARE_CODE_PATTERN.finditer(match.group(1)):
            position = match.start(1) + code_match.start()
            found.append((position, _format_code(*code_match.groups(default=""))))

    codes: list[str] = []
    for _position, code in sorted(found):
        number = int(re.match(r"E(\d+)", code).group(1))
        if LOWEST_E_NUMBER <= number <= HIGHEST_E_NUMBER and code not in codes:
            codes.append(code)
            if len(codes) >= limit:
                break
    return codes
