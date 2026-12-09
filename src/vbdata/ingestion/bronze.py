"""Bronze layer: immutable raw snapshots plus ingestion metadata.

Layout::

    <root>/source=<source>/entity=<entity>/record_id=<id>/
        20261203T201500123456Z_<checksum12>.html        raw bytes, exactly as received
        20261203T201500123456Z_<checksum12>.meta.json   SnapshotMeta
    <root>/_runs/source=<source>/<run_id>.json          RunManifest

A snapshot is only written when its *content fingerprint* differs from the
latest snapshot of the same record. The fingerprint is a hash of the parsed
record, not of the raw bytes, because pages contain changing widgets
(e.g. "latest games") that would otherwise create a new snapshot every run.
Re-running ingestion therefore never duplicates unchanged records.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

SnapshotStatus = Literal["parsed", "parse_failed"]
RunStatus = Literal["running", "succeeded", "partial", "failed"]

_SAFE_ID = re.compile(r"^[A-Za-z0-9_.-]+$")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class SnapshotMeta(BaseModel):
    """Ingestion metadata stored next to every raw snapshot."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_name: str
    entity_type: str
    source_record_id: str
    source_url: str
    final_url: str
    retrieved_at: AwareDatetime
    ingestion_run_id: str
    http_status: int
    content_type: str
    payload_checksum: str  # sha256 of the raw bytes
    content_fingerprint: str  # sha256 of the parsed record (or raw bytes if parsing failed)
    schema_version: str  # version of the parser / source schema that produced the fingerprint
    ingestion_status: SnapshotStatus
    parse_error: str | None = None


class Snapshot(BaseModel):
    model_config = ConfigDict(frozen=True)

    meta: SnapshotMeta
    payload_path: Path

    @property
    def snapshot_id(self) -> str:
        """Globally unique: ``<entity>/<record_id>/<file stem>``."""
        stem = self.payload_path.name.split(".", 1)[0]
        return f"{self.meta.entity_type}/{self.meta.source_record_id}/{stem}"

    def read_bytes(self) -> bytes:
        return self.payload_path.read_bytes()


class RunFailure(BaseModel):
    entity_type: str
    source_record_id: str
    url: str
    error: str


class RunManifest(BaseModel):
    """Summary of one ingestion run, written even when the run fails."""

    run_id: str
    source_name: str
    params: dict[str, str]
    started_at: AwareDatetime
    finished_at: AwareDatetime | None = None
    status: RunStatus = "running"
    http_requests: int = 0
    counts: dict[str, int] = Field(default_factory=dict)
    failures: list[RunFailure] = Field(default_factory=list)

    def count(self, key: str, n: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + n


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class BronzeStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def record_dir(self, source: str, entity: str, record_id: str) -> Path:
        for part in (source, entity, record_id):
            if not _SAFE_ID.match(part):
                raise ValueError(f"unsafe path component: {part!r}")
        return self.root / f"source={source}" / f"entity={entity}" / f"record_id={record_id}"

    def latest(self, source: str, entity: str, record_id: str) -> Snapshot | None:
        """Most recent complete snapshot of a record, or ``None``."""
        directory = self.record_dir(source, entity, record_id)
        if not directory.is_dir():
            return None
        metas = sorted(directory.glob("*.meta.json"))
        if not metas:
            return None
        return self._load(metas[-1])

    def iter_snapshots(self, source: str, entity: str) -> Iterator[Snapshot]:
        """Every complete snapshot (all versions) of an entity type, oldest first per record."""
        base = self.root / f"source={source}" / f"entity={entity}"
        if not base.is_dir():
            return
        for directory in sorted(base.iterdir()):
            for meta in sorted(directory.glob("*.meta.json")):
                yield self._load(meta)

    def iter_latest(self, source: str, entity: str) -> Iterator[Snapshot]:
        """Latest snapshot of every record of an entity type."""
        base = self.root / f"source={source}" / f"entity={entity}"
        if not base.is_dir():
            return
        for directory in sorted(base.iterdir()):
            metas = sorted(directory.glob("*.meta.json"))
            if metas:
                yield self._load(metas[-1])

    def write(self, meta: SnapshotMeta, payload: bytes, extension: str) -> Snapshot:
        """Write a new immutable snapshot. The meta file is written last, so a
        snapshot without meta (e.g. after a crash) is ignored by readers."""
        if sha256_hex(payload) != meta.payload_checksum:
            raise ValueError("payload_checksum does not match payload")
        directory = self.record_dir(meta.source_name, meta.entity_type, meta.source_record_id)
        directory.mkdir(parents=True, exist_ok=True)
        # File names order snapshots, so a new one must sort after the previous
        # one even if both have the same timestamp (coarse or frozen clocks).
        stamp = _timestamp(meta.retrieved_at)
        previous = sorted(p.name for p in directory.glob("*.meta.json"))
        if previous and stamp <= previous[-1].split("_", 1)[0]:
            last = datetime.strptime(previous[-1].split("_", 1)[0], "%Y%m%dT%H%M%S%fZ").replace(
                tzinfo=UTC
            )
            stamp = _timestamp(last + timedelta(microseconds=1))
        stem = f"{stamp}_{meta.payload_checksum[:12]}"
        payload_path = directory / f"{stem}.{extension}"
        _atomic_write(payload_path, payload)
        _atomic_write(directory / f"{stem}.meta.json", meta.model_dump_json(indent=2).encode())
        return Snapshot(meta=meta, payload_path=payload_path)

    def write_manifest(self, manifest: RunManifest) -> Path:
        directory = self.root / "_runs" / f"source={manifest.source_name}"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{manifest.run_id}.json"
        _atomic_write(path, manifest.model_dump_json(indent=2).encode())
        return path

    @staticmethod
    def _load(meta_path: Path) -> Snapshot:
        meta = SnapshotMeta.model_validate_json(meta_path.read_bytes())
        stem = meta_path.name.removesuffix(".meta.json")
        payloads = [p for p in meta_path.parent.glob(f"{stem}.*") if p != meta_path]
        payloads = [p for p in payloads if not p.name.endswith(".tmp")]
        if len(payloads) != 1:
            raise FileNotFoundError(f"expected one payload for {meta_path}, found {len(payloads)}")
        return Snapshot(meta=meta, payload_path=payloads[0])


def _timestamp(moment: datetime) -> str:
    return moment.strftime("%Y%m%dT%H%M%S%fZ")
