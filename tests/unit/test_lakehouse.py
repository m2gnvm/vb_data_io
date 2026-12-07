"""Tests for Silver Iceberg writes: upserts, idempotency, time travel, crosswalk."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from pyiceberg.catalog import Catalog

from vbdata.identity import IdentityResolver, mint_id
from vbdata.lakehouse.catalog import open_catalog
from vbdata.lakehouse.silver import mapping_rows, read_mappings, write_rows
from vbdata.models import SourceIdMapping

NOW = datetime(2026, 12, 7, tzinfo=UTC)


@pytest.fixture
def catalog(tmp_path: Path) -> Catalog:
    return open_catalog(tmp_path / "lakehouse")


def match_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "match_id": "mt_1",
        "competition_id": "plusliga",
        "season_id": "plusliga-2024",
        "home_team_id": "tm_a",
        "away_team_id": "tm_b",
        "match_date": date(2024, 9, 13),
        "start_time": datetime(2024, 9, 13, 18, 30, tzinfo=UTC),
        "status": "completed",
        "home_sets_won": 3,
        "away_sets_won": 1,
        "source_name": "plusliga",
        "source_record_id": "1001",
        "ingestion_run_id": "run-1",
    }
    row.update(overrides)
    return row


def snapshots(catalog: Catalog, table: str) -> int:
    return len(catalog.load_table(f"silver.{table}").snapshots())


def test_insert_then_noop_creates_no_snapshot(catalog: Catalog) -> None:
    first = write_rows(catalog, "matches", [match_row()])
    assert (first.inserted, first.updated) == (1, 0)
    again = write_rows(catalog, "matches", [match_row()])
    assert (again.inserted, again.updated) == (0, 0)
    assert snapshots(catalog, "matches") == 1


def test_correction_updates_row_and_keeps_history(catalog: Catalog) -> None:
    write_rows(catalog, "matches", [match_row(attendance=1500)])
    before = catalog.load_table("silver.matches").current_snapshot()
    assert before is not None

    result = write_rows(catalog, "matches", [match_row(attendance=1600)])
    assert (result.inserted, result.updated) == (1 - 1, 1)

    table = catalog.load_table("silver.matches")
    assert table.scan().to_arrow()["attendance"].to_pylist() == [1600]
    old = table.scan(snapshot_id=before.snapshot_id).to_arrow()["attendance"].to_pylist()
    assert old == [1500]  # time travel: the value before the correction


def test_duplicate_keys_in_input_are_rejected(catalog: Catalog) -> None:
    with pytest.raises(ValueError, match="duplicate"):
        write_rows(catalog, "matches", [match_row(), match_row()])


def test_enums_and_timezones_are_stored_cleanly(catalog: Catalog) -> None:
    from zoneinfo import ZoneInfo

    from vbdata.models import MatchStatus

    local = datetime(2024, 9, 13, 20, 30, tzinfo=ZoneInfo("Europe/Warsaw"))
    write_rows(catalog, "matches", [match_row(status=MatchStatus.COMPLETED, start_time=local)])
    row = catalog.load_table("silver.matches").scan().to_arrow().to_pylist()[0]
    assert row["status"] == "completed"
    assert row["start_time"] == datetime(2024, 9, 13, 18, 30, tzinfo=UTC)


def test_crosswalk_is_append_only_and_feeds_the_resolver(catalog: Catalog) -> None:
    resolver = IdentityResolver(read_mappings(catalog))
    team = resolver.resolve("team", "plusliga", 61, "Skra")
    assert team == mint_id("team", "plusliga", 61)
    assert (
        write_rows(catalog, "source_id_map", mapping_rows(resolver.new_mappings, NOW)).inserted == 1
    )

    # Writing the same mapping again is a no-op.
    again = write_rows(catalog, "source_id_map", mapping_rows(resolver.new_mappings, NOW))
    assert again.inserted == 0

    reloaded = IdentityResolver(read_mappings(catalog))
    assert reloaded.resolve("team", "plusliga", 61) == team
    assert reloaded.new_mappings == []


def test_crosswalk_never_rewrites_existing_mapping(catalog: Catalog) -> None:
    original = SourceIdMapping(
        entity_type="team", source_name="plusliga", source_id="61", canonical_id="tm_original"
    )
    changed = original.model_copy(update={"canonical_id": "tm_other"})
    write_rows(catalog, "source_id_map", mapping_rows([original], NOW))
    write_rows(catalog, "source_id_map", mapping_rows([changed], NOW))
    assert [m.canonical_id for m in read_mappings(catalog)] == ["tm_original"]
