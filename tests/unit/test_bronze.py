"""Tests for the Bronze store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from vbdata.ingestion.bronze import BronzeStore, RunManifest, SnapshotMeta, sha256_hex

T0 = datetime(2026, 12, 3, 20, 0, tzinfo=UTC)


def make_meta(payload: bytes, record_id: str = "1", at: datetime = T0) -> SnapshotMeta:
    return SnapshotMeta(
        source_name="plusliga",
        entity_type="match",
        source_record_id=record_id,
        source_url="https://example.test/1",
        final_url="https://example.test/1",
        retrieved_at=at,
        ingestion_run_id="run-1",
        http_status=200,
        content_type="text/html",
        payload_checksum=sha256_hex(payload),
        content_fingerprint=sha256_hex(payload),
        schema_version="test.v1",
        ingestion_status="parsed",
    )


def test_write_and_read_latest(tmp_path: Path) -> None:
    store = BronzeStore(tmp_path)
    store.write(make_meta(b"old"), b"old", "html")
    store.write(make_meta(b"new", at=T0 + timedelta(hours=1)), b"new", "html")

    latest = store.latest("plusliga", "match", "1")
    assert latest is not None
    assert latest.read_bytes() == b"new"
    assert latest.meta.payload_checksum == sha256_hex(b"new")
    # Both snapshots are kept (immutable history).
    assert len(list(store.record_dir("plusliga", "match", "1").glob("*.html"))) == 2


def test_same_timestamp_snapshots_keep_write_order(tmp_path: Path) -> None:
    """Regression: with equal timestamps the checksum decided the order, so an
    older snapshot could be returned as the latest one."""
    store = BronzeStore(tmp_path)
    for payload in (b"zzz-first", b"aaa-second", b"mmm-third"):
        store.write(make_meta(payload, at=T0), payload, "html")
        latest = store.latest("plusliga", "match", "1")
        assert latest is not None
        assert latest.read_bytes() == payload


def test_latest_of_unknown_record_is_none(tmp_path: Path) -> None:
    assert BronzeStore(tmp_path).latest("plusliga", "match", "42") is None


def test_iter_latest_returns_one_snapshot_per_record(tmp_path: Path) -> None:
    store = BronzeStore(tmp_path)
    store.write(make_meta(b"a", "1"), b"a", "html")
    store.write(make_meta(b"b", "2"), b"b", "html")
    store.write(make_meta(b"c", "2", T0 + timedelta(minutes=5)), b"c", "html")
    assert [s.read_bytes() for s in store.iter_latest("plusliga", "match")] == [b"a", b"c"]


def test_payload_without_meta_is_ignored(tmp_path: Path) -> None:
    """A crash between writing payload and meta must not produce a half snapshot."""
    store = BronzeStore(tmp_path)
    directory = store.record_dir("plusliga", "match", "1")
    directory.mkdir(parents=True)
    (directory / "20261203T000000000000Z_abc.html").write_bytes(b"partial")
    assert store.latest("plusliga", "match", "1") is None


def test_checksum_mismatch_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="checksum"):
        BronzeStore(tmp_path).write(make_meta(b"x"), b"y", "html")


def test_unsafe_record_id_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unsafe"):
        BronzeStore(tmp_path).record_dir("plusliga", "match", "../etc")


def test_write_manifest(tmp_path: Path) -> None:
    manifest = RunManifest(run_id="r1", source_name="plusliga", params={}, started_at=T0)
    manifest.count("match.new", 3)
    path = BronzeStore(tmp_path).write_manifest(manifest)
    assert RunManifest.model_validate_json(path.read_bytes()).counts == {"match.new": 3}
