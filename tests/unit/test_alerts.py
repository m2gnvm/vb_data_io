from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from vbdata.orchestration.alerts import Alert, send


def _alert() -> Alert:
    return Alert(
        job="__ASSET_JOB",
        step="fct_match:row_count",
        run_id="abc123",
        error="row count dropped",
        url="http://localhost:3000/runs/abc123",
    )


def test_alert_text_names_job_step_and_run() -> None:
    text = _alert().text
    assert "__ASSET_JOB / fct_match:row_count failed (run abc123)" in text
    assert "row count dropped" in text
    assert text.endswith("http://localhost:3000/runs/abc123")


def test_send_appends_to_inbox_and_posts_webhook(tmp_path: Path) -> None:
    posted: list[dict[str, Any]] = []
    inbox = tmp_path / "ops" / "alerts.jsonl"

    def fake_post(url: str, **kwargs: Any) -> None:
        posted.append({"url": url, **kwargs})

    send(_alert(), inbox, "https://hooks.example/abc", post=fake_post)
    send(_alert(), inbox, None, post=fake_post)

    lines = [json.loads(line) for line in inbox.read_text().splitlines()]
    assert [line["step"] for line in lines] == ["fct_match:row_count"] * 2
    assert len(posted) == 1
    assert posted[0]["url"] == "https://hooks.example/abc"
    assert "row count dropped" in posted[0]["json"]["text"]


def test_webhook_errors_never_raise(tmp_path: Path) -> None:
    def failing_post(url: str, **kwargs: Any) -> None:
        raise httpx.ConnectError("down")

    send(_alert(), tmp_path / "alerts.jsonl", "https://hooks.example/abc", post=failing_post)
    assert (tmp_path / "alerts.jsonl").exists()
