"""Iceberg table specs and append-only writes.

Python only writes **Bronze tables**: source records exactly as parsed, one
set of rows per Bronze snapshot, never updated (ELT, see ADR-005). Every row
carries the ``_snapshot_id`` of the raw page it came from, so loads are
idempotent: a snapshot already present in a table is never appended again.
Cleaning, deduplication and modelling happen in dbt (Silver and Gold).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import structlog
from pyiceberg.catalog import Catalog

log = structlog.get_logger(__name__)

LINEAGE_FIELDS = [
    pa.field("_snapshot_id", pa.string()),  # <entity>/<record_id>/<snapshot file stem>
    pa.field("_source_record_id", pa.string()),
    pa.field("_retrieved_at", pa.timestamp("us", tz="UTC")),
    pa.field("_ingestion_run_id", pa.string()),
    pa.field("_content_fingerprint", pa.string()),
    pa.field("_schema_version", pa.string()),
    pa.field("_loaded_at", pa.timestamp("us", tz="UTC")),
]


@dataclass(frozen=True)
class TableSpec:
    namespace: str
    name: str
    fields: tuple[pa.Field, ...]

    @property
    def identifier(self) -> str:
        return f"{self.namespace}.{self.name}"

    @property
    def schema(self) -> pa.Schema:
        return pa.schema([*self.fields, *LINEAGE_FIELDS])


@dataclass(frozen=True)
class AppendResult:
    table: str
    rows_in: int
    appended: int


def _clean(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.astimezone(UTC)
    return value


def to_arrow(spec: TableSpec, rows: Iterable[Mapping[str, Any]]) -> pa.Table:
    names = spec.schema.names
    data = [{name: _clean(row.get(name)) for name in names} for row in rows]
    return pa.Table.from_pylist(data, schema=spec.schema)


def loaded_snapshot_ids(catalog: Catalog, spec: TableSpec) -> set[str]:
    """Bronze snapshots already present in a table."""
    if not catalog.table_exists(spec.identifier):
        return set()
    table = catalog.load_table(spec.identifier)
    ids = table.scan(selected_fields=("_snapshot_id",)).to_arrow()["_snapshot_id"]
    return set(pc.unique(ids).to_pylist())


def append_rows(catalog: Catalog, spec: TableSpec, rows: list[dict[str, Any]]) -> AppendResult:
    """Append rows of snapshots that are not in the table yet (idempotent)."""
    data = to_arrow(spec, rows)
    if data.num_rows == 0:
        return AppendResult(spec.name, 0, 0)
    table = catalog.create_table_if_not_exists(spec.identifier, schema=spec.schema)
    new_columns = set(spec.schema.names) - set(table.schema().column_names)
    if new_columns:
        # Schema evolution: add the new columns (metadata only, no rewrite).
        # Rows written before the change read them as NULL.
        with table.update_schema() as update:
            update.union_by_name(spec.schema)
        log.info("bronze_table_evolved", table=spec.name, added=sorted(new_columns))
    done = loaded_snapshot_ids(catalog, spec)
    if done:
        data = data.filter(pc.invert(pc.is_in(data["_snapshot_id"], value_set=pa.array(done))))
    if data.num_rows:
        table.append(data)
    return AppendResult(spec.name, len(rows), data.num_rows)
