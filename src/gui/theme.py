"""Colours, fonts and screen scaling for the interface.

* Two high-contrast colour themes. Every text/background pair meets the WCAG AA
  contrast ratio of at least 4.5 : 1 (checked by an automated test).
* Fonts are tkinter "named fonts": changing their size once resizes every widget
  that uses them, which makes the text-size buttons simple.
* On Windows the app tells the system it handles display scaling itself, so text
  is sharp (not blurry) at 125 % or 150 % scaling.
"""
import logging
import sys
import tkinter as tk
from dataclasses import dataclass
from tkinter import font as tkfont

from settings import THEME_DARK, THEME_LIGHT

logger = logging.getLogger(__name__)

WCAG_AA_NORMAL_TEXT = 4.5
STANDARD_DPI = 96.0
PREFERRED_FONT_FAMILIES = ("Segoe UI", "Verdana", "DejaVu Sans", "Liberation Sans", "Arial")
HEADING_SIZE_EXTRA = 4
SMALL_SIZE_REDUCTION = 3
MIN_SMALL_SIZE = 10
PROCESS_SYSTEM_DPI_AWARE = 1


@dataclass(frozen=True)
class Palette:
    name: str
    background: str
    surface: str
    text: str
    muted_text: str
    heading: str
    button_background: str
    button_text: str
    primary_background: str
    primary_text: str
    border: str
    focus: str
    important_background: str
    important_text: str
    disabled_text: str

    def text_pairs(self) -> dict[str, tuple[str, str]]:
        """Every (foreground, background) pair the interface uses, for the contrast test."""
        return {
            "text": (self.text, self.background),
            "text on surface": (self.text, self.surface),
            "muted": (self.muted_text, self.background),
            "muted on surface": (self.muted_text, self.surface),
            "heading": (self.heading, self.background),
            "heading on surface": (self.heading, self.surface),
            "button": (self.button_text, self.button_background),
            "primary button": (self.primary_text, self.primary_background),
            "important": (self.important_text, self.important_background),
            "disabled": (self.disabled_text, self.button_background),
        }


LIGHT_PALETTE = Palette(
    name=THEME_LIGHT,
    background="#FFFFFF",
    surface="#F1F4F9",
    text="#111111",
    muted_text="#4A4F57",
    heading="#0B3D91",
    button_background="#E3E8F0",
    button_text="#111111",
    primary_background="#0B3D91",
    primary_text="#FFFFFF",
    border="#1F2937",
    focus="#C2410C",
    important_background="#FDE8E8",
    important_text="#7A0F0F",
    disabled_text="#545B66",
)

DARK_PALETTE = Palette(
    name=THEME_DARK,
    background="#000000",
    surface="#141414",
    text="#FFFFFF",
    muted_text="#C8C8C8",
    heading="#FFD400",
    button_background="#262626",
    button_text="#FFFFFF",
    primary_background="#FFD400",
    primary_text="#000000",
    border="#FFFFFF",
    focus="#00E5FF",
    important_background="#3A0000",
    important_text="#FFB4B4",
    disabled_text="#A6A6A6",
)

PALETTES = {THEME_LIGHT: LIGHT_PALETTE, THEME_DARK: DARK_PALETTE}


def relative_luminance(hex_colour: str) -> float:
    """WCAG 2 relative luminance of a colour such as '#0B3D91'."""
    channels = [int(hex_colour.lstrip("#")[index:index + 2], 16) / 255 for index in (0, 2, 4)]
    linear = [value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    red, green, blue = linear
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG contrast ratio between two colours (1.0 = none, 21.0 = black on white)."""
    lighter, darker = sorted((relative_luminance(foreground), relative_luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def enable_windows_dpi_awareness() -> None:
    """Ask Windows not to blur-stretch the window on scaled (125 %, 150 %) displays.

    Must be called before the Tk window is created. Does nothing on other systems.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(PROCESS_SYSTEM_DPI_AWARE)
    except (AttributeError, OSError):
        try:
            import ctypes

            ctypes.windll.user32.SetProcessDPIAware()  # older Windows versions
        except (AttributeError, OSError):
            logger.info("Could not enable DPI awareness", exc_info=True)


def get_scale_factor(root: tk.Misc) -> float:
    """1.0 at 100 % display scaling, 1.5 at 150 % and so on."""
    try:
        return max(1.0, root.winfo_fpixels("1i") / STANDARD_DPI)
    except tk.TclError:
        return 1.0


def choose_font_family(root: tk.Misc) -> str:
    available = set(tkfont.families(root))
    return next((family for family in PREFERRED_FONT_FAMILIES if family in available), "TkDefaultFont")


class AppFonts:
    """The four fonts of the interface, resized together."""

    def __init__(self, root: tk.Misc, base_size: int):
        family = choose_font_family(root)
        self.body = tkfont.Font(root, family=family, size=base_size)
        self.bold = tkfont.Font(root, family=family, size=base_size, weight="bold")
        self.heading = tkfont.Font(root, family=family, size=base_size + HEADING_SIZE_EXTRA, weight="bold")
        self.small = tkfont.Font(root, family=family, size=max(MIN_SMALL_SIZE, base_size - SMALL_SIZE_REDUCTION))

    def set_base_size(self, base_size: int) -> None:
        self.body.configure(size=base_size)
        self.bold.configure(size=base_size)
        self.heading.configure(size=base_size + HEADING_SIZE_EXTRA)
        self.small.configure(size=max(MIN_SMALL_SIZE, base_size - SMALL_SIZE_REDUCTION))
