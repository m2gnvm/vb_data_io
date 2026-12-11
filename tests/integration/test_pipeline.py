"""End-to-end, offline: fake sites -> Bronze -> Bronze tables -> dbt (Silver, Gold).

The whole dbt project (seeds, models, snapshot, data tests) runs on data
produced by the real pipeline code, for two leagues (PlusLiga, TAURON 1. Liga).
Covers idempotency, provider corrections (incremental Silver + history in
Bronze), mid-season transfers, SCD2, cross-league identity and the equality
of SQL- and Python-minted canonical IDs.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import httpx
import pytest

from tests.connectors.plusliga.fake_site import (
    AFTER_SEASON,
    SEASON,
    T1,
    T1_SEASON,
    W_SEASON,
    FakeSite,
    W,
)
from vbdata.connectors.plusliga.bronze_tables import load_bronze_tables
from vbdata.connectors.plusliga.crawler import PlusLigaCrawler
from vbdata.connectors.plusliga.urls import LEAGUES, PLUSLIGA
from vbdata.identity import mint_id
from vbdata.ingestion.bronze import BronzeStore
from vbdata.ingestion.http import PoliteHttpClient
from vbdata.lakehouse.catalog import open_catalog
from vbdata.pipelines import run_dbt

pytestmark = pytest.mark.integration


class Lake:
    def __init__(self, root: Path) -> None:
        self.bronze = BronzeStore(root / "bronze")
        self.lakehouse_dir = root / "lakehouse"
        self.gold = root / "gold" / "vbdata.duckdb"
        self.catalog = open_catalog(self.lakehouse_dir)

    def ingest(self, site: FakeSite, full_refresh: bool = False) -> None:
        client = PoliteHttpClient(
            "test", min_interval_s=0, transport=httpx.MockTransport(site.handler)
        )
        for league, season in ((PLUSLIGA, SEASON), (T1, T1_SEASON), (W, W_SEASON)):
            crawler = PlusLigaCrawler(
                client,
                self.bronze,
                full_refresh=full_refresh,
                now=lambda: AFTER_SEASON,
                league=league,
            )
            assert crawler.ingest_season(season).status == "succeeded"

    def load(self, leagues: tuple[str, ...] = tuple(LEAGUES)) -> int:
        loaded = 0
        for league in (LEAGUES[key] for key in leagues):
            report = load_bronze_tables(self.bronze, self.catalog, league)
            assert report.errors == []
            loaded += report.snapshots_loaded
        return loaded

    def dbt_build(self) -> None:
        assert run_dbt(["build", "--quiet"], self.lakehouse_dir, self.gold)

    def query(self, sql: str) -> list[tuple[object, ...]]:
        # dbt (in this process) keeps its DuckDB connection open; use the same config.
        with duckdb.connect(str(self.gold)) as con:
            return con.sql(sql).fetchall()


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Lake:
    lake = Lake(tmp_path_factory.mktemp("lake"))
    lake.ingest(FakeSite())
    lake.load()
    lake.dbt_build()
    return lake


def test_gold_standings(built: Lake) -> None:
    rows = built.query(
        "select position, team_name, wins, losses, league_points "
        "from gold.mart_standings where season_id = 'plusliga-2024' order by position"
    )
    assert rows == [(1, "Team Alpha", 2, 0, 6), (2, "Team Beta", 0, 2, 0)]
    rows = built.query(
        "select position, team_name, league_points "
        "from gold.mart_standings where season_id = 'tauron1liga-2024' order by position"
    )
    assert rows == [(1, "Alpha Juniors", 3), (2, "Delta Club", 0)]
    rows = built.query(
        "select position, team_name, league_points "
        "from gold.mart_standings where season_id = 'tauronligakobiet-2024' order by position"
    )
    assert rows == [(1, "Alpha Ladies", 3), (2, "Omega Ladies", 0)]


def test_layers_and_counts(built: Lake) -> None:
    assert built.query("select count(*) from silver.silver_matches") == [(4,)]
    assert built.query("select count(*) from gold.fct_set") == [(12,)]
    assert built.query("select count(*) from gold.fct_player_match_stats") == [(16,)]
    # 5 PlusLiga + 4 TAURON 1. Liga (one is PlusLiga's P102) + 2 women
    assert built.query("select count(*) from gold.dim_player") == [(10,)]
    assert built.query("select count(*) from gold.map_source_team_id") == [(6,)]
    assert built.query(
        "select competition_id, gender, tier from gold.dim_competition order by gender, tier"
    ) == [("plusliga", "men", 1), ("tauron1liga", "men", 2), ("tauronligakobiet", "women", 1)]


def test_sql_and_python_mint_the_same_ids(built: Lake) -> None:
    rows = built.query(
        "select entity_type, source_name, source_id, canonical_id "
        "from silver.silver_source_id_map where entity_type in ('team', 'player', 'match') "
        "and not (source_name = 'tauron1liga' and entity_type = 'player' and source_id = '602')"
    )
    assert {r[1] for r in rows} == {"plusliga", "tauron1liga", "tauronligakobiet"}
    for entity, source, source_id, canonical in rows:
        assert canonical == mint_id(str(entity), str(source), str(source_id))


def test_same_player_in_two_leagues_has_one_id(built: Lake) -> None:
    """1. Liga player 602 has P102's name and birth date: one canonical player."""
    p102 = mint_id("player", "plusliga", 102)
    assert built.query(
        "select canonical_id, match_rule from silver.silver_identity_overrides "
        "where entity_type = 'player' and source_name = 'tauron1liga' and source_id = '602'"
    ) == [(p102, "name_and_birth_date")]
    assert built.query(
        f"select season_id from gold.fct_player_match_stats where player_id = '{p102}' "
        "group by 1 order by 1"
    ) == [("plusliga-2024",), ("tauron1liga-2024",)]
    assert built.query(f"select count(*) from gold.dim_player where player_id = '{p102}'") == [(1,)]


