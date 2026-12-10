"""Bronze tables of a PLS league: parsed source records, exactly as the source has them.

One Bronze HTML snapshot becomes rows in one or more tables (a match page
gives one ``plusliga_matches`` row plus its ``plusliga_match_sets`` rows).
Each league (source) has its own tables with the same schema, prefixed with
the league key: ``plusliga_*``, ``tauron1liga_*``.
Every version of every page is kept (append-only), with lineage columns.
Field names and IDs are PLS's own; canonical IDs, deduplication and business
rules are applied later in dbt.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

import pyarrow as pa
import structlog
from pydantic import BaseModel
from pyiceberg.catalog import Catalog

from vbdata.connectors.plusliga.parsers import (
    ParseError,
    parse_match,
    parse_player_season,
    parse_schedule,
    parse_team_season,
)
from vbdata.connectors.plusliga.urls import PLUSLIGA, League
from vbdata.ingestion.bronze import BronzeStore, Snapshot
from vbdata.lakehouse.catalog import BRONZE
from vbdata.lakehouse.tables import AppendResult, TableSpec, append_rows, loaded_snapshot_ids

log = structlog.get_logger(__name__)

_s, _i, _i64, _d, _b, _f = (
    pa.string(),
    pa.int32(),
    pa.int64(),
    pa.date32(),
    pa.bool_(),
    pa.float64(),
)
_ts = pa.timestamp("us", tz="UTC")
_TEAM_LINK = re.compile(r"/teams/id/(\d+)/tour/(\d+)")


def _spec(name: str, *fields: tuple[str, pa.DataType]) -> TableSpec:
    return TableSpec(BRONZE, f"plusliga_{name}", tuple(pa.field(n, t) for n, t in fields))


SCHEDULE = _spec(
    "schedule",
    ("tour_id", _i), ("match_id", _i64), ("phase_code", _s), ("phase_label", _s),
    ("start_time", _ts), ("team_a_id", _i64), ("team_b_id", _i64),
    ("team_a_name", _s), ("team_b_name", _s), ("team_a_sets", _i), ("team_b_sets", _i),
    ("match_date", _d),  # added with plusliga.v2 (schema evolution, NULL in older rows)
)  # fmt: skip
MATCHES = _spec(
    "matches",
    ("match_id", _i64), ("home_team_id", _i64), ("home_team_name", _s),
    ("away_team_id", _i64), ("away_team_name", _s), ("start_time", _ts),
    ("home_sets", _i), ("away_sets", _i), ("phase", _s), ("round", _i), ("match_number", _s),
    ("mvp_player_id", _i64), ("mvp_name", _s), ("attendance", _i),
    ("referees", pa.list_(_s)), ("venue_name", _s), ("venue_address", _s),
    ("venue_city", _s), ("venue_capacity", _i),
)  # fmt: skip
MATCH_SETS = _spec(
    "match_sets",
    ("match_id", _i64), ("set_number", _i), ("is_golden_set", _b),
    ("duration_minutes", _i), ("home_points", _i), ("away_points", _i),
)  # fmt: skip
TEAM_SEASONS = _spec("team_seasons", ("tour_id", _i), ("team_id", _i64), ("team_name", _s))
TEAM_ROSTERS = _spec(
    "team_rosters",
    ("tour_id", _i), ("team_id", _i64), ("player_id", _i64), ("player_name", _s),
    ("shirt_number", _i), ("position_label", _s),
)  # fmt: skip
PLAYERS = _spec(
    "players",
    ("tour_id", _i), ("player_id", _i64), ("full_name", _s), ("current_team_name", _s),
    ("birth_date", _d), ("height_cm", _i), ("weight_kg", _i), ("spike_reach_cm", _i),
    ("position_label", _s),
)  # fmt: skip
PLAYER_CAREERS = _spec(
    "player_careers",
    ("tour_id", _i), ("player_id", _i64), ("date_from", _d), ("date_to", _d),
    ("position_label", _s), ("shirt_number", _i), ("team_name", _s), ("team_url", _s),
    # Parsed from team_url. Links to other leagues (e.g. tauron1liga.pl) have
    # their own tour IDs, so team_url_host must be checked before using them.
    ("team_url_host", _s), ("team_source_id", _i64), ("team_tour_id", _i),
)  # fmt: skip
PLAYER_MATCH_STATS = _spec(
    "player_match_stats",
    ("tour_id", _i), ("player_id", _i64), ("match_id", _i64), ("sets_played", _i),
    ("points_total", _i), ("break_points", _i), ("points_balance", _i),
    ("serve_total", _i), ("serve_errors", _i), ("serve_aces", _i), ("serve_eff_pct", _f),
    ("reception_total", _i), ("reception_errors", _i),
    ("reception_positive_pct", _f), ("reception_perfect_pct", _f),
    ("attack_total", _i), ("attack_errors", _i), ("attack_blocked", _i), ("attack_kills", _i),
    ("attack_kill_pct", _f), ("attack_eff_pct", _f),
    ("block_points", _i), ("block_touches", _i), ("digs", _i), ("assists", _i),
)  # fmt: skip

# entity -> (marker table written last, child tables)
ENTITY_TABLES: dict[str, tuple[TableSpec, tuple[TableSpec, ...]]] = {
    "schedule": (SCHEDULE, ()),
    "match": (MATCHES, (MATCH_SETS,)),
    "team_season": (TEAM_SEASONS, (TEAM_ROSTERS,)),
    "player_season": (PLAYERS, (PLAYER_CAREERS, PLAYER_MATCH_STATS)),
}
ALL_TABLES = [spec for marker, children in ENTITY_TABLES.values() for spec in (*children, marker)]


def for_league(spec: TableSpec, league: League) -> TableSpec:
    """The same table for another league: plusliga_matches -> tauron1liga_matches."""
    return replace(spec, name=spec.name.replace("plusliga_", f"{league.key}_", 1))


def all_tables(league: League = PLUSLIGA) -> list[TableSpec]:
    return [for_league(spec, league) for spec in ALL_TABLES]


Rows = dict[str, list[dict[str, Any]]]


def _dump(model: BaseModel, **extra: Any) -> dict[str, Any]:
    return {**model.model_dump(), **extra}


def _tour_and_id(record_id: str) -> tuple[int, int]:
    tour, entity_id = record_id.split("-", 1)
    return int(tour), int(entity_id)


def rows_from_snapshot(snapshot: Snapshot) -> Rows:
    """Parse one Bronze snapshot into rows per Bronze table (without lineage)."""
    entity, record_id = snapshot.meta.entity_type, snapshot.meta.source_record_id
    html = snapshot.read_bytes()
    rows: Rows = defaultdict(list)

    if entity == "schedule":
        tour = int(record_id)
        for e in parse_schedule(html, tour).entries:
            rows[SCHEDULE.name].append(
                _dump(e, tour_id=tour, team_a_id=e.team_ids[0], team_b_id=e.team_ids[1])
            )
    elif entity == "match":
        page = parse_match(html, int(record_id))
        venue = page.venue
        rows[MATCHES.name].append(
            _dump(
                page,
                venue_name=venue.name if venue else None,
                venue_address=venue.address if venue else None,
                venue_city=venue.city if venue else None,
                venue_capacity=venue.capacity if venue else None,
            )
        )
        rows[MATCH_SETS.name] += [_dump(s, match_id=page.match_id) for s in page.sets]
    elif entity == "team_season":
        tour, team_id = _tour_and_id(record_id)
        team = parse_team_season(html, tour, team_id)
        rows[TEAM_SEASONS.name].append(_dump(team))
        rows[TEAM_ROSTERS.name] += [
            _dump(r, tour_id=tour, team_id=team_id, player_name=r.name) for r in team.roster
        ]
    elif entity == "player_season":
        tour, player_id = _tour_and_id(record_id)
        player = parse_player_season(html, tour, player_id)
        rows[PLAYERS.name].append(_dump(player))
        for c in player.career:
            link = _TEAM_LINK.search(c.team_url or "")
            rows[PLAYER_CAREERS.name].append(
                _dump(
                    c,
                    tour_id=tour,
                    player_id=player_id,
                    team_url_host=urlparse(c.team_url).hostname if c.team_url else None,
                    team_source_id=int(link.group(1)) if link else None,
                    team_tour_id=int(link.group(2)) if link else None,
                )
            )
        rows[PLAYER_MATCH_STATS.name] += [
            _dump(m, tour_id=tour, player_id=player_id) for m in player.matches
        ]
    else:
        raise ValueError(f"unknown entity {entity!r}")
    return rows


@dataclass
class BronzeLoad:
    snapshots_loaded: int = 0
    snapshots_skipped: int = 0  # already loaded, or stored as parse_failed
    results: list[AppendResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def load_bronze_tables(
    store: BronzeStore, catalog: Catalog, league: League = PLUSLIGA
) -> BronzeLoad:
    """Append every Bronze snapshot of a league that is not in its Bronze tables yet."""
    report = BronzeLoad()
    loaded_at = datetime.now(UTC)
    for entity, (marker, children) in ENTITY_TABLES.items():
        done = loaded_snapshot_ids(catalog, for_league(marker, league))
        batch: Rows = defaultdict(list)
        for snap in store.iter_snapshots(league.key, entity):
            if snap.snapshot_id in done or snap.meta.ingestion_status != "parsed":
                report.snapshots_skipped += 1
                continue
            try:
                parsed = rows_from_snapshot(snap)
            except ParseError as exc:
                report.errors.append(f"{snap.snapshot_id}: {exc}")
                continue
            lineage = {
                "_snapshot_id": snap.snapshot_id,
                "_source_record_id": snap.meta.source_record_id,
                "_retrieved_at": snap.meta.retrieved_at,
                "_ingestion_run_id": snap.meta.ingestion_run_id,
                "_content_fingerprint": snap.meta.content_fingerprint,
                "_schema_version": snap.meta.schema_version,
                "_loaded_at": loaded_at,
            }
            for table, table_rows in parsed.items():
                batch[table] += [{**row, **lineage} for row in table_rows]
            report.snapshots_loaded += 1
        # Children first, the marker table last: if a load is interrupted, the
        # snapshot is not marked as loaded and is retried (children dedupe by
        # _snapshot_id, so nothing is appended twice).
        # rows are keyed by the PlusLiga spec names; write them to this league's tables
        for spec in (*children, marker):
            target = for_league(spec, league)
            # Create the table even without rows: dbt reads every league's tables,
            # so a league with no data yet must still have (empty) tables.
            catalog.create_table_if_not_exists(target.identifier, schema=target.schema)
            result = append_rows(catalog, target, batch.get(spec.name, []))
            report.results.append(result)
            log.info("bronze_table_appended", table=target.name, appended=result.appended)
    return report
