"""User settings (text size, colours, speech speed ...) saved between runs.

Settings are stored as a small JSON file. Loading is defensive: a missing, empty or
damaged file never stops the app; it simply falls back to the defaults.
"""
import json
import logging
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Optional

import app_paths
import config

logger = logging.getLogger(__name__)

THEME_LIGHT = "light"
THEME_DARK = "dark"
VALID_THEMES = (THEME_LIGHT, THEME_DARK)


@dataclass
class UserSettings:
    theme: str = THEME_LIGHT
    font_size: int = config.DEFAULT_FONT_SIZE
    speech_rate: int = config.DEFAULT_SPEECH_RATE
    read_summary_automatically: bool = True
    speak_status_messages: bool = True
    look_up_online: bool = True
    ocr_api_key: str = ""

    def validated(self) -> "UserSettings":
        """Return a copy where every value is inside its allowed range."""
        return UserSettings(
            theme=self.theme if self.theme in VALID_THEMES else THEME_LIGHT,
            font_size=clamp(int(self.font_size), config.MIN_FONT_SIZE, config.MAX_FONT_SIZE),
            speech_rate=clamp(int(self.speech_rate), config.MIN_SPEECH_RATE, config.MAX_SPEECH_RATE),
            read_summary_automatically=bool(self.read_summary_automatically),
            speak_status_messages=bool(self.speak_status_messages),
            look_up_online=bool(self.look_up_online),
            ocr_api_key=str(self.ocr_api_key).strip(),
        )


def clamp(value: int, lowest: int, highest: int) -> int:
    return max(lowest, min(highest, value))


def load_settings(path: Optional[Path] = None) -> UserSettings:
    """Read settings from disk; any problem gives the default settings."""
    path = path or app_paths.get_settings_file()
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return UserSettings()
    except (OSError, ValueError):
        logger.warning("Settings file is unreadable; using defaults", exc_info=True)
        return UserSettings()
    if not isinstance(stored, dict):
        return UserSettings()

    known_names = {item.name for item in fields(UserSettings)}
    values = {name: value for name, value in stored.items() if name in known_names}
    try:
        return UserSettings(**values).validated()
    except (TypeError, ValueError):
        logger.warning("Settings file has invalid values; using defaults")
        return UserSettings()


def save_settings(settings: UserSettings, path: Optional[Path] = None) -> bool:
    """Write settings to disk. Returns False (and logs) instead of crashing."""
    path = path or app_paths.get_settings_file()
    temporary_path = path.with_suffix(".tmp")
    try:
        temporary_path.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
        os.replace(temporary_path, path)  # atomic: never leaves a half-written file
        return True
    except OSError:
        logger.warning("Could not save settings", exc_info=True)
        return False


def resolve_ocr_api_key(settings: UserSettings) -> str:
    """Own key from settings, then the environment variable, then the shared demo key."""
    return (
        settings.ocr_api_key
        or os.getenv(config.OCR_API_KEY_ENV_VARIABLE, "").strip()
        or config.DEMO_OCR_API_KEY
    )
