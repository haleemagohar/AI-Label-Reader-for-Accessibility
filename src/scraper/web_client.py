"""A polite, defensive web client used by the scrapers.

"Polite" means it:
* sends an honest User-Agent with contact details (Wikipedia requires this);
* checks each site's robots.txt and never downloads pages the site forbids;
* limits how many requests run at the same time (an asyncio.Semaphore).

"Defensive" means a failed download never crashes the app: `fetch_html` returns
None on any network problem and the caller simply skips that explanation.
"""
import asyncio
import logging
from typing import Optional
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

import config

logger = logging.getLogger(__name__)

HTTP_OK = 200
HTTP_CLIENT_ERROR = 400
HTTP_SERVER_ERROR = 500


class PoliteWebClient:
    """Async HTTP client that respects robots.txt and a concurrency limit.

    Use it with `async with PoliteWebClient() as client: html = await client.fetch_html(url)`.
    `transport` lets the tests replace the internet with fake pages.
    """

    def __init__(
        self,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        max_concurrent_requests: int = config.MAX_CONCURRENT_REQUESTS,
        timeout_seconds: float = config.SCRAPE_TIMEOUT_SECONDS,
    ):
        self._client = httpx.AsyncClient(
            headers={"User-Agent": config.USER_AGENT},
            timeout=timeout_seconds,
            follow_redirects=True,
            transport=transport,
        )
        self._semaphore = asyncio.Semaphore(max_concurrent_requests)
        self._robots_rules: dict[str, Optional[RobotFileParser]] = {}
        self._robots_lock = asyncio.Lock()

    async def __aenter__(self) -> "PoliteWebClient":
        return self

    async def __aexit__(self, *exception_info) -> None:
        await self._client.aclose()

    async def _load_robots_rules(self, site: str) -> Optional[RobotFileParser]:
        """Download and parse robots.txt once per site. None means 'do not scrape'."""
        try:
            async with self._semaphore:
                response = await self._client.get(f"{site}/robots.txt")
        except httpx.HTTPError as error:
            logger.warning("robots.txt for %s could not be read: %s", site, error)
            return None

        rules = RobotFileParser()
        if response.status_code >= HTTP_SERVER_ERROR:
            return None  # the site is having problems: stay away for now
        if response.status_code >= HTTP_CLIENT_ERROR:
            rules.parse([])  # no robots.txt (404): everything is allowed
        else:
            rules.parse(response.text.splitlines())
        return rules

    async def is_allowed(self, url: str) -> bool:
        """True if the site's robots.txt allows our User-Agent to fetch this URL."""
        parts = urlsplit(url)
        site = f"{parts.scheme}://{parts.netloc}"
        async with self._robots_lock:  # several lookups may start at once; load rules only once
            if site not in self._robots_rules:
                self._robots_rules[site] = await self._load_robots_rules(site)
        rules = self._robots_rules[site]
        return rules is not None and rules.can_fetch(config.USER_AGENT, url)

    async def fetch_html(self, url: str) -> Optional[str]:
        """Download a page. Returns None (and logs why) on any failure instead of raising."""
        if not await self.is_allowed(url):
            logger.info("Skipping %s (not allowed by robots.txt or site unavailable)", url)
            return None
        try:
            async with self._semaphore:
                response = await self._client.get(url)
        except httpx.HTTPError as error:
            logger.warning("Could not fetch %s: %s", url, error)
            return None
        if response.status_code != HTTP_OK:
            logger.info("%s returned status %s", url, response.status_code)
            return None
        return response.text
