"""Dagster definitions: they load, the asset graph is wired, the schedule behaves."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import dagster as dg
import pytest

from vbdata.connectors.plusliga.bronze_tables import all_tables
from vbdata.connectors.plusliga.urls import LEAGUES
from vbdata.orchestration.automation import plusliga_nightly
from vbdata.orchestration.definitions import defs
from vbdata.orchestration.ingest import LEAGUE_ASSETS, PAGES, SEASONS, pages_key
from vbdata.quality import CHECK_TARGETS

GRAPH = defs.resolve_asset_graph()
WARSAW = ZoneInfo("Europe/Warsaw")


def key(*path: str) -> dg.AssetKey:
    return dg.AssetKey(list(path))


def test_definitions_load() -> None:
    dg.Definitions.validate_loadable(defs)


@pytest.mark.parametrize("league", sorted(LEAGUES))
def test_bronze_tables_follow_their_league_pages(league: str) -> None:
    for spec in all_tables(LEAGUES[league]):
        node = GRAPH.get(key("bronze", spec.name))
        assert node.parent_keys == {pages_key(LEAGUES[league])}
        assert node.automation_condition is not None


def test_every_league_has_its_own_ingestion() -> None:
    assert set(LEAGUE_ASSETS) == {"plusliga", "tauron1liga", "tauronligakobiet"}
    t1 = LEAGUE_ASSETS["tauron1liga"]
    assert GRAPH.get(t1.pages_key).partitions_def == t1.seasons
    assert "2024" in t1.seasons.get_partition_keys()
    # separate HTTP pools: both sites can be crawled at once, each politely
    assert GRAPH.assets_def_for_key(t1.pages_key).op.pool == "tauron1liga_http"
    assert defs.get_schedule_def("tauron1liga_nightly").cron_schedule == "0 5 * * *"
    assert defs.resolve_job_def("tauron1liga_crawl")


def test_union_views_read_every_league() -> None:
    parents = GRAPH.get(key("bronze", "brz_pls__matches")).parent_keys
    assert parents == {
        key("bronze", f"brz_{league}__matches")
        for league in ("plusliga", "tauron1liga", "tauronligakobiet")
    }
    # dbt source bronze_lake.tauron1liga_matches == Python asset bronze/tauron1liga_matches
    view = GRAPH.get(key("bronze", "brz_tauron1liga__matches"))
    assert view.parent_keys == {key("bronze", "tauron1liga_matches")}


def test_dbt_sources_are_the_python_bronze_tables() -> None:
    # dbt source bronze_lake.plusliga_matches == Dagster asset bronze/plusliga_matches
    view = GRAPH.get(key("bronze", "brz_plusliga__matches"))
    assert view.parent_keys == {key("bronze", "plusliga_matches")}


def test_layers_are_connected_end_to_end() -> None:
    assert (
        key("bronze", "brz_pls__matches") in GRAPH.get(key("silver", "silver_matches")).parent_keys
    )
    assert key("silver", "silver_matches") in GRAPH.get(key("gold", "fct_match")).parent_keys
    assert (
        key("snapshots", "snap_players") in GRAPH.get(key("gold", "dim_player_history")).parent_keys
    )


def test_groups_by_layer() -> None:
    assert GRAPH.get(PAGES).group_name == "bronze"
    assert GRAPH.get(key("silver", "silver_matches")).group_name == "silver"
    assert GRAPH.get(key("gold", "mart_standings")).group_name == "gold"
    assert GRAPH.get(key("seeds", "position_map")).group_name == "seeds"


def test_every_dbt_asset_is_automated() -> None:
    dbt_keys = [
        k
        for k in GRAPH.get_all_asset_keys()
        if k.path[0] in ("silver", "gold", "seeds", "snapshots")
    ]
    assert len(dbt_keys) > 30
    assert all(GRAPH.get(k).automation_condition is not None for k in dbt_keys)


def test_quality_checks_sit_next_to_dbt_tests() -> None:
    checks = GRAPH.asset_check_keys
    for table, name in CHECK_TARGETS:
        assert dg.AssetCheckKey(key("gold", table), name) in checks
    assert dg.AssetCheckKey(key("gold", "fct_match"), "unique_fct_match_match_id") in checks


def test_pools() -> None:
    assert GRAPH.assets_def_for_key(PAGES).op.pool == "plusliga_http"
    assert GRAPH.assets_def_for_key(key("silver", "silver_matches")).op.pool == "duckdb"


def test_seasons_are_partitions() -> None:
    assert {"2000", "2024", "2026"} <= set(SEASONS.get_partition_keys())
    assert GRAPH.get(PAGES).partitions_def == SEASONS


@pytest.mark.parametrize(
    ("when", "partition"),
    [
        (datetime(2026, 10, 5, 5, tzinfo=WARSAW), "2026"),
        (datetime(2027, 3, 1, 5, tzinfo=WARSAW), "2026"),
    ],
)
def test_nightly_schedule_crawls_current_season(when: datetime, partition: str) -> None:
    result = plusliga_nightly(dg.build_schedule_context(scheduled_execution_time=when))
    assert isinstance(result, list)
    assert [r.partition_key for r in result] == [partition]


def test_nightly_schedule_skips_summer() -> None:
    context = dg.build_schedule_context(
        scheduled_execution_time=datetime(2026, 7, 10, 5, tzinfo=WARSAW)
    )
    assert isinstance(plusliga_nightly(context), dg.SkipReason)


def test_nightly_transform_catches_up_on_everything() -> None:
    job = defs.resolve_job_def("transform_all")
    selected = job.asset_layer.selected_asset_keys
    assert key("silver", "silver_matches") in selected
    assert key("gold", "mart_standings") in selected
    assert PAGES not in selected  # no crawling, only transformation
    schedule = defs.get_schedule_def("transform_nightly")
    assert schedule.cron_schedule == "0 6 * * *"
    assert schedule.default_status == dg.DefaultScheduleStatus.RUNNING


def test_only_lock_errors_are_retried() -> None:
    from vbdata.orchestration.transform import is_lock_error

    # dbt: no blanket retry policy, failed tests must fail (and alert) at once
    assert GRAPH.assets_def_for_key(key("silver", "silver_matches")).op.retry_policy is None
    lock = RuntimeError('IO Error: Could not set lock on file "/data/gold/vbdata.duckdb"')
    assert is_lock_error(lock)
    assert not is_lock_error(RuntimeError("Failure in test assert_player_points_reconcile"))


def test_read_copy_follows_gold(tmp_path: Path) -> None:
    import duckdb

    from vbdata.orchestration.serving import GOLD_KEYS, READ_COPY, publish_read_copy

    assert key("gold", "mart_standings") in GOLD_KEYS
    assert key("gold", "fct_match") in GRAPH.get(READ_COPY).parent_keys
    assert READ_COPY in defs.resolve_job_def("transform_all").asset_layer.selected_asset_keys

    source, target = tmp_path / "vbdata.duckdb", tmp_path / "vbdata_read.duckdb"
    with duckdb.connect(str(source)) as con:
        con.execute("create schema gold; create table gold.t as select 42 as x")
    publish_read_copy(source, target)
    with duckdb.connect(str(target), read_only=True) as reader:
        assert reader.execute("select x from gold.t").fetchall() == [(42,)]
        # a reader holding the copy does not block the next publish
        publish_read_copy(source, target)


def test_dashboards_follow_the_read_copy() -> None:
    from vbdata.orchestration.serving import DASHBOARDS, DASHBOARDS_DIR, READ_COPY

    assert GRAPH.get(DASHBOARDS).parent_keys == {READ_COPY}
    assert DASHBOARDS in defs.resolve_job_def("transform_all").asset_layer.selected_asset_keys
    assert (DASHBOARDS_DIR / "sources" / "vbdata" / "connection.yaml").exists()


def test_publish_site_switches_atomically_and_keeps_one_previous(tmp_path: Path) -> None:
    from vbdata.orchestration.serving import publish_site

    build, site = tmp_path / "build", tmp_path / "site"
    for version in ("v1", "v2", "v3"):
        build.mkdir(exist_ok=True)
        (build / "index.html").write_text(version)
        publish_site(build, site)
    assert (site / "current" / "index.html").read_text() == "v3"
    assert (site / "current").is_symlink()
    assert sorted(p.name for p in (site / "releases").iterdir()) == ["2", "3"]  # keep=2


def test_dashboards_rebuild_on_update_locally_and_nightly_in_production() -> None:
    import importlib
    import os

    import vbdata.orchestration.serving as serving
    from vbdata.orchestration.transform import BUILD_IF_MISSING, DBT_AUTOMATION

    assert serving.DASHBOARDS_AUTOMATION is DBT_AUTOMATION  # local default
    os.environ["VBDATA_DASHBOARDS_SCHEDULE"] = "nightly"
    try:
        assert importlib.reload(serving).DASHBOARDS_AUTOMATION is BUILD_IF_MISSING
    finally:
        del os.environ["VBDATA_DASHBOARDS_SCHEDULE"]
        importlib.reload(serving)


def test_failed_dashboard_build_reports_the_error_lines() -> None:
    from vbdata.orchestration.serving import error_lines

    output = "\n".join(
        ["> evidence build:strict", "building pages...", "FATAL ERROR: heap out of memory"] * 2
        + ["Build failed"]
    )
    assert error_lines(output) == "FATAL ERROR: heap out of memory\nBuild failed"
