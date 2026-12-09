"""End-to-end, offline: fake site -> Bronze -> Bronze tables -> dbt (Silver, Gold).

The whole dbt project (seeds, models, snapshot, data tests) runs on data
produced by the real pipeline code. Covers idempotency, provider corrections
(incremental Silver + history in Bronze), mid-season transfers, SCD2 and the
equality of SQL- and Python-minted canonical IDs.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import httpx
import pytest

from tests.connectors.plusliga.fake_site import AFTER_SEASON, SEASON, FakeSite
from vbdata.connectors.plusliga.bronze_tables import load_bronze_tables
from vbdata.connectors.plusliga.crawler import PlusLigaCrawler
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
        crawler = PlusLigaCrawler(
            client, self.bronze, full_refresh=full_refresh, now=lambda: AFTER_SEASON
        )
        assert crawler.ingest_season(SEASON).status == "succeeded"

    def load(self) -> int:
        report = load_bronze_tables(self.bronze, self.catalog)
        assert report.errors == []
        return report.snapshots_loaded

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
        "from gold.mart_standings order by position"
    )
    assert rows == [(1, "Team Alpha", 2, 0, 6), (2, "Team Beta", 0, 2, 0)]


def test_layers_and_counts(built: Lake) -> None:
    assert built.query("select count(*) from silver.silver_matches") == [(2,)]
    assert built.query("select count(*) from gold.fct_set") == [(6,)]
    assert built.query("select count(*) from gold.fct_player_match_stats") == [(10,)]
    assert built.query("select count(*) from gold.dim_player") == [(5,)]
    assert built.query("select count(*) from gold.map_source_team_id") == [(2,)]


def test_sql_and_python_mint_the_same_ids(built: Lake) -> None:
    rows = built.query(
        "select entity_type, source_id, canonical_id from silver.silver_source_id_map "
        "where entity_type in ('team', 'player', 'match')"
    )
    assert rows
    for entity, source_id, canonical in rows:
        assert canonical == mint_id(str(entity), "plusliga", str(source_id))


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
    assert rows == [(2, 2, 2)]
    assert built.query("select count(*), bool_and(is_current) from gold.dim_team_history") == [
        (2, True)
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
    assert lake.load() == 10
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
