"""Quality checks against a small Gold DuckDB file."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from vbdata.quality import (
    CHECK_TARGETS,
    RESULTS_DDL,
    NullRule,
    QualityCheckError,
    freshness,
    null_rate,
    raise_on_failure,
    record,
    row_count,
    run_all,
    target,
)


@pytest.fixture
def con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(RESULTS_DDL)
    con.execute("create schema gold")
    con.execute(
        "create table gold.fct_match as select * from (values "
        "('m1', 'plusliga-2024', date '2024-10-01', 'tm_a'),"
        "('m2', 'plusliga-2024', date '2024-10-20', null)"
        ") t(match_id, season_id, match_date, home_team_sk)"
    )
    return con


def test_freshness_passes_with_a_recent_match(con: duckdb.DuckDBPyConnection) -> None:
    result = freshness(con, date(2024, 10, 25))
    assert (result.status, result.observed) == ("pass", 5)


def test_freshness_fails_when_matches_stop_arriving(con: duckdb.DuckDBPyConnection) -> None:
    assert freshness(con, date(2024, 11, 30)).status == "fail"


def test_freshness_ignores_future_matches(con: duckdb.DuckDBPyConnection) -> None:
    # A match dated after as_of (e.g. a scheduled one) must not hide staleness.
    assert freshness(con, date(2024, 10, 10)).observed == 9


def test_freshness_is_skipped_off_season(con: duckdb.DuckDBPyConnection) -> None:
    assert freshness(con, date(2025, 7, 1)).status == "pass"


def test_freshness_warns_when_season_not_loaded(con: duckdb.DuckDBPyConnection) -> None:
    assert freshness(con, date(2025, 10, 1)).status == "warn"


def test_freshness_checks_every_competition(con: duckdb.DuckDBPyConnection) -> None:
    # the second league stopped updating: the whole check fails and names it
    con.execute(
        "insert into gold.fct_match values ('m9', 'tauron1liga-2024', date '2024-09-20', 'tm_x')"
    )
    result = freshness(con, date(2024, 10, 25))
    assert result.status == "fail"
    assert "tauron1liga-2024: newest match 35 days old" in result.message
    assert "plusliga-2024: newest match 5 days old" in result.message


def test_row_count_baseline_then_detects_a_drop(con: duckdb.DuckDBPyConnection) -> None:
    first = row_count(con, "gold.fct_match")
    assert (first.status, first.observed) == ("pass", 2)
    record(con, "run-1", [first], datetime(2026, 1, 1, tzinfo=UTC))

    con.execute("delete from gold.fct_match where match_id = 'm2'")
    second = row_count(con, "gold.fct_match")
    assert second.status == "fail"
    assert "previous run 2" in second.message


def test_row_count_growth_passes(con: duckdb.DuckDBPyConnection) -> None:
    record(con, "run-1", [row_count(con, "gold.fct_match")])
    con.execute("insert into gold.fct_match values ('m3', 'plusliga-2024', date '2024-11-01', 'x')")
    assert row_count(con, "gold.fct_match").status == "pass"


def test_empty_table_fails(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("delete from gold.fct_match")
    assert row_count(con, "gold.fct_match").status == "fail"


def test_null_rate_uses_rule_severity(con: duckdb.DuckDBPyConnection) -> None:
    strict = null_rate(con, NullRule("gold.fct_match", "home_team_sk", 0.0))
    lenient = null_rate(con, NullRule("gold.fct_match", "home_team_sk", 0.0, "warn"))
    relaxed = null_rate(con, NullRule("gold.fct_match", "home_team_sk", 0.5))
    assert (strict.status, strict.observed) == ("fail", 0.5)
    assert lenient.status == "warn"
    assert relaxed.status == "pass"


def test_raise_on_failure_lists_failed_checks(con: duckdb.DuckDBPyConnection) -> None:
    results = [
        null_rate(con, NullRule("gold.fct_match", "home_team_sk", 0.0)),
        freshness(con, date(2025, 10, 1)),  # warn only
    ]
    with pytest.raises(QualityCheckError, match="home_team_sk") as excinfo:
        raise_on_failure(results)
    assert len(excinfo.value.failures) == 1


def test_run_all_records_every_declared_check(tmp_path: Path) -> None:
    path = tmp_path / "vbdata.duckdb"  # a file named gold.duckdb clashes with schema gold
    with duckdb.connect(str(path)) as setup:
        setup.execute("create schema gold")
        for table in ("fct_set", "dim_team", "dim_player", "fct_player_match_stats"):
            setup.execute(
                f"create table gold.{table} as select 'x' as team_id, 'y' as opponent_team_id, "
                "'OH' as position, date '2000-01-01' as birth_date, 200 as height_cm"
            )
        setup.execute(
            "create table gold.fct_match as select 'plusliga-2024' as season_id, "
            "date '2024-10-01' as match_date, 'a' as home_team_sk, 'b' as away_team_sk, "
            "'v' as venue_id"
        )
    results = run_all(path, date(2024, 10, 3), "run-1")
    assert {target(r) for r in results} == set(CHECK_TARGETS)
    assert {r.status for r in results} == {"pass"}
    with duckdb.connect(str(path)) as check:
        rows = check.execute("select count(distinct run_id), count(*) from ops.check_results")
        assert rows.fetchall() == [(1, len(CHECK_TARGETS))]
