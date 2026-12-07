"""A polite HTTP client: rate limited, with retries for transient failures."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx
import structlog
from tenacity import (
    RetryError,
    Retrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

log = structlog.get_logger(__name__)

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class FetchError(Exception):
    """A request failed permanently (non-retryable status, or retries exhausted)."""

    def __init__(self, url: str, reason: str, status_code: int | None = None) -> None:
        super().__init__(f"{url}: {reason}")
        self.url = url
        self.reason = reason
        self.status_code = status_code


class _RetryableStatusError(Exception):
    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


@dataclass(frozen=True)
class FetchResult:
    url: str
    final_url: str
    status_code: int
    content: bytes
    content_type: str


def _is_retryable(exc: BaseException) -> bool:
    return isinstance(exc, httpx.TransportError | _RetryableStatusError)


class PoliteHttpClient:
    """Sequential GET client that waits ``min_interval_s`` between requests.

    Retries transport errors and 429/5xx with exponential backoff. Any other
    non-2xx status (e.g. 404) fails immediately with :class:`FetchError`.
    """

    def __init__(
        self,
        user_agent: str,
        min_interval_s: float = 1.0,
        timeout_s: float = 30.0,
        max_attempts: int = 4,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept-Language": "pl,en;q=0.8"},
            timeout=timeout_s,
            follow_redirects=True,
            transport=transport,
        )
        self._min_interval_s = min_interval_s
        self._max_attempts = max_attempts
        self._sleep = sleep
        self._clock = clock
        self._last_request_at: float | None = None
        self.request_count = 0

    def __enter__(self) -> PoliteHttpClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def get(self, url: str) -> FetchResult:
        retrying = Retrying(
            stop=stop_after_attempt(self._max_attempts),
            wait=wait_exponential(multiplier=2, min=2, max=60),
            retry=retry_if_exception(_is_retryable),
            sleep=self._sleep,
            reraise=False,
        )
        try:
            return retrying(self._get_once, url)
        except RetryError as exc:
            last = exc.last_attempt.exception()
            status = last.status_code if isinstance(last, _RetryableStatusError) else None
            raise FetchError(
                url, f"gave up after {self._max_attempts} attempts: {last}", status
            ) from exc

    def _throttle(self) -> None:
        if self._last_request_at is not None:
            wait = self._min_interval_s - (self._clock() - self._last_request_at)
            if wait > 0:
                self._sleep(wait)
        self._last_request_at = self._clock()

    def _get_once(self, url: str) -> FetchResult:
        self._throttle()
        self.request_count += 1
        response = self._client.get(url)
        if response.status_code in RETRYABLE_STATUS:
            log.warning("http_retryable_status", url=url, status=response.status_code)
            raise _RetryableStatusError(response.status_code)
        if not response.is_success:
            raise FetchError(url, f"HTTP {response.status_code}", response.status_code)
        return FetchResult(
            url=url,
            final_url=str(response.url),
            status_code=response.status_code,
            content=response.content,
            content_type=response.headers.get("content-type", ""),
        )
