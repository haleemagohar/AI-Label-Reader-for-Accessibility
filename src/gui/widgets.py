"""Reusable widgets for the interface."""
import sys
import tkinter as tk
from typing import Optional

WHEEL_DELTA_PER_NOTCH = 120  # Windows reports mouse-wheel movement in steps of 120
SCROLL_UNITS_PER_NOTCH = 3


class ScrollableFrame(tk.Frame):
  

    def __init__(self, parent: tk.Widget, **options):
        super().__init__(parent, **options)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.scrollbar = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.content = tk.Frame(self.canvas)
        self._window_id = self.canvas.create_window((0, 0), window=self.content, anchor="nw")

        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.content.bind("<Configure>", self._on_content_resized)
        self.canvas.bind("<Configure>", self._on_canvas_resized)
        self.bind_all_children_focus()
        for widget in (self.canvas, self.content):
            widget.bind("<Enter>", self._bind_mouse_wheel)
            widget.bind("<Leave>", self._unbind_mouse_wheel)

    # ---------- sizes ----------

    def _on_content_resized(self, _event: Optional[tk.Event] = None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._update_scrollbar()

    def _on_canvas_resized(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self._window_id, width=event.width)
        self._fit_content_height(event.height)
        self._update_scrollbar()

    def _fit_content_height(self, canvas_height: int) -> None:
        """Let the content stretch to fill the canvas when it is shorter than the canvas."""
        needed = self.content.winfo_reqheight()
        self.canvas.itemconfigure(self._window_id, height=max(needed, canvas_height))

    def _update_scrollbar(self) -> None:
        needs_scrollbar = self.content.winfo_reqheight() > self.canvas.winfo_height() > 1
        if needs_scrollbar and not self.scrollbar.winfo_ismapped():
            self.scrollbar.grid(row=0, column=1, sticky="ns")
        elif not needs_scrollbar and self.scrollbar.winfo_ismapped():
            self.scrollbar.grid_remove()
            self.canvas.yview_moveto(0)

    def refresh(self) -> None:
        """Recalculate after fonts or contents changed size."""
        self.update_idletasks()
        self._fit_content_height(self.canvas.winfo_height())
        self._on_content_resized()

    # ---------- keyboard focus ----------

    def bind_all_children_focus(self) -> None:
        self.content.bind_class("ScrollableFocus", "<FocusIn>", self._scroll_to_focused, add="+")

    def watch_focus(self, widget: tk.Widget) -> None:
        """Make the frame scroll to `widget` when it gets keyboard focus."""
        widget.bindtags(widget.bindtags() + ("ScrollableFocus",))

    def _scroll_to_focused(self, event: tk.Event) -> None:
        widget = event.widget
        total_height = max(1, self.content.winfo_height())
        top = widget.winfo_rooty() - self.content.winfo_rooty()
        bottom = top + widget.winfo_height()
        visible_top = self.canvas.canvasy(0)
        visible_bottom = visible_top + self.canvas.winfo_height()
        if top < visible_top:
            self.canvas.yview_moveto(top / total_height)
        elif bottom > visible_bottom:
            self.canvas.yview_moveto((bottom - self.canvas.winfo_height()) / total_height)

    # ---------- mouse wheel ----------

    def _bind_mouse_wheel(self, _event: tk.Event) -> None:
        if sys.platform.startswith("linux"):
            self.canvas.bind_all("<Button-4>", lambda _e: self._scroll(-1))
            self.canvas.bind_all("<Button-5>", lambda _e: self._scroll(1))
        else:
            self.canvas.bind_all("<MouseWheel>", self._on_mouse_wheel)

    def _unbind_mouse_wheel(self, _event: tk.Event) -> None:
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.canvas.unbind_all(sequence)

    def _on_mouse_wheel(self, event: tk.Event) -> None:
        notches = -int(event.delta / WHEEL_DELTA_PER_NOTCH) or (-1 if event.delta > 0 else 1)
        self._scroll(notches)

    def _scroll(self, notches: int) -> None:
        if self.scrollbar.winfo_ismapped():
            self.canvas.yview_scroll(notches * SCROLL_UNITS_PER_NOTCH, "units")
