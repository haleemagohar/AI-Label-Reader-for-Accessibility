"""Smoke tests that open the real window (skipped when no display is available).

OCR, web lookups, speech and message boxes are replaced by fakes, so the tests check
the interface logic: scanning, showing results, reading aloud, shortcuts and settings.
"""
import datetime
import time
import tkinter as tk

import pytest
from PIL import Image

import app_paths
from app_service import LabelReport, collect_glossary_terms
from glossary.glossary_builder import GlossaryEntry, resolve_locally
from ocr.ocr_client import OcrError
from settings import UserSettings, load_settings
from summarizer.summarizer import build_label_summary

pytestmark = pytest.mark.gui

LABEL_TEXT = "Ingredients: Sugar, Wheat Flour, Mystery Gum.\nContains: Milk.\nBest before 12/2027"
WAIT_SECONDS = 5


def make_report() -> LabelReport:
    entries, unresolved = resolve_locally(collect_glossary_terms(LABEL_TEXT))
    return LabelReport(LABEL_TEXT, build_label_summary(LABEL_TEXT, datetime.date(2026, 1, 1)), entries, unresolved)


class FakeVoice:
    spoken: list[str] = []

    def speak(self, text, words_per_minute, is_stopped, is_paused):
        FakeVoice.spoken.append(text)


@pytest.fixture
def window(monkeypatch, tmp_path):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display available for Tkinter")
    from gui import main_window

    messages: list[str] = []
    monkeypatch.setattr(main_window.messagebox, "showerror", lambda title, message, **kw: messages.append(message))
    monkeypatch.setattr(main_window.messagebox, "showinfo", lambda title, message, **kw: messages.append(message))
    FakeVoice.spoken = []
    settings = UserSettings(read_summary_automatically=True, speak_status_messages=False)
    app = main_window.LabelReaderWindow(root, settings, voice_factory=FakeVoice)
    app.test_messages = messages
    app.test_image = tmp_path / "label.png"
    Image.new("RGB", (300, 400), "white").save(app.test_image)
    yield app
    try:
        app.close()
    except tk.TclError:
        pass


def pump(app, condition, seconds=WAIT_SECONDS) -> bool:
    """Run the Tk event loop until condition() is true."""
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.root.update()
        if condition():
            return True
        time.sleep(0.01)
    return False


def box_text(box: tk.Text) -> str:
    return box.get("1.0", tk.END)


def fake_pipeline(monkeypatch, report=None, error=None):
    from gui import main_window

    async def fake_analyze(*args, **kwargs):
        if error:
            raise error
        return report or make_report()

    async def fake_online(report, **kwargs):
        return [GlossaryEntry("Mystery Gum", "A gum from the internet.", "Wikipedia")]

    monkeypatch.setattr(main_window, "analyze_label", fake_analyze)
    monkeypatch.setattr(main_window, "find_online_explanations", fake_online)


def test_scan_shows_results_adds_online_explanations_and_reads_summary(window, monkeypatch):
    fake_pipeline(monkeypatch)
    window.start_scan(window.test_image)
    assert pump(window, lambda: "Allergens" in box_text(window.summary_box))
    assert "contains milk" in box_text(window.summary_box)
    assert "Sugar" in box_text(window.glossary_box)
    assert pump(window, lambda: "Mystery Gum" in box_text(window.glossary_box))
    assert "From Wikipedia" not in box_text(window.glossary_box) and "Source: Wikipedia" in box_text(
        window.glossary_box)
    assert pump(window, lambda: any("Allergens" in text for text in FakeVoice.spoken))  # read automatically
    assert window.open_button.cget("state") == "normal"


def test_result_boxes_are_read_only(window, monkeypatch):
    fake_pipeline(monkeypatch)
    window.start_scan(window.test_image)
    assert pump(window, lambda: "Allergens" in box_text(window.summary_box))
    before = box_text(window.summary_box)
    window.summary_box.insert("1.0", "typed by accident")
    assert box_text(window.summary_box) == before


def test_ocr_error_is_shown_and_buttons_come_back(window, monkeypatch):
    fake_pipeline(monkeypatch, error=OcrError("The free shared OCR key is busy right now."))
    window.start_scan(window.test_image)
    assert pump(window, lambda: window.test_messages)
    assert "busy" in window.test_messages[0]
    assert "could not be read" in box_text(window.summary_box)
    assert window.open_button.cget("state") == "normal"


def test_keyboard_shortcuts_read_sections(window, monkeypatch):
    fake_pipeline(monkeypatch)
    window.settings.read_summary_automatically = False
    window.start_scan(window.test_image)
    assert pump(window, lambda: "Mystery Gum" in box_text(window.glossary_box))
    FakeVoice.spoken = []
    window.root.focus_force()
    window.open_button.focus_set()
    window.open_button.event_generate("<Control-Key-2>")
    assert pump(window, lambda: any("Ingredient explanations" in text for text in FakeVoice.spoken))
    assert window.notebook.index("current") == 1  # the explanations tab is shown


def test_read_before_scanning_gives_a_helpful_message(window):
    window.read_aloud("summary")
    assert "open a label photo first" in window.status_label.cget("text").lower()


def test_theme_and_text_size_change_and_are_saved(window):
    start_size = window.settings.font_size
    window.toggle_theme()
    window.change_font_size(1)
    assert window.palette.name == "dark"
    assert window.fonts.body.cget("size") == start_size + 2
    assert window.summary_box.cget("bg").lower() == "#000000"
    saved = load_settings(app_paths.get_settings_file())
    assert saved.theme == "dark" and saved.font_size == start_size + 2


def test_text_size_stops_at_the_limits(window):
    for _ in range(30):
        window.change_font_size(1)
    assert window.settings.font_size == 32
    assert "largest" in window.status_label.cget("text")


def test_spoken_status_messages_do_not_look_like_a_reading(window):
    window.settings.speak_status_messages = True
    window._announce("Please open a label photo first.")
    window._show_speech_state("finished")
    assert window.status_label.cget("text") == "Please open a label photo first."


def test_pause_button_label_follows_the_speech_state(window):
    window._show_speech_state("paused")
    assert window.pause_button.cget("text").startswith("Resume")
    window._show_speech_state("speaking")
    assert window.pause_button.cget("text").startswith("Pause")


def test_closing_saves_the_speech_speed(window):
    window.speed_scale.set(200)
    window.root.update()
    window.close()
    assert load_settings(app_paths.get_settings_file()).speech_rate == 200
