"""Tests for parsing Bronze snapshots into Bronze table rows."""

from __future__ import annotations

import csv
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from tests.connectors.plusliga import pages
from vbdata.connectors.plusliga.bronze_tables import (
    MATCH_SETS,
    MATCHES,
    PLAYER_CAREERS,
    PLAYER_MATCH_STATS,
    PLAYERS,
    SCHEDULE,
    TEAM_ROSTERS,
    rows_from_snapshot,
)
from vbdata.connectors.plusliga.urls import LEAGUES
from vbdata.identity import mint_id
from vbdata.ingestion.bronze import BronzeStore, Snapshot, SnapshotMeta, sha256_hex
from vbdata.pipelines import DBT_PROJECT_DIR

ALPHA, BETA = (10, "Team Alpha"), (20, "Team Beta")


def snapshot(tmp_path: Path, entity: str, record_id: str, html: str) -> Snapshot:
    payload = html.encode()
    meta = SnapshotMeta(
        source_name="plusliga",
        entity_type=entity,
        source_record_id=record_id,
        source_url="https://example.test",
        final_url="https://example.test",
        retrieved_at=datetime(2026, 12, 8, tzinfo=UTC),
        ingestion_run_id="run-1",
        http_status=200,
        content_type="text/html",
        payload_checksum=sha256_hex(payload),
        content_fingerprint="fp",
        schema_version="plusliga.v1",
        ingestion_status="parsed",
    )
    return BronzeStore(tmp_path).write(meta, payload, "html")


def test_snapshot_id_is_globally_unique(tmp_path: Path) -> None:
    snap = snapshot(tmp_path, "match", "1001", "<html/>")
    entity, record, stem = snap.snapshot_id.split("/")
    assert (entity, record) == ("match", "1001")
    assert stem.endswith(sha256_hex(b"<html/>")[:12])


def test_schedule_rows(tmp_path: Path) -> None:
    html = pages.schedule_page([pages.Game(1001, ALPHA, BETA), pages.Game(1002, BETA, ALPHA)])
    rows = rows_from_snapshot(snapshot(tmp_path, "schedule", "47", html))
    assert [(r["tour_id"], r["match_id"], r["team_a_id"]) for r in rows[SCHEDULE.name]] == [
        (47, 1001, 10),
        (47, 1002, 20),
    ]


def test_match_page_gives_match_and_set_rows(tmp_path: Path) -> None:
    html = pages.match_page(pages.MatchInfo(1001, ALPHA, BETA))
    rows = rows_from_snapshot(snapshot(tmp_path, "match", "1001", html))
    (match,) = rows[MATCHES.name]
    assert (match["home_team_id"], match["venue_name"], match["venue_capacity"]) == (
        10,
        "Hala Testowa",
        3000,
    )
    assert [s["set_number"] for s in rows[MATCH_SETS.name]] == [1, 2, 3]


def test_team_page_gives_roster_rows(tmp_path: Path) -> None:
    html = pages.team_page(47, "Team Alpha", [(101, "Jan Alfa", 7, "Przyjmujący")])
    rows = rows_from_snapshot(snapshot(tmp_path, "team_season", "47-10", html))
    roster = rows[TEAM_ROSTERS.name][0]
    assert (roster["tour_id"], roster["team_id"], roster["player_id"]) == (47, 10, 101)


def test_player_page_rows_and_career_links(tmp_path: Path) -> None:
    html = pages.player_page(
        "Tomasz Transfer",
        "T",
        [pages.StatsRow(1001), pages.StatsRow(1002)],
        career=[(20, "Team Beta", "01.09.2024", "15.09.2024")],
    )
    rows = rows_from_snapshot(snapshot(tmp_path, "player_season", "47-301", html))
    assert rows[PLAYERS.name][0]["full_name"] == "Tomasz Transfer"
    assert [r["match_id"] for r in rows[PLAYER_MATCH_STATS.name]] == [1001, 1002]
    stint, other_league = rows[PLAYER_CAREERS.name]
    assert (stint["team_source_id"], stint["team_tour_id"], stint["team_url_host"]) == (
        20,
        47,
        "www.tauronliga.pl",
    )
    assert stint["date_to"] == date(2024, 9, 15)
    # Same tour ID, different league: kept in Bronze, filtered out in Silver by host.
    assert other_league["team_url_host"] == "www.tauron1liga.pl"


def test_unknown_entity_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown entity"):
        rows_from_snapshot(snapshot(tmp_path, "referee", "1", "<html/>"))


def test_season_seed_matches_crawler_mapping() -> None:
    """dbt maps (league, tourId) -> season with a seed; it must agree with the crawler."""
    with (DBT_PROJECT_DIR / "seeds" / "pls_tours.csv").open() as f:
        rows = list(csv.DictReader(f))
    for league in LEAGUES.values():
        seed = {
            int(r["start_year"]): int(r["tour_id"]) for r in rows if r["source_name"] == league.key
        }
        assert seed == dict(league.season_tour_ids), league.key


def test_sources_seed_matches_leagues() -> None:
    """Every league is a source; gender keeps identity matching within one gender."""
    with (DBT_PROJECT_DIR / "seeds" / "sources.csv").open() as f:
        rows = {r["source_name"]: r for r in csv.DictReader(f)}
    assert set(rows) == set(LEAGUES)
    for league in LEAGUES.values():
        assert rows[league.key]["gender"] == league.gender


def test_site_seed_matches_league_hosts() -> None:
    """Career links are attributed to a league by host (pls_sites seed)."""
    with (DBT_PROJECT_DIR / "seeds" / "pls_sites.csv").open() as f:
        rows = list(csv.DictReader(f))
    for league in LEAGUES.values():
        assert {r["host"] for r in rows if r["source_name"] == league.key} == league.hosts


def test_mint_id_format() -> None:
    team = mint_id("team", "plusliga", 61)
    assert team == "tm_ca3b6e20cf15"  # same value the dbt macro produces (integration test)
    assert mint_id("team", "plusliga", "61") == team
    assert mint_id("player", "plusliga", 61).startswith("pl_")
