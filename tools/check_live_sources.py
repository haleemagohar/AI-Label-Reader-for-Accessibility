"""Checks the real web services the app depends on (needs internet).

Run from the project folder:   python tools/check_live_sources.py
Optionally give your own label photo:   python tools/check_live_sources.py C:\\path\\to\\label.jpg

It checks:
1. Wikipedia's robots.txt allows this program to read article pages.
2. The Wikipedia "E number" tables can still be scraped (the HTML has not changed).
3. Ingredient articles still give a useful first paragraph.
4. OCR.space reads text from a test image (or from your photo).

Every line starts with PASS, FAIL or INFO. Send the whole output back if anything FAILs.
"""
import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import config  # noqa: E402  (the path must be set up first)
from ocr.ocr_client import OcrError, extract_text  # noqa: E402
from scraper import wikipedia_scraper  # noqa: E402
from scraper.web_client import PoliteWebClient  # noqa: E402
from settings import load_settings, resolve_ocr_api_key  # noqa: E402

MIN_EXPECTED_ADDITIVES = 300
SAMPLE_ADDITIVES = ("E102", "E330", "E471", "E1520")
SAMPLE_ARTICLES = ("Citric acid", "Maltodextrin", "Dried sumac", "Xanthan gum")
TEST_LABEL_TEXT = ("INGREDIENTS: Sugar, Wheat Flour,", "Milk Powder, Salt.", "CONTAINS: MILK, WHEAT.")
TEST_FONT_SIZE = 48
TEST_IMAGE_SIZE = (1200, 400)
LINE_HEIGHT = 90

failures = 0


def report(passed: bool, message: str) -> None:
    global failures
    failures += 0 if passed else 1
    print(f"{'PASS' if passed else 'FAIL'}  {message}")


async def check_wikipedia() -> None:
    async with PoliteWebClient() as client:
        e_number_url = config.WIKIPEDIA_BASE_URL + config.WIKIPEDIA_E_NUMBER_PAGE
        report(await client.is_allowed(e_number_url), "robots.txt allows reading Wikipedia articles")

        table = await wikipedia_scraper.fetch_e_number_table(client)
        report(len(table) >= MIN_EXPECTED_ADDITIVES,
               f"E number tables scraped: {len(table)} additives (expected at least {MIN_EXPECTED_ADDITIVES})")
        for code in SAMPLE_ADDITIVES:
            info = table.get(code)
            report(info is not None, f"{code}: {info.name + ' / ' + info.purpose if info else 'not found'}")

        for term in SAMPLE_ARTICLES:
            summary = await wikipedia_scraper.fetch_article_summary(client, term)
            report(bool(summary), f"Article '{term}': {(summary or 'nothing found')[:110]}")


def make_test_image() -> Path:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", TEST_IMAGE_SIZE, "white")
    drawing = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arial.ttf", TEST_FONT_SIZE)
    except OSError:
        font = ImageFont.load_default(size=TEST_FONT_SIZE)
    for line_number, line in enumerate(TEST_LABEL_TEXT):
        drawing.text((40, 40 + line_number * LINE_HEIGHT), line, fill="black", font=font)
    path = Path(tempfile.gettempdir()) / "label_reader_test.png"
    image.save(path)
    return path


async def check_ocr(image_path: Path) -> None:
    api_key = resolve_ocr_api_key(load_settings())
    key_name = "the shared demo key" if api_key == config.DEMO_OCR_API_KEY else "your own key"
    print(f"INFO  OCR.space test with {key_name}, image {image_path}")
    try:
        text = await extract_text(image_path, api_key=api_key)
    except OcrError as error:
        report(False, f"OCR failed ({error.kind}): {error}")
        return
    print("INFO  OCR text:", text.replace("\n", " | ")[:300])
    if image_path.name == "label_reader_test.png":
        report("sugar" in text.lower() and "milk" in text.lower(), "OCR read the test words")
    else:
        report(bool(text.strip()), "OCR returned text for your photo")


def main() -> None:
    print(f"INFO  Python {sys.version.split()[0]}, User-Agent: {config.USER_AGENT}")
    asyncio.run(check_wikipedia())
    image_path = Path(sys.argv[1]) if len(sys.argv) > 1 else make_test_image()
    asyncio.run(check_ocr(image_path))
    print(f"\n{'ALL CHECKS PASSED' if failures == 0 else str(failures) + ' CHECK(S) FAILED'}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
