"""Silver table definitions and the Iceberg writer.

Every Silver table has an explicit Arrow schema and natural key. Writes are
**upserts** on that key: unchanged rows produce no new Iceberg snapshot,
changed rows (e.g. a corrected statistic) produce a new snapshot, and the
previous version stays readable through time travel.

``source_id_map`` is append-only: an identity mapping is never rewritten.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Any, Literal

import pyarrow as pa
import pyarrow.compute as pc
from pyiceberg.catalog import Catalog
from pyiceberg.table import Table

from vbdata.lakehouse.catalog import SILVER
from vbdata.models import SourceIdMapping

WriteMode = Literal["upsert", "append_new"]

_str, _int, _date, _bool = pa.string(), pa.int32(), pa.date32(), pa.bool_()
_ts = pa.timestamp("us", tz="UTC")

LINEAGE = [
    pa.field("source_name", _str),
    pa.field("source_record_id", _str),
    pa.field("ingestion_run_id", _str),
]


@dataclass(frozen=True)
class TableSpec:
    name: str
    schema: pa.Schema
    keys: tuple[str, ...]
    mode: WriteMode = "upsert"

    @property
    def identifier(self) -> str:
        return f"{SILVER}.{self.name}"


def _spec(
    name: str, keys: Sequence[str], fields: list[pa.Field], lineage: bool = True
) -> TableSpec:
    all_fields = fields + (LINEAGE if lineage else [pa.field("source_name", _str)])
    return TableSpec(name=name, schema=pa.schema(all_fields), keys=tuple(keys))


TABLES: dict[str, TableSpec] = {
    spec.name: spec
    for spec in [
        _spec("competitions", ["competition_id"], [
            pa.field("competition_id", _str), pa.field("name", _str),
            pa.field("country", _str), pa.field("gender", _str),
        ], lineage=False),
        _spec("seasons", ["season_id"], [
            pa.field("season_id", _str), pa.field("competition_id", _str),
            pa.field("name", _str), pa.field("start_year", _int), pa.field("end_year", _int),
            pa.field("start_date", _date), pa.field("end_date", _date),
        ], lineage=False),
        _spec("teams", ["team_id"], [
            pa.field("team_id", _str), pa.field("name", _str),
            pa.field("short_name", _str), pa.field("country", _str),
        ], lineage=False),
        _spec("team_seasons", ["season_id", "team_id"], [
            pa.field("season_id", _str), pa.field("team_id", _str), pa.field("team_name", _str),
        ]),
        _spec("venues", ["venue_id"], [
            pa.field("venue_id", _str), pa.field("name", _str), pa.field("city", _str),
            pa.field("country", _str), pa.field("capacity", _int),
        ], lineage=False),
        _spec("players", ["player_id"], [
            pa.field("player_id", _str), pa.field("full_name", _str),
            pa.field("first_name", _str), pa.field("last_name", _str),
            pa.field("birth_date", _date), pa.field("nationality", _str),
            pa.field("position", _str), pa.field("height_cm", _int),
        ]),
        _spec("player_team_seasons", ["season_id", "player_id", "team_id"], [
            pa.field("season_id", _str), pa.field("player_id", _str), pa.field("team_id", _str),
            pa.field("shirt_number", _int), pa.field("position", _str),
            pa.field("date_from", _date), pa.field("date_to", _date),
        ]),
        _spec("matches", ["match_id"], [
            pa.field("match_id", _str), pa.field("competition_id", _str),
            pa.field("season_id", _str), pa.field("home_team_id", _str),
            pa.field("away_team_id", _str), pa.field("match_date", _date),
            pa.field("start_time", _ts), pa.field("status", _str), pa.field("venue_id", _str),
            pa.field("phase", _str), pa.field("round", _int),
            pa.field("home_sets_won", _int), pa.field("away_sets_won", _int),
            pa.field("attendance", _int), pa.field("mvp_player_id", _str),
        ]),
        _spec("match_sets", ["match_id", "set_number"], [
            pa.field("match_id", _str), pa.field("set_number", _int),
            pa.field("home_points", _int), pa.field("away_points", _int),
            pa.field("duration_minutes", _int), pa.field("is_golden_set", _bool),
        ]),
        _spec("player_match_stats", ["match_id", "player_id"], [
            pa.field("match_id", _str), pa.field("player_id", _str), pa.field("team_id", _str),
            pa.field("sets_played", _int), pa.field("points_total", _int),
            pa.field("serve_attempts", _int), pa.field("serve_errors", _int),
            pa.field("service_aces", _int), pa.field("reception_attempts", _int),
            pa.field("reception_errors", _int), pa.field("positive_receptions", _int),
            pa.field("perfect_receptions", _int), pa.field("attack_attempts", _int),
            pa.field("attack_errors", _int), pa.field("attack_blocked", _int),
            pa.field("attack_kills", _int), pa.field("block_points", _int),
        ]),
        TableSpec(
            name="source_id_map",
            schema=pa.schema([
                pa.field("entity_type", _str), pa.field("source_name", _str),
                pa.field("source_id", _str), pa.field("canonical_id", _str),
                pa.field("source_label", _str), pa.field("created_at", _ts),
            ]),
            keys=("entity_type", "source_name", "source_id"),
            mode="append_new",
        ),
    ]
}  # fmt: skip


@dataclass(frozen=True)
class WriteResult:
    table: str
    rows_in: int
    inserted: int
    updated: int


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


def _load_or_create(catalog: Catalog, spec: TableSpec) -> Table:
    return catalog.create_table_if_not_exists(spec.identifier, schema=spec.schema)


def write_rows(catalog: Catalog, table_name: str, rows: list[dict[str, Any]]) -> WriteResult:
    spec = TABLES[table_name]
    data = to_arrow(spec, rows)
    if data.num_rows == 0:
        return WriteResult(table_name, 0, 0, 0)
    keys = list(spec.keys)
    if data.group_by(keys).aggregate([]).num_rows != data.num_rows:
        raise ValueError(f"{table_name}: duplicate rows for key {keys}")
    table = _load_or_create(catalog, spec)

    if spec.mode == "append_new":
        existing = table.scan(selected_fields=tuple(keys)).to_arrow()
        if existing.num_rows:
            seen = pc.binary_join_element_wise(*[existing[k] for k in keys], "\x1f")
            incoming = pc.binary_join_element_wise(*[data[k] for k in keys], "\x1f")
            data = data.filter(pc.invert(pc.is_in(incoming, value_set=seen)))
        if data.num_rows:
            table.append(data)
        return WriteResult(table_name, len(rows), data.num_rows, 0)

    result = table.upsert(data, join_cols=keys)
    return WriteResult(table_name, len(rows), result.rows_inserted, result.rows_updated)


def read_mappings(catalog: Catalog) -> list[SourceIdMapping]:
    spec = TABLES["source_id_map"]
    if not catalog.table_exists(spec.identifier):
        return []
    rows = catalog.load_table(spec.identifier).scan().to_arrow().to_pylist()
    return [SourceIdMapping(**{k: v for k, v in row.items() if k != "created_at"}) for row in rows]


def mapping_rows(mappings: Iterable[SourceIdMapping], now: datetime) -> list[dict[str, Any]]:
    return [{**m.model_dump(), "created_at": now} for m in mappings]