def test_identity_never_crosses_genders(built: Lake) -> None:
    """Women's player 801 shares name and birth date with men's P101: not merged."""
    assert built.query(
        "select count(*) from silver.silver_identity_overrides "
        "where source_name = 'tauronligakobiet'"
    ) == [(0,)]
    women_p101 = mint_id("player", "tauronligakobiet", 801)
    assert built.query(
        f"select count(*) from gold.dim_player where player_id = '{women_p101}'"
    ) == [(1,)]
    assert women_p101 != mint_id("player", "plusliga", 101)


def test_team_merge_candidates_are_proposed_not_applied(built: Lake) -> None:
    rows = built.query(
        "select source_a, team_id_a, source_b, team_id_b, shared_words, already_merged "
        "from silver.silver_team_match_candidates"
    )
    assert rows == [("plusliga", 10, "tauron1liga", 30, ["alpha"], False)]


def test_mid_season_transfer_is_resolved_by_date(built: Lake) -> None:
    """Player 301 is only on Alpha's roster page, but played match 1001 for Beta."""
    rows = built.query(
        "select m.source_match_id, s.team_id from silver.silver_player_match_stats s "
        "join silver.silver_matches m using (match_id) "
        f"where s.player_id = '{mint_id('player', 'plusliga', 301)}' order by 1"
    )
    assert rows == [
        ("1001", mint_id("team", "plusliga", 20)),
        ("1002", mint_id("team", "plusliga", 10)),
    ]
    memberships = built.query(
        "select team_id, date_from, date_to from silver.silver_player_team_seasons "
        f"where player_id = '{mint_id('player', 'plusliga', 301)}' order by date_from"
    )
    assert [m[0] for m in memberships] == [
        mint_id("team", "plusliga", 20),
        mint_id("team", "plusliga", 10),
    ]  # the other-league stint with the same tour ID was ignored


def test_scd2_team_keys_on_facts(built: Lake) -> None:
    rows = built.query(
        "select count(*), count(home_team_sk), count(away_team_sk) from gold.fct_match"
    )
    assert rows == [(4, 4, 4)]
    assert built.query("select count(*), bool_and(is_current) from gold.dim_team_history") == [
        (6, True)
    ]


