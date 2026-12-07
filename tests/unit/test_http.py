"""Tests for the polite HTTP client (no network: httpx.MockTransport)."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from vbdata.ingestion.http import FetchError, PoliteHttpClient


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def time(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def make_client(
    handler: Callable[[httpx.Request], httpx.Response], clock: FakeClock, **kwargs: float
) -> PoliteHttpClient:
    return PoliteHttpClient(
        "test-agent",
        transport=httpx.MockTransport(handler),
        sleep=clock.sleep,
        clock=clock.time,
        **kwargs,  # type: ignore[arg-type]
    )


def test_get_returns_content_and_sends_user_agent() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["User-Agent"])
        return httpx.Response(200, content=b"<html/>", headers={"content-type": "text/html"})

    with make_client(handler, FakeClock()) as client:
        result = client.get("https://example.test/a")
    assert result.content == b"<html/>"
    assert result.status_code == 200
    assert seen == ["test-agent"]


def test_retries_transient_errors_then_succeeds() -> None:
    responses = iter([httpx.Response(503), httpx.Response(429), httpx.Response(200, content=b"ok")])
    clock = FakeClock()
    with make_client(lambda _: next(responses), clock) as client:
        assert client.get("https://example.test/a").content == b"ok"
    assert client.request_count == 3


def test_gives_up_after_max_attempts() -> None:
    client = make_client(lambda _: httpx.Response(500), FakeClock(), max_attempts=2)
    with client, pytest.raises(FetchError) as exc_info:
        client.get("https://example.test/a")
    assert exc_info.value.status_code == 500
    assert client.request_count == 2


def test_not_found_is_not_retried() -> None:
    client = make_client(lambda _: httpx.Response(404), FakeClock())
    with client, pytest.raises(FetchError, match="HTTP 404"):
        client.get("https://example.test/missing")
    assert client.request_count == 1


def test_transport_errors_are_retried() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("boom", request=request)
        return httpx.Response(200, content=b"ok")

    with make_client(handler, FakeClock()) as client:
        assert client.get("https://example.test/a").content == b"ok"


def test_rate_limit_waits_between_requests() -> None:
    clock = FakeClock()
    with make_client(lambda _: httpx.Response(200), clock, min_interval_s=1.0) as client:
        client.get("https://example.test/a")
        clock.now += 0.25
        client.get("https://example.test/b")
    assert clock.sleeps == [pytest.approx(0.75)]
