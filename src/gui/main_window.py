"""The main window of the AI Label Reader (Tkinter).

Accessibility features:
* large, resizable text (Ctrl+Plus / Ctrl+Minus) and two high-contrast themes;
* everything works from the keyboard: shortcuts, Tab order, a visible focus ring,
  and a standard menu bar (Alt key) that Windows screen readers can read;
* results are read aloud, and so are status and error messages (can be switched off);
* allergen and warning lines are highlighted and listed first;
* the result boxes are read-only, so text cannot be deleted by accident.

Threads: Tkinter may only be used from the main thread. Background work (OCR,
web scraping, speech) never touches widgets directly. It puts small jobs on
`self._ui_jobs` (a thread-safe queue) and the main thread runs them every 50 ms.
"""
import asyncio
import logging
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Callable, Optional

from PIL import Image, ImageGrab, ImageOps, ImageTk

import app_paths
import config
from app_service import (
    SECTION_EVERYTHING,
    SECTION_EXPLANATIONS,
    SECTION_FULL_TEXT,
    SECTION_SUMMARY,
    LabelReport,
    analyze_label,
    build_report_document,
    build_speech_text,
    create_scrape_cache,
    find_online_explanations,
    merge_explanations,
    NO_EXPLANATIONS_MESSAGE,
)
from glossary.glossary_builder import GlossaryEntry
from gui.theme import PALETTES, AppFonts, Palette, get_scale_factor
from gui.widgets import ScrollableFrame
from ocr.ocr_client import OcrError
from settings import THEME_DARK, THEME_LIGHT, UserSettings, clamp, resolve_ocr_api_key, save_settings
from tts.speaker import (
    STATE_ERROR,
    STATE_FINISHED,
    STATE_PAUSED,
    STATE_SPEAKING,
    STATE_STOPPED,
    Speaker,
)

logger = logging.getLogger(__name__)

UI_POLL_MILLISECONDS = 50
PREVIEW_RESIZE_DELAY_MILLISECONDS = 120
PREVIEW_PADDING_PIXELS = 12
MIN_PREVIEW_PIXELS = 40
MIN_LEFT_PANEL_WIDTH = 250
LEFT_PANEL_SHARE = 0.30  # the left panel takes about 30 % of the window width ...
MAX_LEFT_PANEL_SHARE = 0.42  # ... and never more than 42 %
BUTTON_TEXT_MARGIN = 70  # room for button padding and the scrollbar when wrapping labels
LAYOUT_DELAY_MILLISECONDS = 80
PREVIEW_HEIGHT = 140
RESULT_BOX_LINES = 4  # small request: the boxes grow to fill the window instead
MIN_WINDOW_SIZE = (780, 540)
FALLBACK_WINDOW_SIZE = (1200, 800)
SCREEN_FILL_RATIO = 0.9
FOCUS_RING_PIXELS = 3
BORDER_PIXELS = 2
PADDING = 10
TEXT_LINE_SPACING = 6
TAB_INDEX = {SECTION_SUMMARY: 0, SECTION_EXPLANATIONS: 1, SECTION_FULL_TEXT: 2}
PASTED_IMAGE_NAME = "pasted_label.png"
IMPORTANT_MARK = "\u26a0 "  # warning sign shown before allergen and warning headings

SECTION_NAMES = {
    SECTION_SUMMARY: "the summary",
    SECTION_EXPLANATIONS: "the ingredient explanations",
    SECTION_FULL_TEXT: "the full label text",
    SECTION_EVERYTHING: "everything",
}
WELCOME_MESSAGE = "Welcome. Press Control O to open a photo of a product label."
SHORTCUTS_HELP = """Keyboard shortcuts

Ctrl+O    Open a label photo
Ctrl+V    Paste a photo or screenshot
Ctrl+S    Save the report as a text file

Ctrl+1    Read the summary aloud
Ctrl+2    Read the ingredient explanations
Ctrl+3    Read the full label text
Ctrl+R    Read everything
Ctrl+P    Pause or resume reading
Esc       Stop reading
Ctrl+[ and Ctrl+]   Slower / faster speech

Ctrl+Plus and Ctrl+Minus   Bigger / smaller text
Ctrl+T    Switch light / dark high-contrast colours
Ctrl+Tab  Next result tab
F1        This help
Alt       Open the menu bar"""


