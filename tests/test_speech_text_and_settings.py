"""Tests for speech text preparation, user settings and the colour themes."""
import json

import pytest

import config
from gui.theme import PALETTES, WCAG_AA_NORMAL_TEXT, contrast_ratio
from settings import UserSettings, load_settings, resolve_ocr_api_key, save_settings
from tts.speech_text import prepare_for_speech, split_into_chunks


# ---------- speech text ----------

@pytest.mark.parametrize("text, expected", [
    ("Fat 12g", "Fat 12 grams"),
    ("Sodium 60mg", "Sodium 60 milligrams"),
    ("Energy 250kcal", "Energy 250 kilocalories"),
    ("Net 500 ml", "Net 500 millilitres"),
    ("Per 1/2 cup", "Per half cup"),
    ("Best before 12/2027", "Best before December 2027"),
    ("Additive E330", "Additive E 330"),
    ("Salt & Pepper", "Salt and Pepper"),
    ("INGREDIENTS: MSG", "ingredients: MSG"),
    ("Cocoa 12%", "Cocoa 12 percent"),
    ("• Sugar •", "Sugar"),
])
def test_prepare_for_speech(text, expected):
    assert prepare_for_speech(text) == expected


def test_dates_that_are_not_month_year_are_left_alone():
    assert prepare_for_speech("25/03/2027") == "25/03/2027"


def test_chunks_are_short_and_skip_symbols():
    chunks = split_into_chunks("First sentence. Second one!\n• \n" + "word, " * 100, max_length=60)
    assert chunks[:2] == ["First sentence.", "Second one!"]
    assert all(len(chunk) <= 60 for chunk in chunks)
    assert "•" not in chunks


# ---------- settings ----------

def test_missing_settings_file_gives_defaults(tmp_path):
    assert load_settings(tmp_path / "none.json") == UserSettings()


@pytest.mark.parametrize("content", ["", "{broken", "[1, 2, 3]", '{"font_size": "huge"}'])
def test_damaged_settings_file_gives_defaults(tmp_path, content):
    path = tmp_path / "settings.json"
    path.write_text(content)
    assert load_settings(path) == UserSettings()


def test_out_of_range_values_are_clamped_and_unknown_keys_ignored(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"font_size": 999, "speech_rate": 1, "theme": "purple", "unknown": True}))
    settings = load_settings(path)
    assert settings.font_size == config.MAX_FONT_SIZE
    assert settings.speech_rate == config.MIN_SPEECH_RATE
    assert settings.theme == "light"


def test_settings_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    original = UserSettings(theme="dark", font_size=20, speech_rate=200, read_summary_automatically=False,
                            ocr_api_key="abc")
    assert save_settings(original, path)
    assert load_settings(path) == original
    assert not path.with_suffix(".tmp").exists()


def test_saving_into_a_missing_folder_fails_safely(tmp_path):
    assert save_settings(UserSettings(), tmp_path / "missing" / "folder" / "settings.json") is False


def test_api_key_order_own_key_then_environment_then_demo(monkeypatch):
    assert resolve_ocr_api_key(UserSettings()) == config.DEMO_OCR_API_KEY
    monkeypatch.setenv(config.OCR_API_KEY_ENV_VARIABLE, "from-environment")
    assert resolve_ocr_api_key(UserSettings()) == "from-environment"
    assert resolve_ocr_api_key(UserSettings(ocr_api_key="own-key")) == "own-key"


# ---------- colour themes ----------

@pytest.mark.parametrize("theme_name", sorted(PALETTES))
def test_every_colour_pair_meets_wcag_aa_contrast(theme_name):
    for pair_name, (foreground, background) in PALETTES[theme_name].text_pairs().items():
        ratio = contrast_ratio(foreground, background)
        assert ratio >= WCAG_AA_NORMAL_TEXT, f"{theme_name} {pair_name}: {ratio:.2f}"


def test_contrast_ratio_known_values():
    assert round(contrast_ratio("#000000", "#FFFFFF"), 1) == 21.0
    assert round(contrast_ratio("#FFFFFF", "#FFFFFF"), 1) == 1.0
