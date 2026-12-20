"""Shared test setup.

* Every test gets its own empty data folder, so settings, logs and caches written by
  the code under test never touch the real user folder.
* The in-memory Wikipedia table is cleared between tests.
* `fake_internet` builds an httpx transport that answers from a dictionary of
  fake web pages, so no test ever needs a real internet connection.
"""
import json
from typing import Callable, Union

import httpx
import pytest

from glossary import glossary_builder

PageAnswer = Union[str, int, dict, Callable[[httpx.Request], httpx.Response]]

ALLOW_ALL_ROBOTS = "User-agent: *\nDisallow: /w/\n"


@pytest.fixture(autouse=True)
def isolated_data_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("LABEL_READER_DATA_DIR", str(tmp_path / "app-data"))
    monkeypatch.delenv("OCR_SPACE_API_KEY", raising=False)
    glossary_builder.reset_memory_cache()
    yield
    glossary_builder.reset_memory_cache()


class FakeInternet:
    """An httpx transport that serves fake pages and records every request."""

    def __init__(self, pages: dict[str, PageAnswer]):
        self.pages = pages
        self.requested_urls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requested_urls.append(url)
        answer = self.pages.get(url)
        if answer is None and url.endswith("/robots.txt"):
            answer = ALLOW_ALL_ROBOTS
        if answer is None:
            return httpx.Response(404, text="not found")
        if callable(answer):
            return answer(request)
        if isinstance(answer, int):
            return httpx.Response(answer, text="error")
        if isinstance(answer, dict):
            return httpx.Response(200, text=json.dumps(answer), headers={"content-type": "application/json"})
        return httpx.Response(200, text=answer)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def count(self, url_part: str) -> int:
        return sum(url_part in url for url in self.requested_urls)


@pytest.fixture
def fake_internet() -> Callable[[dict[str, PageAnswer]], FakeInternet]:
    return FakeInternet
