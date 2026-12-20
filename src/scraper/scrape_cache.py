"""A small JSON cache for scraped results.

Saving scraped explanations means the same ingredient is not downloaded again for
30 days. This makes repeat scans faster, keeps the number of requests to Wikipedia
low, and lets earlier results work offline. Any problem with the cache file is
logged and ignored: the cache is a speed-up, never a requirement.
"""
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Optional

import config

logger = logging.getLogger(__name__)

SECONDS_PER_DAY = 24 * 60 * 60
SAVED_AT_KEY = "saved_at"
VALUE_KEY = "value"


class ScrapeCache:
    """Key -> value store that forgets entries older than `max_age_days`."""

    def __init__(self, path: Optional[Path], max_age_days: int = config.SCRAPE_CACHE_DAYS):
        self._path = path
        self._max_age_seconds = max_age_days * SECONDS_PER_DAY
        self._entries: dict[str, dict[str, Any]] = self._load()
        self._changed = False

    def _load(self) -> dict[str, dict[str, Any]]:
        if self._path is None:
            return {}
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            logger.warning("Cache file is damaged; starting with an empty cache")
            return {}
        return data if isinstance(data, dict) else {}

    def get(self, key: str) -> Any:
        entry = self._entries.get(key)
        if not isinstance(entry, dict):
            return None
        age = time.time() - float(entry.get(SAVED_AT_KEY, 0))
        return entry.get(VALUE_KEY) if age <= self._max_age_seconds else None

    def put(self, key: str, value: Any) -> None:
        self._entries[key] = {SAVED_AT_KEY: time.time(), VALUE_KEY: value}
        self._changed = True

    def save(self) -> None:
        if self._path is None or not self._changed:
            return
        temporary_path = self._path.with_suffix(".tmp")
        try:
            temporary_path.write_text(json.dumps(self._entries), encoding="utf-8")
            os.replace(temporary_path, self._path)
            self._changed = False
        except OSError:
            logger.warning("Could not save the cache file", exc_info=True)