class LabelReaderWindow:
    """Builds the window and connects buttons, shortcuts and background work."""

    def __init__(self, root: tk.Tk, settings: UserSettings, voice_factory: Optional[Callable[[], Any]] = None):
        self.root = root
        self.settings = settings.validated()
        self.palette: Palette = PALETTES[self.settings.theme]
        self.scale = get_scale_factor(root)
        self.fonts = AppFonts(root, self.settings.font_size)
        self.current_report: Optional[LabelReport] = None
        self.current_image_name = ""
        self._scan_id = 0
        self._is_busy = False
        self._reading_section: Optional[str] = None  # None while a status message is spoken
        self._ui_jobs: "queue.Queue[tuple[Callable[..., Any], tuple]]" = queue.Queue()
        self._preview_source: Optional[Image.Image] = None
        self._preview_photo: Optional[ImageTk.PhotoImage] = None
        self._preview_resize_job: Optional[str] = None
        self._busy_buttons: list[tk.Button] = []
        self._wrapping_widgets: list[tk.Widget] = []  # labels and buttons whose text wraps
        self._half_width_widgets: list[tk.Widget] = []
        self._layout_job: Optional[str] = None
        self._roles: dict[tk.Widget, str] = {}  # widget -> colour role, used by apply_theme
        self._cache = create_scrape_cache()

        speaker_options = {"voice_factory": voice_factory} if voice_factory else {}
        self.speaker = Speaker(
            on_error=lambda message: self._post(self._show_speech_error, message),
            on_progress=lambda index, total: self._post(self._show_speech_progress, index, total),
            on_state=lambda state: self._post(self._show_speech_state, state),
            **speaker_options,
        )
        self.speaker.set_speech_rate(self.settings.speech_rate)

        self._setup_window()
        self._build_menu()
        self._build_header()
        self._build_body()
        self._build_status_bar()
        self._bind_shortcuts()
        self.apply_theme()
        self.root.bind("<Configure>", self._schedule_layout, add="+")
        self._ui_poll_job: Optional[str] = self.root.after(UI_POLL_MILLISECONDS, self._run_ui_jobs)
        self.open_button.focus_set()
        self._announce(WELCOME_MESSAGE)

    # =====================================================================
    # Building the window
    # =====================================================================

    def _px(self, value: float) -> int:
        """Scale a size in pixels for the current display scaling."""
        return int(round(value * self.scale))

    def _setup_window(self) -> None:
        self.root.title(f"{config.APP_NAME} for Accessibility")
        self.root.minsize(self._px(MIN_WINDOW_SIZE[0]), self._px(MIN_WINDOW_SIZE[1]))
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        self.style = ttk.Style(self.root)
        self.style.theme_use("clam")  # the only built-in ttk theme whose colours can all be changed
        try:
            self.root.state("zoomed")  # maximised on Windows, so nothing is cut off
        except tk.TclError:
            width = min(self._px(FALLBACK_WINDOW_SIZE[0]), int(self.root.winfo_screenwidth() * SCREEN_FILL_RATIO))
            height = min(self._px(FALLBACK_WINDOW_SIZE[1]), int(self.root.winfo_screenheight() * SCREEN_FILL_RATIO))
            self.root.geometry(f"{width}x{height}")

    def _build_menu(self) -> None:
        menu_bar = tk.Menu(self.root)
        file_menu = tk.Menu(menu_bar, tearoff=False)
        file_menu.add_command(label="Open label photo...", accelerator="Ctrl+O", command=self.choose_image)
        file_menu.add_command(label="Paste photo", accelerator="Ctrl+V", command=self.paste_image)
        file_menu.add_command(label="Save report...", accelerator="Ctrl+S", command=self.save_report)
        file_menu.add_separator()
        file_menu.add_command(label="Exit", command=self.close)
        menu_bar.add_cascade(label="File", menu=file_menu, underline=0)

        speech_menu = tk.Menu(menu_bar, tearoff=False)
        for label, section, accelerator in (
            ("Read summary", SECTION_SUMMARY, "Ctrl+1"),
            ("Read explanations", SECTION_EXPLANATIONS, "Ctrl+2"),
            ("Read full text", SECTION_FULL_TEXT, "Ctrl+3"),
            ("Read everything", SECTION_EVERYTHING, "Ctrl+R"),
        ):
            speech_menu.add_command(label=label, accelerator=accelerator,
                                    command=lambda value=section: self.read_aloud(value))
        speech_menu.add_separator()
        speech_menu.add_command(label="Pause / resume", accelerator="Ctrl+P", command=self.toggle_pause)
        speech_menu.add_command(label="Stop", accelerator="Esc", command=self.stop_reading)
        speech_menu.add_command(label="Slower", accelerator="Ctrl+[", command=lambda: self.change_speed(-1))
        speech_menu.add_command(label="Faster", accelerator="Ctrl+]", command=lambda: self.change_speed(1))
        menu_bar.add_cascade(label="Speech", menu=speech_menu, underline=0)

        view_menu = tk.Menu(menu_bar, tearoff=False)
        view_menu.add_command(label="Bigger text", accelerator="Ctrl+Plus", command=lambda: self.change_font_size(1))
        view_menu.add_command(label="Smaller text", accelerator="Ctrl+Minus",
                              command=lambda: self.change_font_size(-1))
        view_menu.add_command(label="Switch light / dark colours", accelerator="Ctrl+T", command=self.toggle_theme)
        menu_bar.add_cascade(label="View", menu=view_menu, underline=0)

        self.auto_read_variable = tk.BooleanVar(value=self.settings.read_summary_automatically)
        self.speak_status_variable = tk.BooleanVar(value=self.settings.speak_status_messages)
        self.online_variable = tk.BooleanVar(value=self.settings.look_up_online)
        settings_menu = tk.Menu(menu_bar, tearoff=False)
        settings_menu.add_checkbutton(label="Read the summary automatically after a scan",
                                      variable=self.auto_read_variable, command=self._save_menu_settings)
        settings_menu.add_checkbutton(label="Speak status and error messages",
                                      variable=self.speak_status_variable, command=self._save_menu_settings)
        settings_menu.add_checkbutton(label="Look up unknown ingredients online (Wikipedia)",
                                      variable=self.online_variable, command=self._save_menu_settings)
        settings_menu.add_separator()
        settings_menu.add_command(label="Set my own OCR.space API key...", command=self.ask_for_api_key)
        menu_bar.add_cascade(label="Settings", menu=settings_menu, underline=0)

        help_menu = tk.Menu(menu_bar, tearoff=False)
        help_menu.add_command(label="Keyboard shortcuts", accelerator="F1", command=self.show_help)
        help_menu.add_command(label="Open the log folder", command=self.open_log_folder)
        help_menu.add_command(label="About", command=self.show_about)
        menu_bar.add_cascade(label="Help", menu=help_menu, underline=0)
        self.root.config(menu=menu_bar)

    def _make_button(self, parent: tk.Widget, text: str, command: Callable[[], None],
                     role: str = "button", busy_lock: bool = False) -> tk.Button:
        button = tk.Button(
            parent, text=text, command=command, font=self.fonts.bold, relief="solid",
            borderwidth=BORDER_PIXELS, highlightthickness=self._px(FOCUS_RING_PIXELS),
            padx=self._px(10), pady=self._px(5), cursor="hand2", takefocus=True,
        )
        self._roles[button] = role
        button.bind("<Return>", lambda _event: (button.invoke(), "break")[1])  # Enter works like Space
        button.bind("<KP_Enter>", lambda _event: (button.invoke(), "break")[1])
        if busy_lock:
            self._busy_buttons.append(button)
        return button

    def _make_label(self, parent: tk.Widget, text: str = "", role: str = "label", font=None, **options) -> tk.Label:
        options.setdefault("anchor", "w")
        options.setdefault("justify", "left")
        label = tk.Label(parent, text=text, font=font or self.fonts.body, **options)
        self._roles[label] = role
        return label

    def _make_frame(self, parent: tk.Widget, role: str = "frame", **options) -> tk.Frame:
        frame = tk.Frame(parent, **options)
        self._roles[frame] = role
        return frame

    def _build_header(self) -> None:
        header = self._make_frame(self.root, padx=self._px(PADDING), pady=self._px(6))
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)
        self._make_label(header, f"{config.APP_NAME}", role="heading", font=self.fonts.heading).grid(
            row=0, column=0, sticky="w")
        self.subtitle_label = self._make_label(
            header, "Open a photo of a product label. The app explains it and reads it aloud.",
            role="muted", font=self.fonts.small)
        self.subtitle_label.grid(row=1, column=0, sticky="ew")
        tools = self._make_frame(header)
        tools.grid(row=0, column=1, rowspan=2, sticky="e")
        self._make_button(tools, "A-", lambda: self.change_font_size(-1)).pack(side="left", padx=self._px(3))
        self._make_button(tools, "A+", lambda: self.change_font_size(1)).pack(side="left", padx=self._px(3))
        self.theme_button = self._make_button(tools, "", self.toggle_theme)
        self.theme_button.pack(side="left", padx=self._px(3))
        self._make_button(tools, "Help", self.show_help).pack(side="left", padx=self._px(3))

    def _build_body(self) -> None:
        body = self._make_frame(self.root, padx=self._px(PADDING))
        body.grid(row=1, column=0, sticky="nsew")
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        self._build_left_panel(body)
        self._build_results(body)

    def _build_left_panel(self, parent: tk.Widget) -> None:
        self.left_scroll = ScrollableFrame(parent, highlightthickness=1)
        self._roles[self.left_scroll] = "surface"
        self._roles[self.left_scroll.canvas] = "canvas"
        self.left_scroll.grid(row=0, column=0, sticky="ns", padx=(0, self._px(PADDING)))
        panel = self.left_scroll.content
        panel.configure(padx=self._px(PADDING), pady=self._px(PADDING))
        self._roles[panel] = "surface"
        panel.columnconfigure(0, weight=1)
        row = 0

        self.open_button = self._make_button(panel, "Open label photo  (Ctrl+O)", self.choose_image,
                                             role="primary", busy_lock=True)
        self.open_button.grid(row=row, column=0, sticky="ew")
        row += 1
        self._make_button(panel, "Paste photo  (Ctrl+V)", self.paste_image, busy_lock=True).grid(
            row=row, column=0, sticky="ew", pady=(self._px(6), 0))
        row += 1

        self.preview_frame = self._make_frame(panel, role="background", highlightthickness=1)
        self.preview_frame.grid(row=row, column=0, sticky="nsew", pady=self._px(8))
        self.preview_frame.grid_propagate(False)  # the photo must not push the buttons off screen
        self.preview_frame.configure(height=self._px(PREVIEW_HEIGHT))
        self.preview_frame.columnconfigure(0, weight=1)
        self.preview_frame.rowconfigure(0, weight=1)
        panel.rowconfigure(row, weight=1)
        self.preview_label = self._make_label(self.preview_frame, "Your label photo\nwill appear here",
                                              role="muted-on-background", anchor="center", justify="center")
        self.preview_label.grid(row=0, column=0, sticky="nsew")
        self.preview_frame.bind("<Configure>", self._schedule_preview_resize)
        row += 1

        self._make_label(panel, "Listen", role="heading-on-surface", font=self.fonts.bold).grid(
            row=row, column=0, sticky="w", pady=(self._px(4), self._px(2)))
        row += 1
        for text, section in (
            ("Read summary  (Ctrl+1)", SECTION_SUMMARY),
            ("Read explanations  (Ctrl+2)", SECTION_EXPLANATIONS),
            ("Read full text  (Ctrl+3)", SECTION_FULL_TEXT),
            ("Read everything  (Ctrl+R)", SECTION_EVERYTHING),
        ):
            self._make_button(panel, text, lambda value=section: self.read_aloud(value), busy_lock=True).grid(
                row=row, column=0, sticky="ew", pady=(0, self._px(4)))
            row += 1

        controls = self._make_frame(panel, role="surface")
        controls.grid(row=row, column=0, sticky="ew", pady=(self._px(2), self._px(6)))
        controls.columnconfigure((0, 1), weight=1, uniform="controls")
        self.pause_button = self._make_button(controls, "Pause  (Ctrl+P)", self.toggle_pause)
        self.pause_button.grid(row=0, column=0, sticky="ew", padx=(0, self._px(3)))
        self._make_button(controls, "Stop  (Esc)", self.stop_reading).grid(
            row=0, column=1, sticky="ew", padx=(self._px(3), 0))
        row += 1

        self.speed_label = self._make_label(panel, "", role="label-on-surface")
        self.speed_label.grid(row=row, column=0, sticky="w")
        row += 1
        self.speed_scale = tk.Scale(
            panel, from_=config.MIN_SPEECH_RATE, to=config.MAX_SPEECH_RATE, resolution=config.SPEECH_RATE_STEP,
            orient="horizontal", showvalue=False, command=self._on_speed_scale, takefocus=True,
            highlightthickness=self._px(FOCUS_RING_PIXELS), width=self._px(18), sliderlength=self._px(34),
        )
        self._roles[self.speed_scale] = "scale"
        self.speed_scale.set(self.settings.speech_rate)
        self.speed_scale.grid(row=row, column=0, sticky="ew")
        self._update_speed_label()
        for widget in panel.winfo_children() + controls.winfo_children():
            if isinstance(widget, (tk.Button, tk.Scale)):
                self.left_scroll.watch_focus(widget)
        self._wrapping_widgets = [widget for widget in panel.winfo_children()
                                  if isinstance(widget, (tk.Button, tk.Label)) and widget is not self.preview_label]
        self._half_width_widgets = list(controls.winfo_children())  # Pause and Stop share one row

    def _build_results(self, parent: tk.Widget) -> None:
        self.notebook = ttk.Notebook(parent, style="Results.TNotebook")
        self.notebook.grid(row=0, column=1, sticky="nsew")
        self.notebook.enable_traversal()  # Ctrl+Tab / Ctrl+Shift+Tab switch tabs
        self.summary_box = self._add_result_tab("1  Summary")
        self.glossary_box = self._add_result_tab("2  Explanations")
        self.full_text_box = self._add_result_tab("3  Full text")
        self._fill_box(self.summary_box, [("Open a label photo to see a plain-language summary here.", ())])

    def _add_result_tab(self, title: str) -> tk.Text:
        tab = self._make_frame(self.notebook, role="background")
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(0, weight=1)
        box = tk.Text(
            tab, wrap="word", font=self.fonts.body, height=RESULT_BOX_LINES, width=20, relief="flat", borderwidth=0,
            padx=self._px(14), pady=self._px(12), spacing1=self._px(2), spacing3=self._px(TEXT_LINE_SPACING),
            highlightthickness=self._px(FOCUS_RING_PIXELS), takefocus=True, cursor="arrow",
            state="disabled",  # read-only: text can be selected and copied but not changed
        )
        self._roles[box] = "text"
        scrollbar = tk.Scrollbar(tab, orient="vertical", command=box.yview, width=self._px(18))
        box.configure(yscrollcommand=scrollbar.set)
        box.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        box.bind("<Button-1>", lambda event: box.focus_set())  # a disabled Text does not take focus by itself
        self.notebook.add(tab, text=title)
        return box

    def _build_status_bar(self) -> None:
        bar = self._make_frame(self.root, role="surface", padx=self._px(PADDING), pady=self._px(6),
                               highlightthickness=1)
        bar.grid(row=2, column=0, sticky="ew", pady=(self._px(PADDING), 0))
        bar.columnconfigure(0, weight=1)
        self.status_label = self._make_label(bar, "", role="label-on-surface")
        self.status_label.grid(row=0, column=0, sticky="ew")
        self.status_label.bind("<Configure>", lambda event: self.status_label.config(
            wraplength=max(MIN_PREVIEW_PIXELS, event.width - self._px(PADDING))))
        self.progress = ttk.Progressbar(bar, mode="indeterminate", style="Busy.Horizontal.TProgressbar",
                                        length=self._px(160))

    def _bind_shortcuts(self) -> None:
        bindings: dict[str, Callable[[], None]] = {
            "o": self.choose_image, "v": self.paste_image, "s": self.save_report,
            "r": lambda: self.read_aloud(SECTION_EVERYTHING), "p": self.toggle_pause, "t": self.toggle_theme,
        }
        for letter, action in bindings.items():
            for key in (letter, letter.upper()):  # also works with Caps Lock on
                self.root.bind(f"<Control-{key}>", lambda _event, handler=action: (handler(), "break")[1])
        number_bindings = {"1": SECTION_SUMMARY, "2": SECTION_EXPLANATIONS, "3": SECTION_FULL_TEXT}
        for number, section in number_bindings.items():
            self.root.bind(f"<Control-Key-{number}>",
                               lambda _event, value=section: (self.read_aloud(value), "break")[1])
        for sequence, action in {
            "<Escape>": self.stop_reading,
            "<F1>": self.show_help,
            "<Control-plus>": lambda: self.change_font_size(1),
            "<Control-equal>": lambda: self.change_font_size(1),
            "<Control-KP_Add>": lambda: self.change_font_size(1),
            "<Control-minus>": lambda: self.change_font_size(-1),
            "<Control-KP_Subtract>": lambda: self.change_font_size(-1),
            "<Control-bracketleft>": lambda: self.change_speed(-1),
            "<Control-bracketright>": lambda: self.change_speed(1),
        }.items():
            self.root.bind(sequence, lambda _event, handler=action: (handler(), "break")[1])

    # =====================================================================
    # Theme and text size
    # =====================================================================

    def apply_theme(self) -> None:
        """Colour every widget according to its role in the current palette."""
        palette = self.palette
        self.root.configure(bg=palette.background)
        role_colours = {
            "frame": (palette.background, palette.text),
            "background": (palette.background, palette.text),
            "surface": (palette.surface, palette.text),
            "label": (palette.background, palette.text),
            "label-on-surface": (palette.surface, palette.text),
            "heading": (palette.background, palette.heading),
            "heading-on-surface": (palette.surface, palette.heading),
            "muted": (palette.background, palette.muted_text),
            "muted-on-background": (palette.background, palette.muted_text),
        }
        for widget, role in self._roles.items():
            if role in ("button", "primary"):
                is_primary = role == "primary"
                background = palette.primary_background if is_primary else palette.button_background
                foreground = palette.primary_text if is_primary else palette.button_text
                widget.configure(bg=background, fg=foreground, activebackground=palette.focus,
                                 activeforeground=palette.background, disabledforeground=palette.disabled_text,
                                 highlightbackground=palette.background, highlightcolor=palette.focus)
            elif role == "canvas":
                widget.configure(bg=palette.surface)
            elif role == "scale":
                widget.configure(bg=palette.surface, fg=palette.text, troughcolor=palette.button_background,
                                 activebackground=palette.focus, highlightbackground=palette.surface,
                                 highlightcolor=palette.focus)
            elif role == "text":
                widget.configure(bg=palette.background, fg=palette.text, insertbackground=palette.text,
                                 selectbackground=palette.heading, selectforeground=palette.background,
                                 highlightbackground=palette.border, highlightcolor=palette.focus)
                self._configure_text_tags(widget)
            else:
                background, foreground = role_colours.get(role, role_colours["frame"])
                options = {"bg": background}
                if isinstance(widget, tk.Label):
                    options["fg"] = foreground
                if isinstance(widget, tk.Frame):
                    options["highlightbackground"] = palette.border
                widget.configure(**options)

        self.style.configure("Results.TNotebook", background=palette.background, borderwidth=0)
        self.style.configure("Results.TNotebook.Tab", background=palette.button_background,
                             foreground=palette.button_text, font=self.fonts.bold,
                             padding=(self._px(14), self._px(6)), bordercolor=palette.border)
        self.style.map("Results.TNotebook.Tab",
                       background=[("selected", palette.primary_background)],
                       foreground=[("selected", palette.primary_text)])
        self.style.configure("Busy.Horizontal.TProgressbar", background=palette.primary_background,
                             troughcolor=palette.button_background, bordercolor=palette.border)
        self.theme_button.configure(text="Light colours" if palette.name == THEME_DARK else "Dark colours")

    def _configure_text_tags(self, box: tk.Text) -> None:
        palette = self.palette
        box.tag_configure("heading", font=self.fonts.bold, foreground=palette.heading)
        box.tag_configure("important", background=palette.important_background,
                          foreground=palette.important_text, font=self.fonts.bold,
                          lmargin1=self._px(6), lmargin2=self._px(6), rmargin=self._px(6))
        box.tag_configure("source", font=self.fonts.small, foreground=palette.muted_text)

    def toggle_theme(self) -> None:
        self.settings.theme = THEME_LIGHT if self.settings.theme == THEME_DARK else THEME_DARK
        self.palette = PALETTES[self.settings.theme]
        self.apply_theme()
        save_settings(self.settings)
        self._announce(f"{self.settings.theme.capitalize()} colours.", speak=False)

    def change_font_size(self, direction: int) -> None:
        new_size = clamp(self.settings.font_size + direction * config.FONT_SIZE_STEP,
                         config.MIN_FONT_SIZE, config.MAX_FONT_SIZE)
        if new_size == self.settings.font_size:
            self._announce("The text is already at its " + ("largest." if direction > 0 else "smallest."))
            return
        self.settings.font_size = new_size
        self.fonts.set_base_size(new_size)
        self.apply_theme()  # tab font and text tags follow the new size
        self._update_layout()
        save_settings(self.settings)
        self._announce(f"Text size {new_size}.", speak=False)

    def _schedule_layout(self, event: Optional[tk.Event] = None) -> None:
        if event is not None and event.widget is not self.root:
            return
        if self._layout_job is not None:
            self.root.after_cancel(self._layout_job)
        self._layout_job = self.root.after(LAYOUT_DELAY_MILLISECONDS, self._update_layout)

    def _update_layout(self) -> None:
        """Fit the left panel and wrap long labels to the current window width."""
        self._layout_job = None
        window_width = max(self.root.winfo_width(), 1)
        panel_width = int(clamp(int(window_width * LEFT_PANEL_SHARE), self._px(MIN_LEFT_PANEL_WIDTH),
                                int(window_width * MAX_LEFT_PANEL_SHARE)))
        self.left_scroll.canvas.configure(width=panel_width)
        wrap = max(self._px(MIN_PREVIEW_PIXELS), panel_width - self._px(BUTTON_TEXT_MARGIN))
        for widget in self._wrapping_widgets:
            widget.configure(wraplength=wrap)
        for widget in self._half_width_widgets:
            widget.configure(wraplength=max(self._px(MIN_PREVIEW_PIXELS), wrap // 2 - self._px(PADDING)))
        self.subtitle_label.configure(wraplength=max(self._px(MIN_LEFT_PANEL_WIDTH), window_width // 2))
        self.left_scroll.refresh()

    # =====================================================================
    # Choosing and analysing an image
    # =====================================================================

    def choose_image(self) -> None:
        if self._is_busy:
            return
        file_types = " ".join(f"*{extension}" for extension in config.SUPPORTED_EXTENSIONS)
        file_path = filedialog.askopenfilename(
            parent=self.root, title="Choose a photo of a product label",
            filetypes=[("Images", file_types), ("All files", "*.*")],
        )
        if file_path:
            self.start_scan(Path(file_path))

    def paste_image(self) -> None:
        """Use an image (or an image file) copied to the clipboard."""
        if self._is_busy:
            return
        try:
            clipboard = ImageGrab.grabclipboard()
        except (OSError, NotImplementedError, ValueError):
            logger.info("Clipboard image unavailable", exc_info=True)
            clipboard = None

        image_path: Optional[Path] = None
        if isinstance(clipboard, Image.Image):
            image_path = app_paths.get_data_dir() / PASTED_IMAGE_NAME
            try:
                clipboard.save(image_path)
            except OSError:
                self._show_error("The pasted image could not be saved.")
                return
        elif isinstance(clipboard, list):
            image_path = next((Path(item) for item in clipboard
                               if Path(item).suffix.lower() in config.SUPPORTED_EXTENSIONS), None)
        if image_path is None:
            self._announce("There is no image on the clipboard. Copy a photo or screenshot first.")
            return
        self.start_scan(image_path)

    def start_scan(self, image_path: Path) -> None:
        """Show the photo and read it on a background thread."""
        self.speaker.stop()
        self._scan_id += 1
        self.current_report = None
        self.current_image_name = image_path.name
        self._show_preview(image_path)
        for box in (self.summary_box, self.glossary_box, self.full_text_box):
            self._fill_box(box, [("Reading the label...", ())])
        self._set_busy(True)
        self._announce("Reading the label. This takes a few seconds.")
        api_key = resolve_ocr_api_key(self.settings)
        threading.Thread(
            target=self._scan_in_background,
            args=(self._scan_id, image_path, api_key, self.settings.look_up_online),
            name="scan", daemon=True,
        ).start()

    def _scan_in_background(self, scan_id: int, image_path: Path, api_key: str, online: bool) -> None:
        """Runs on a worker thread. Never touches widgets; posts jobs to the UI queue instead."""

        async def scan() -> None:
            report = await analyze_label(image_path, api_key=api_key, look_up_online_enabled=online,
                                         cache=self._cache)
            self._post(self._show_report, scan_id, report, online)
            if online and report.unexplained_terms:
                new_entries = await find_online_explanations(report, cache=self._cache)
                self._post(self._show_online_explanations, scan_id, new_entries)
            else:
                self._post(self._finish_scan, scan_id)

        try:
            asyncio.run(scan())
        except OcrError as error:
            self._post(self._show_scan_error, scan_id, str(error))
        except Exception as error:  # last line of defence: report, never crash silently
            logger.exception("Unexpected failure while analysing the label")
            self._post(self._show_scan_error, scan_id, f"Unexpected problem: {error}")

    def _show_report(self, scan_id: int, report: LabelReport, online: bool) -> None:
        if scan_id != self._scan_id:
            return  # an older scan finished after a newer one started
        self.current_report = report
        self._render_summary(report)
        self._render_glossary(report.glossary)
        self._fill_box(self.full_text_box, [(report.raw_text, ())])
        self.notebook.select(TAB_INDEX[SECTION_SUMMARY])
        self._set_busy(False)  # the Read buttons work while online lookups continue
        waiting = bool(online and report.unexplained_terms)
        self._set_progress(waiting)
        if waiting:
            self._announce(f"Label read. Looking up {len(report.unexplained_terms)} more ingredients online...",
                           speak=False)
        if self.settings.read_summary_automatically:
            self.read_aloud(SECTION_SUMMARY)
        elif not waiting:
            self._announce("Label read. Press Control 1 to hear the summary.")

    def _show_online_explanations(self, scan_id: int, new_entries: list[GlossaryEntry]) -> None:
        if scan_id != self._scan_id or self.current_report is None:
            return
        added = merge_explanations(self.current_report, new_entries)
        self._render_glossary(self.current_report.glossary)
        message = (f"Added {len(added)} explanations from Wikipedia." if added
                   else "No extra explanations were found online.")
        self._finish_scan(scan_id, message)

    def _finish_scan(self, scan_id: int, message: str = "") -> None:
        if scan_id != self._scan_id:
            return
        self._set_busy(False)
        self._set_progress(False)
        self._announce(message or "Done. Use the Read buttons to hear any section.", speak=False)

    def _show_scan_error(self, scan_id: int, message: str) -> None:
        if scan_id != self._scan_id:
            return
        self._set_busy(False)
        self._set_progress(False)
        for box in (self.summary_box, self.glossary_box, self.full_text_box):
            self._fill_box(box, [("The label could not be read. " + message, ())])
        self._announce("Could not read the label. " + message)
        messagebox.showerror(config.APP_NAME, message, parent=self.root)

    def _show_error(self, message: str) -> None:
        self._announce(message)
        messagebox.showerror(config.APP_NAME, message, parent=self.root)

    # ---------- preview ----------

    def _show_preview(self, image_path: Path) -> None:
        try:
            with Image.open(image_path) as source:
                self._preview_source = ImageOps.exif_transpose(source).convert("RGB")
        except (OSError, ValueError):
            logger.warning("Could not show a preview for %s", image_path.name)
            self._preview_source = None
            self.preview_label.config(image="", text="(No preview available)")
            return
        self._resize_preview()

    def _schedule_preview_resize(self, _event: Optional[tk.Event] = None) -> None:
        if self._preview_resize_job is not None:
            self.root.after_cancel(self._preview_resize_job)
        self._preview_resize_job = self.root.after(PREVIEW_RESIZE_DELAY_MILLISECONDS, self._resize_preview)

    def _resize_preview(self) -> None:
        self._preview_resize_job = None
        if self._preview_source is None:
            return
        width = self.preview_frame.winfo_width() - self._px(PREVIEW_PADDING_PIXELS)
        height = self.preview_frame.winfo_height() - self._px(PREVIEW_PADDING_PIXELS)
        if width < MIN_PREVIEW_PIXELS or height < MIN_PREVIEW_PIXELS:
            return
        preview = self._preview_source.copy()
        preview.thumbnail((width, height))
        self._preview_photo = ImageTk.PhotoImage(preview)
        self.preview_label.config(image=self._preview_photo, text="")

    # =====================================================================
    # Showing results
    # =====================================================================

    @staticmethod
    def _fill_box(box: tk.Text, pieces: list[tuple[str, tuple[str, ...]]]) -> None:
        """Replace the text of a read-only box. pieces = [(text, tags), ...]."""
        box.configure(state="normal")
        box.delete("1.0", tk.END)
        for text, tags in pieces:
            box.insert(tk.END, text, tags)
        box.configure(state="disabled")
        box.yview_moveto(0)

    def _render_summary(self, report: LabelReport) -> None:
        pieces: list[tuple[str, tuple[str, ...]]] = []
        for line in report.summary.lines:
            tags = ("important",) if line.is_important else ()
            if line.heading:
                mark = IMPORTANT_MARK if line.is_important else ""
                heading_tags = tags if line.is_important else ("heading",)
                pieces.append((f"{mark}{line.heading}: ", heading_tags))
            pieces.append((f"{line.text}\n", tags))
        self._fill_box(self.summary_box, pieces)

    def _render_glossary(self, glossary: list[GlossaryEntry]) -> None:
        if not glossary:
            self._fill_box(self.glossary_box, [(NO_EXPLANATIONS_MESSAGE, ())])
            return
        pieces: list[tuple[str, tuple[str, ...]]] = []
        for entry in glossary:
            pieces.append((f"{entry.term}\n", ("heading",)))
            pieces.append((f"{entry.definition}\n", ()))
            if entry.source:
                pieces.append((f"Source: {entry.source}\n", ("source",)))
            pieces.append(("\n", ()))
        self._fill_box(self.glossary_box, pieces)

    # =====================================================================
    # Speech
    # =====================================================================

    def read_aloud(self, section: str = SECTION_EVERYTHING) -> None:
        if self._is_busy:
            self._announce("Please wait, the label is still being read.")
            return
        if self.current_report is None:
            self._announce("Please open a label photo first. Press Control O.")
            return
        self._reading_section = section
        if section in TAB_INDEX:
            self.notebook.select(TAB_INDEX[section])
        self.status_label.config(text=f"Starting to read {SECTION_NAMES[section]}...")
        self.speaker.speak(build_speech_text(self.current_report, section))

    def toggle_pause(self) -> None:
        self.speaker.toggle_pause()

    def stop_reading(self) -> None:
        self.speaker.stop()

    def change_speed(self, direction: int) -> None:
        self.speed_scale.set(self.speed_scale.get() + direction * config.SPEECH_RATE_STEP)

    def _on_speed_scale(self, value: str) -> None:
        self.speaker.set_speech_rate(int(float(value)))
        self.settings.speech_rate = self.speaker.speech_rate
        self._update_speed_label()

    def _update_speed_label(self) -> None:
        self.speed_label.config(text=f"Speech speed: {self.speaker.speech_rate} words per minute")

    def _show_speech_progress(self, index: int, total: int) -> None:
        if self._reading_section is None:
            return  # a spoken status message: keep the message itself on screen
        self.status_label.config(text=f"Reading {SECTION_NAMES[self._reading_section]} (part {index} of {total})")

    def _show_speech_state(self, state: str) -> None:
        self.pause_button.config(text="Resume  (Ctrl+P)" if state == STATE_PAUSED else "Pause  (Ctrl+P)")
        if self._reading_section is None:
            return
        messages = {
            STATE_PAUSED: "Paused. Press Control P to continue.",
            STATE_STOPPED: "Stopped reading.",
            STATE_FINISHED: f"Finished reading {SECTION_NAMES[self._reading_section]}.",
        }
        if state in messages:
            self.status_label.config(text=messages[state])
        if state == STATE_SPEAKING and not self.status_label.cget("text").startswith("Reading"):
            self.status_label.config(text=f"Reading {SECTION_NAMES[self._reading_section]}...")
        if state == STATE_ERROR:
            self.pause_button.config(text="Pause  (Ctrl+P)")

    def _show_speech_error(self, message: str) -> None:
        self.status_label.config(text=message)
        messagebox.showerror("Speech", message, parent=self.root)

    # =====================================================================
    # Other commands
    # =====================================================================

    def save_report(self) -> None:
        if self.current_report is None:
            self._announce("There is no report to save yet. Open a label photo first.")
            return
        stem = Path(self.current_image_name).stem or "label"
        file_path = filedialog.asksaveasfilename(
            parent=self.root, title="Save the report", defaultextension=".txt",
            initialfile=f"{stem}_report.txt", filetypes=[("Text file", "*.txt")],
        )
        if not file_path:
            return
        try:
            Path(file_path).write_text(build_report_document(self.current_report, self.current_image_name),
                                       encoding="utf-8")
        except OSError as error:
            self._show_error(f"The report could not be saved: {error}")
            return
        self._announce(f"Report saved as {Path(file_path).name}.")

    def ask_for_api_key(self) -> None:
        current = self.settings.ocr_api_key
        answer = simpledialog.askstring(
            "OCR.space API key",
            "Paste your free OCR.space API key (from ocr.space/ocrapi).\n"
            "Leave empty to use the shared demo key.",
            initialvalue=current, parent=self.root,
        )
        if answer is None:
            return
        self.settings.ocr_api_key = answer.strip()
        save_settings(self.settings)
        self._announce("Your own OCR key will be used." if self.settings.ocr_api_key
                       else "The shared demo OCR key will be used.")

    def _save_menu_settings(self) -> None:
        self.settings.read_summary_automatically = self.auto_read_variable.get()
        self.settings.speak_status_messages = self.speak_status_variable.get()
        self.settings.look_up_online = self.online_variable.get()
        save_settings(self.settings)

    def show_help(self) -> None:
        messagebox.showinfo(f"{config.APP_NAME} - help", SHORTCUTS_HELP, parent=self.root)

    def show_about(self) -> None:
        messagebox.showinfo(
            f"About {config.APP_NAME}",
            f"{config.APP_NAME} {config.APP_VERSION}\n\n"
            "Reads product labels for people with low vision or reading difficulties.\n\n"
            "Text recognition: OCR.space web API.\n"
            "Explanations: built-in guide, then Wikipedia (web scraping).\n\n"
            "Always check the original label if you have an allergy.",
            parent=self.root,
        )

    def open_log_folder(self) -> None:
        folder = app_paths.get_data_dir()
        if sys.platform == "win32":
            os.startfile(folder)  # type: ignore[attr-defined]  # Windows only
        else:
            messagebox.showinfo("Log folder", str(folder), parent=self.root)

    def close(self) -> None:
        self.settings.speech_rate = self.speaker.speech_rate
        save_settings(self.settings)
        self.speaker.shutdown()
        for job in (self._ui_poll_job, self._preview_resize_job, self._layout_job):
            if job is not None:
                self.root.after_cancel(job)
        self.root.destroy()

    # =====================================================================
    # Helpers
    # =====================================================================

    def _post(self, job: Callable[..., Any], *arguments: Any) -> None:
        """Ask the main thread to run job(*arguments). Safe to call from any thread."""
        self._ui_jobs.put((job, arguments))

    def _run_ui_jobs(self) -> None:
        while True:
            try:
                job, arguments = self._ui_jobs.get_nowait()
            except queue.Empty:
                break
            try:
                job(*arguments)
            except Exception:  # one broken job must not stop the queue
                logger.exception("Interface update failed")
        try:
            self._ui_poll_job = self.root.after(UI_POLL_MILLISECONDS, self._run_ui_jobs)
        except tk.TclError:
            self._ui_poll_job = None  # the window is closing

    def _announce(self, message: str, speak: bool = True) -> None:
        """Show a status message and (if enabled) say it aloud."""
        self.status_label.config(text=message)
        if speak and self.settings.speak_status_messages:
            self._reading_section = None
            self.speaker.speak(message)

    def _set_busy(self, is_busy: bool) -> None:
        """While OCR runs, the open and read buttons are disabled (and shortcuts ignored)."""
        self._is_busy = is_busy
        for button in self._busy_buttons:
            button.config(state="disabled" if is_busy else "normal")
        if is_busy:
            self._set_progress(True)

    def _set_progress(self, is_running: bool) -> None:
        if is_running:
            self.progress.grid(row=0, column=1, sticky="e", padx=(self._px(PADDING), 0))
            self.progress.start()
        else:
            self.progress.stop()
            self.progress.grid_remove()

