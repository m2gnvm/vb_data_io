"""End-to-end, offline: fake site -> Bronze -> Silver (Iceberg) -> dbt -> Gold (DuckDB).

This is the M2 "definition of done" in one test file: the whole dbt project
(models + data tests) builds on data produced by the real pipeline code.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import httpx
import pytest

from tests.connectors.plusliga.fake_site import AFTER_SEASON, SEASON, FakeSite
from vbdata.connectors.plusliga.crawler import PlusLigaCrawler
from vbdata.ingestion.bronze import BronzeStore
from vbdata.ingestion.http import PoliteHttpClient
from vbdata.lakehouse.catalog import open_catalog
from vbdata.pipelines import load_plusliga_season, run_dbt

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

    def silver(self) -> None:
        load = load_plusliga_season(self.bronze, self.catalog, SEASON)
        assert load.errors == []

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
    lake.silver()
    lake.dbt_build()
    return lake


def test_gold_standings(built: Lake) -> None:
    rows = built.query(
        "select position, team_name, wins, losses, league_points "
        "from marts.mart_standings order by position"
    )
    # Team Alpha won both matches 3:0.
    assert rows == [(1, "Team Alpha", 2, 0, 6), (2, "Team Beta", 0, 2, 0)]


def test_gold_facts_and_dimensions(built: Lake) -> None:
    assert built.query("select count(*) from marts.fct_match") == [(2,)]
    assert built.query("select count(*) from marts.fct_set") == [(6,)]
    assert built.query("select count(*) from marts.fct_player_match_stats") == [(8,)]
    assert built.query("select count(*) from marts.dim_player") == [(4,)]
    mapped = built.query("select count(*) from marts.map_source_team_id")
    assert mapped == [(2,)]


def test_form_uses_only_previous_matches(built: Lake) -> None:
    rows = built.query(
        "select f.form_matches, f.form_win_rate_last10 from marts.mart_team_form f "
        "join marts.dim_team t using (team_id) where t.team_name = 'Team Alpha' "
        "order by f.match_date"
    )
    assert rows == [(0, None), (1, 1.0)]  # first match has no history: no leakage


def test_rerun_is_idempotent_and_correction_is_time_travelable(tmp_path: Path) -> None:
    lake = Lake(tmp_path)
    site = FakeSite()
    lake.ingest(site)
    lake.silver()
    stats = lake.catalog.load_table("silver.player_match_stats")
    first_snapshot = stats.current_snapshot()
    assert first_snapshot is not None

    lake.silver()  # nothing changed in Bronze
    assert len(lake.catalog.load_table("silver.player_match_stats").snapshots()) == 1

    site.points[(1001, 101)] = 41  # provider corrects a statistic
    lake.ingest(site, full_refresh=True)
    lake.silver()

    stats = lake.catalog.load_table("silver.player_match_stats")
    now = stats.scan().to_arrow().to_pylist()
    then = stats.scan(snapshot_id=first_snapshot.snapshot_id).to_arrow().to_pylist()
    assert sorted(r["points_total"] for r in now) != sorted(r["points_total"] for r in then)
    assert 41 in {r["points_total"] for r in now}
    assert 41 not in {r["points_total"] for r in then}
