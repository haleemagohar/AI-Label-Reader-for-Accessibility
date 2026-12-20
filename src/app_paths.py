"""Where the app keeps its own files (settings, log file, caches).

On Windows this is %LOCALAPPDATA%\\AILabelReader, which is never inside OneDrive, so
syncing cannot lock or corrupt these files. The folder can be overridden with the
LABEL_READER_DATA_DIR environment variable (the tests use this).
"""
import os
import sys
import tempfile
from pathlib import Path

import config

DATA_DIR_ENV_VARIABLE = "LABEL_READER_DATA_DIR"


def get_data_dir() -> Path:
    """Return (and create if needed) a writable folder for the app's own files."""
    override = os.getenv(DATA_DIR_ENV_VARIABLE)
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        base = base / config.APP_FOLDER_NAME
    else:
        base = Path.home() / f".{config.APP_FOLDER_NAME.lower()}"

    try:
        base.mkdir(parents=True, exist_ok=True)
        return base
    except OSError:  # e.g. a locked-down school PC: fall back to the temp folder
        fallback = Path(tempfile.gettempdir()) / config.APP_FOLDER_NAME
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def get_log_file() -> Path:
    return get_data_dir() / "app.log"


def get_settings_file() -> Path:
    return get_data_dir() / "settings.json"


def get_cache_file() -> Path:
    return get_data_dir() / "explanations_cache.json"
