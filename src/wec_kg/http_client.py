"""HTTP client with retry and domain-aware rate limiting."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

import requests

from .settings import CrawlConfig


@dataclass
class RateLimiter:
    """Simple domain-aware delay manager."""

    default_delay_seconds: float
    research_wur_delay_seconds: float
    _last_request_ts: float = 0.0

    def wait_for(self, url: str) -> None:
        """Sleep as needed to satisfy minimum delay before each request."""

        domain = urlparse(url).netloc.lower()
        delay = self.research_wur_delay_seconds if "research.wur.nl" in domain else self.default_delay_seconds

        now = time.monotonic()
        elapsed = now - self._last_request_ts
        remaining = delay - elapsed
        if remaining > 0:
            time.sleep(remaining)
        self._last_request_ts = time.monotonic()


class HttpClient:
    """Thin wrapper over requests.Session with retry and throttling."""

    def __init__(self, crawl_config: CrawlConfig) -> None:
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": crawl_config.user_agent})
        self._timeout = crawl_config.timeout_seconds
        self._max_retries = crawl_config.max_retries
        self._rate_limiter = RateLimiter(
            default_delay_seconds=crawl_config.default_delay_seconds,
            research_wur_delay_seconds=crawl_config.research_wur_delay_seconds,
        )

    def get(self, url: str, params: Optional[dict] = None) -> requests.Response:
        """GET with bounded retries and exponential backoff."""

        for attempt in range(self._max_retries):
            self._rate_limiter.wait_for(url)
            try:
                response = self._session.get(url, params=params, timeout=self._timeout)
                response.raise_for_status()
                return response
            except requests.RequestException as exc:
                if attempt == self._max_retries - 1:
                    raise
                backoff_seconds = 2 ** attempt
                logging.warning(
                    "Request failed (%s). Retrying in %ss [%s/%s]",
                    exc,
                    backoff_seconds,
                    attempt + 1,
                    self._max_retries,
                )
                time.sleep(backoff_seconds)

        raise RuntimeError("Unreachable retry state in HttpClient.get")
