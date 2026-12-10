"""Failure alerts, independent of the orchestrator.

Dagster calls ``send`` from a run-failure sensor (any failed run) and from the
quality checks (any check with status ``fail``). Every alert is:

1. logged as a structured ``pipeline_alert`` event,
2. appended to ``<data_dir>/ops/alerts.jsonl`` (a local alert inbox), and
3. posted to a Slack-compatible webhook if ``VBDATA_ALERT_WEBHOOK_URL`` is set.

Alerting must never fail the pipeline itself, so every channel is best effort.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import structlog

from vbdata.config import Settings

log = structlog.get_logger(__name__)

WEBHOOK_ENV = "VBDATA_ALERT_WEBHOOK_URL"


@dataclass(frozen=True)
class Alert:
    job: str  # Dagster job, e.g. "__ASSET_JOB" or "plusliga_crawl"
    step: str | None  # failed step or check, e.g. "fct_match:row_count"
    run_id: str | None
    error: str
    url: str | None = None  # link to the run in the UI
    raised_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    @property
    def text(self) -> str:
        where = f"{self.job} / {self.step}" if self.step else self.job
        run = f" (run {self.run_id})" if self.run_id else ""
        link = f"\n{self.url}" if self.url else ""
        return f"vbdata: {where} failed{run}: {self.error}{link}"


def alert_inbox(settings: Settings) -> Path:
    return settings.data_dir / "ops" / "alerts.jsonl"


def run_url(run_id: str) -> str:
    """Link to a run in the Dagster UI."""
    base = os.environ.get("VBDATA_DAGSTER_URL", "http://localhost:3000")
    return f"{base}/runs/{run_id}"


def webhook_url() -> str | None:
    return os.environ.get(WEBHOOK_ENV) or None


def send(
    alert: Alert,
    inbox: Path,
    webhook: str | None,
    post: Callable[..., Any] = httpx.post,
) -> None:
    log.error("pipeline_alert", **asdict(alert))
    try:
        inbox.parent.mkdir(parents=True, exist_ok=True)
        with inbox.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(alert)) + "\n")
    except OSError as exc:
        log.warning("alert_inbox_failed", error=str(exc))
    if webhook:
        try:
            post(webhook, json={"text": alert.text}, timeout=10)
        except httpx.HTTPError as exc:
            log.warning("alert_webhook_failed", error=str(exc))


def notify(alert: Alert) -> None:
    """Send an alert through every configured channel."""
    send(alert, alert_inbox(Settings.from_env()), webhook_url())
