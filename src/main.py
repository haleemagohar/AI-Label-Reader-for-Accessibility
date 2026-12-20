"""Entry point for the AI Label Reader.

Run from the project folder with:  python src/main.py
"""
import logging
import logging.handlers
import sys
import tkinter as tk
from tkinter import messagebox

import app_paths
import config
from gui.main_window import LabelReaderWindow
from gui.theme import enable_windows_dpi_awareness
from settings import load_settings

LOG_FILE_MAX_BYTES = 500_000
LOG_FILE_BACKUPS = 2
LOG_FORMAT = "%(asctime)s %(levelname)s %(threadName)s %(name)s: %(message)s"

logger = logging.getLogger(__name__)


def configure_logging() -> None:
    """Log to a file in the app data folder, and to the console when there is one.

    The .exe is built without a console window, so the log file is the only way to see
    what happened. Help > Open the log folder shows it.
    """
    handlers: list[logging.Handler] = []
    try:
        handlers.append(logging.handlers.RotatingFileHandler(
            app_paths.get_log_file(), maxBytes=LOG_FILE_MAX_BYTES, backupCount=LOG_FILE_BACKUPS,
            encoding="utf-8"))
    except OSError:
        pass  # no writable folder: carry on without a log file
    if sys.stderr is not None:  # None in a windowed .exe
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, handlers=handlers or None, force=True)


def show_unexpected_error(exception_type, exception, traceback) -> None:
    """Called by Tkinter when a button handler raises: log it and tell the user."""
    logger.error("Unexpected error in the interface", exc_info=(exception_type, exception, traceback))
    messagebox.showerror(config.APP_NAME, f"Something went wrong: {exception}\n\n"
                         f"Details were saved in the log file:\n{app_paths.get_log_file()}")


def main() -> None:
    configure_logging()
    logger.info("Starting %s %s on Python %s (%s)", config.APP_NAME, config.APP_VERSION,
                sys.version.split()[0], sys.platform)
    enable_windows_dpi_awareness()  # must happen before the window is created
    root = tk.Tk()
    root.report_callback_exception = show_unexpected_error
    LabelReaderWindow(root, load_settings())
    root.mainloop()
    logger.info("Closed normally")


if __name__ == "__main__":
    main()
