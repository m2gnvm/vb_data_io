"""Tests for Bronze Iceberg tables: append-only, idempotent per snapshot."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
from pyiceberg.catalog import Catalog

from vbdata.lakehouse.catalog import BRONZE, open_catalog
from vbdata.lakehouse.tables import TableSpec, append_rows, loaded_snapshot_ids

SPEC = TableSpec(
    BRONZE, "test_items", (pa.field("item_id", pa.int64()), pa.field("value", pa.int32()))
)
T0 = datetime(2026, 12, 8, tzinfo=UTC)


@pytest.fixture
def catalog(tmp_path: Path) -> Catalog:
    return open_catalog(tmp_path / "lakehouse")


def rows(snapshot_id: str, *values: int) -> list[dict[str, Any]]:
    return [
        {
            "item_id": i,
            "value": v,
            "_snapshot_id": snapshot_id,
            "_source_record_id": "1",
            "_retrieved_at": T0,
            "_ingestion_run_id": "run-1",
            "_content_fingerprint": "f",
            "_schema_version": "test.v1",
            "_loaded_at": T0,
        }
        for i, v in enumerate(values)
    ]


def test_append_then_reload_is_a_noop(catalog: Catalog) -> None:
    assert append_rows(catalog, SPEC, rows("snap-1", 10, 20)).appended == 2
    assert append_rows(catalog, SPEC, rows("snap-1", 10, 20)).appended == 0
    assert len(catalog.load_table(SPEC.identifier).snapshots()) == 1
    assert loaded_snapshot_ids(catalog, SPEC) == {"snap-1"}


def test_new_version_is_appended_and_history_kept(catalog: Catalog) -> None:
    append_rows(catalog, SPEC, rows("snap-1", 10))
    append_rows(catalog, SPEC, rows("snap-2", 11))  # the source corrected the value
    data = catalog.load_table(SPEC.identifier).scan().to_arrow()
    assert sorted(
        zip(data["_snapshot_id"].to_pylist(), data["value"].to_pylist(), strict=True)
    ) == [
        ("snap-1", 10),
        ("snap-2", 11),
    ]


def test_only_unseen_snapshots_are_appended(catalog: Catalog) -> None:
    append_rows(catalog, SPEC, rows("snap-1", 10))
    result = append_rows(catalog, SPEC, rows("snap-1", 10) + rows("snap-2", 11))
    assert (result.rows_in, result.appended) == (2, 1)


def test_empty_input_creates_nothing(catalog: Catalog) -> None:
    assert append_rows(catalog, SPEC, []).appended == 0
    assert not catalog.table_exists(SPEC.identifier)
    assert loaded_snapshot_ids(catalog, SPEC) == set()


def test_lineage_timestamps_are_stored_in_utc(catalog: Catalog) -> None:
    from zoneinfo import ZoneInfo

    local = datetime(2026, 12, 8, 1, 0, tzinfo=ZoneInfo("Europe/Warsaw"))
    data = rows("snap-1", 1)
    data[0]["_retrieved_at"] = local
    append_rows(catalog, SPEC, data)
    stored = catalog.load_table(SPEC.identifier).scan().to_arrow()["_retrieved_at"][0].as_py()
    assert stored == datetime(2026, 12, 8, 0, 0, tzinfo=UTC)


def test_new_column_evolves_the_schema(catalog: Catalog) -> None:
    append_rows(catalog, SPEC, rows("snap-1", 10))
    wider = TableSpec(BRONZE, SPEC.name, (*SPEC.fields, pa.field("note", pa.string())))
    new_rows = [{**r, "note": "added later"} for r in rows("snap-2", 11)]
    assert append_rows(catalog, wider, new_rows).appended == 1

    table = catalog.load_table(SPEC.identifier)
    assert "note" in table.schema().column_names
    data = table.scan().to_arrow().sort_by("_snapshot_id")
    assert data["note"].to_pylist() == [None, "added later"]  # old rows read NULL


def test_dbt_environment_creates_folders_on_a_fresh_install(tmp_path: Path) -> None:
    from vbdata.pipelines import dbt_environment

    env = dbt_environment(tmp_path / "lakehouse", tmp_path / "gold" / "vbdata.duckdb")
    assert (tmp_path / "lakehouse").is_dir()  # dbt can run (e.g. seeds) before any load
    assert (tmp_path / "gold").is_dir()
    assert env["VBDATA_GOLD_PATH"].endswith("vbdata.duckdb")