def test_form_uses_only_previous_matches(built: Lake) -> None:
    rows = built.query(
        "select f.form_matches, f.form_win_rate_last10 from gold.mart_team_form f "
        "join gold.dim_team t using (team_id) where t.team_name = 'Team Alpha' "
        "order by f.match_date"
    )
    assert rows == [(0, None), (1, 1.0)]


def test_rerun_idempotent_and_correction_flows_through(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    site = FakeSite()
    lake.ingest(site)
    assert lake.load() == 24  # PlusLiga 10 pages + TAURON 1. Liga 8 + women's league 6
    lake.dbt_build()
    assert lake.load() == 0  # nothing new in Bronze: nothing appended

    # The provider corrects a statistic and a player's height.
    site.points[(1001, 101)] = 41
    site.heights[101] = 199
    lake.ingest(site, full_refresh=True)
    assert lake.load() == 1  # only the changed player page is a new snapshot
    lake.dbt_build()  # incremental Silver picks up the new version

    player = mint_id("player", "plusliga", 101)
    match = mint_id("match", "plusliga", 1001)
    assert lake.query(
        f"select points_total from silver.silver_player_match_stats "
        f"where player_id = '{player}' and match_id = '{match}'"
    ) == [(41,)]
    # Bronze keeps both versions of the page (audit trail).
    history = lake.query(
        "select points_total from bronze.brz_plusliga__player_match_stats "
        "where player_id = 101 and match_id = 1001 order by _retrieved_at, _snapshot_id"
    )
    assert history == [(40,), (41,)]
    # The dbt snapshot recorded the height change as a new SCD2 version.
    assert lake.query(
        f"select height_cm, is_current from gold.dim_player_history "
        f"where player_id = '{player}' order by valid_from"
    ) == [(198, False), (199, True)]


def test_new_identity_match_repoints_rows_built_earlier(tmp_path: Path) -> None:
    """Incremental Silver must follow identity changes, not only new pages.

    1. Liga is loaded first: player 602's stats are built with a 1. Liga ID.
    When PlusLiga arrives, 602 is matched to PlusLiga's P102, so the rows built
    earlier must be re-pointed by a normal (incremental) run.
    """
    lake = Lake(tmp_path)
    lake.ingest(FakeSite())
    # As on a fresh Dagster start: every league's loader runs; the others have
    # nothing to load yet, which creates their (empty) Bronze tables.
    for other in ("plusliga", "tauronligakobiet"):
        empty = load_bronze_tables(BronzeStore(tmp_path / "empty"), lake.catalog, LEAGUES[other])
        assert empty.snapshots_loaded == 0
    lake.load(("tauron1liga",))
    lake.dbt_build()
    t1_id, p102 = mint_id("player", "tauron1liga", 602), mint_id("player", "plusliga", 102)
    stats = "select count(*) from silver.silver_player_match_stats where player_id = '{}'"
    assert lake.query(stats.format(t1_id)) == [(1,)]

    lake.load(("plusliga",))
    lake.dbt_build()  # incremental, no --full-refresh
    assert lake.query(stats.format(t1_id)) == [(0,)]
    assert lake.query(stats.format(p102)) == [(3,)]  # 2 PlusLiga matches + 1 in 1. Liga


def test_team_without_a_page_gets_its_name_from_the_schedule(tmp_path: Path) -> None:
    """PLS has no page for some team seasons (404): the crawl still succeeds and
    the team keeps its name, taken from the schedule (PlusLiga 2021/22 case)."""
    from vbdata.connectors.plusliga import urls

    site = FakeSite()
    site.missing.add(urls.team_season_url(T1_SEASON.tour_id, 40, T1.base_url))
    lake = Lake(tmp_path)
    lake.ingest(site)  # asserts every season succeeded
    lake.load()
    lake.dbt_build()
    assert lake.query(
        "select team_name from gold.mart_standings "
        "where season_id = 'tauron1liga-2024' order by position"
    ) == [("Alpha Juniors",), ("Delta Club",)]
