"""End-to-end tests of the image -> report pipeline with a fake OCR API and fake Wikipedia."""
import asyncio
import datetime

import httpx
import pytest
from PIL import Image

import config
from app_service import (
    LabelReport,
    add_online_explanations,
    analyze_label,
    build_report_document,
    build_speech_text,
    format_glossary,
    merge_explanations,
)
from glossary.glossary_builder import GlossaryEntry
from ocr.ocr_client import OcrError
from summarizer.summarizer import build_label_summary
from wikipedia_pages import E_NUMBER_PAGE, QUILLAIA_PAGE, WIKI

LABEL_TEXT = """Ingredients: Sugar, Glucose Syrup, Foaming agent (E999), Colour (E102).
Contains: Milk.
Best before 12/2027"""


def fake_world(fake_internet, ocr_answer=None):
    return fake_internet({
        config.OCR_API_URL: ocr_answer or {"ParsedResults": [{"ParsedText": LABEL_TEXT}]},
        WIKI + "E_number": E_NUMBER_PAGE,
        WIKI + "Quillaia_extract": QUILLAIA_PAGE,
    })


@pytest.fixture
def label_image(tmp_path):
    path = tmp_path / "label.png"
    Image.new("RGB", (400, 300), "white").save(path)
    return path


def test_full_pipeline_with_built_in_and_online_explanations(fake_internet, label_image):
    world = fake_world(fake_internet)
    report = asyncio.run(analyze_label(label_image, transport=world.transport, today=datetime.date(2026, 1, 1)))

    assert "Allergens: contains milk." in report.summary_text
    assert "E102 (tartrazine)" in report.summary_text
    assert {entry.term for entry in report.glossary} >= {"Sugar", "Glucose Syrup", "Tartrazine (E102)"}
    assert report.unexplained_terms == ["E999"]
    assert world.count("/wiki/E_number") == 1  # prefetched while OCR was running

    added = asyncio.run(add_online_explanations(report, transport=world.transport))
    assert [entry.term for entry in added] == ["Quillaia extract (E999)"]
    assert added[0].definition.endswith("Used as: foaming agent.")
    assert world.count("/wiki/E_number") == 1  # the prefetched table was reused


def test_offline_mode_makes_no_scraping_requests(fake_internet, label_image):
    world = fake_world(fake_internet)
    asyncio.run(analyze_label(label_image, look_up_online_enabled=False, transport=world.transport))
    assert world.count("wikipedia") == 0


def test_ocr_failure_is_raised_as_ocr_error(fake_internet, label_image):
    world = fake_world(fake_internet, ocr_answer=lambda request: httpx.Response(403, text="maximum number of times"))
    with pytest.raises(OcrError, match="busy"):
        asyncio.run(analyze_label(label_image, transport=world.transport))


def test_online_failure_never_loses_the_built_in_results(label_image):
    report = LabelReport("text", build_label_summary("text"), [GlossaryEntry("Sugar", "Sweet.")], ["E1520"])

    def broken(request):
        raise RuntimeError("unexpected bug in a library")

    added = asyncio.run(add_online_explanations(report, transport=httpx.MockTransport(broken)))
    assert added == [] and [entry.term for entry in report.glossary] == ["Sugar"]


def test_merge_skips_duplicates():
    report = LabelReport("text", build_label_summary("text"), [GlossaryEntry("Sugar", "Sweet.")])
    added = merge_explanations(report, [GlossaryEntry("sugar", "Again."), GlossaryEntry("Salt", "Salty."),
                                        GlossaryEntry("Salt", "Twice.")])
    assert [entry.term for entry in added] == ["Salt"]
    assert len(report.glossary) == 2


def test_format_glossary_shows_source_and_helpful_empty_message():
    text = format_glossary([GlossaryEntry("Sugar", "Sweet.", "Built-in guide")])
    assert text == "Sugar\nSweet.\n(Source: Built-in guide)"
    assert "could not be read" in format_glossary([])


def test_speech_text_sections():
    report = LabelReport("Raw label text.", build_label_summary("Ingredients: Milk."),
                         [GlossaryEntry("Sugar", "Sweet.", "Built-in guide")])
    assert build_speech_text(report, "summary").startswith("Summary.")
    assert "Sugar. Sweet." in build_speech_text(report, "explanations")
    assert "Raw label text." in build_speech_text(report, "full")
    everything = build_speech_text(report, "all")
    assert "Summary." in everything and "Ingredient explanations." in everything
    assert "Full label text." in everything
    with pytest.raises(ValueError):
        build_speech_text(report, "nonsense")


def test_report_document_has_all_three_sections():
    report = LabelReport("RAW TEXT", build_label_summary("Ingredients: Milk."), [GlossaryEntry("Milk", "Dairy.")])
    document = build_report_document(report, "photo.jpg")
    for part in ("report for photo.jpg", "SUMMARY", "contains milk", "INGREDIENT EXPLANATIONS", "Dairy.",
                 "FULL TEXT FROM THE PHOTO", "RAW TEXT"):
        assert part in document
