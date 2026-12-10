"""Data quality checks that run after each Gold build (M3, Dagster asset checks).

dbt tests check *rules* ("every match has two teams"). These checks watch the
*behaviour* of the data over time, which a single dbt run cannot see:

- **freshness**: during the season, the newest finished match is recent.
- **row counts**: a table never shrinks by more than a few percent between
  runs (a sign of a broken parser or a source outage).
- **null rates**: key columns stay (almost) fully populated.

Every result is appended to ``ops.check_results`` in the Gold DuckDB file, so
the history is queryable and the row-count check can compare with the last run.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

import duckdb

from vbdata.orchestration.seasons import in_season, season_start_year

Status = Literal["pass", "warn", "fail"]
Severity = Literal["warn", "fail"]


@dataclass(frozen=True)
class CheckResult:
    check: str
    table: str
    status: Status
    observed: float | None
    threshold: float | None
    message: str


@dataclass(frozen=True)
class NullRule:
    table: str
    column: str
    max_rate: float
    severity: Severity = "fail"


ROW_COUNT_TABLES: tuple[str, ...] = (
    "gold.fct_match",
    "gold.fct_set",
    "gold.fct_player_match_stats",
    "gold.dim_team",
    "gold.dim_player",
)
MAX_ROW_DROP = 0.05  # 5 %

NULL_RULES: tuple[NullRule, ...] = (
    NullRule("gold.fct_match", "home_team_sk", 0.0),
    NullRule("gold.fct_match", "away_team_sk", 0.0),
    # A few source match pages have no venue (5 of 2,203 in 2022-2026); a broken
    # parser would push this towards 100 %.
    NullRule("gold.fct_match", "venue_id", 0.01),
    NullRule("gold.fct_player_match_stats", "team_id", 0.0),
    NullRule("gold.fct_player_match_stats", "opponent_team_id", 0.0),
    NullRule("gold.dim_player", "position", 0.02, "warn"),
    NullRule("gold.dim_player", "birth_date", 0.05, "warn"),
    NullRule("gold.dim_player", "height_cm", 0.05, "warn"),
)
MAX_MATCH_AGE_DAYS = 14  # covers the Christmas and national-cup breaks

RESULTS_DDL = """
create schema if not exists ops;
create table if not exists ops.check_results (
    run_id      varchar not null,
    checked_at  timestamptz not null,
    check_name  varchar not null,
    table_name  varchar not null,
    status      varchar not null,
    observed    double,
    threshold   double,
    message     varchar
);
"""


class QualityCheckError(Exception):
    """Raised when at least one check has status ``fail``."""

    def __init__(self, failures: Sequence[CheckResult]) -> None:
        self.failures = list(failures)
        lines = "; ".join(f"{r.check}({r.table}): {r.message}" for r in failures)
        super().__init__(f"{len(failures)} quality check(s) failed: {lines}")


def _scalar(con: duckdb.DuckDBPyConnection, sql: str, params: list[object] | None = None) -> object:
    rows = con.execute(sql, params or []).fetchall()
    return rows[0][0] if rows else None


# ---------------------------------------------------------------- checks


def freshness(
    con: duckdb.DuckDBPyConnection, as_of: date, max_age_days: int = MAX_MATCH_AGE_DAYS
) -> CheckResult:
    """During the season, every competition's newest match is at most N days old.

    Competitions are the prefixes of season IDs (``plusliga-2026`` ->
    ``plusliga``). The result is the worst competition: a stale one fails,
    one with no current-season matches loaded warns.
    """
    table = "gold.fct_match"
    if not in_season(as_of):
        return CheckResult("freshness", table, "pass", None, max_age_days, "off-season: skipped")
    year = season_start_year(as_of)
    competitions = [
        row[0]
        for row in con.execute(
            f"select distinct split_part(season_id, '-', 1) from {table} order by 1"
        ).fetchall()
    ]
    if not competitions:
        return CheckResult("freshness", table, "warn", None, max_age_days, "no matches loaded")
    ages: dict[str, int | None] = {}
    for competition in competitions:
        newest = _scalar(
            con,
            f"select max(match_date) from {table} where season_id = ? and match_date <= ?",
            [f"{competition}-{year}", as_of],
        )
        ages[competition] = (as_of - newest).days if isinstance(newest, date) else None
    known = [age for age in ages.values() if age is not None]
    oldest = max(known) if known else None
    if oldest is not None and oldest > max_age_days:
        status: Status = "fail"
    elif None in ages.values():
        status = "warn"
    else:
        status = "pass"
    message = ", ".join(
        f"{c}-{year}: " + ("no matches loaded" if age is None else f"newest match {age} days old")
        for c, age in ages.items()
    )
    return CheckResult("freshness", table, status, oldest, max_age_days, message)


def row_count(
    con: duckdb.DuckDBPyConnection, table: str, max_drop: float = MAX_ROW_DROP
) -> CheckResult:
    """Compare the row count with the last recorded run that did not fail."""
    current = int(str(_scalar(con, f"select count(*) from {table}")))
    previous = _scalar(
        con,
        """
        select observed from ops.check_results
        where check_name = 'row_count' and table_name = ? and status <> 'fail'
        order by checked_at desc limit 1
        """,
        [table],
    )
    if current == 0:
        return CheckResult("row_count", table, "fail", 0, None, "table is empty")
    if previous is None:
        return CheckResult("row_count", table, "pass", current, None, f"{current} rows (baseline)")
    floor = float(str(previous)) * (1 - max_drop)
    status: Status = "pass" if current >= floor else "fail"
    return CheckResult(
        "row_count",
        table,
        status,
        current,
        floor,
        f"{current} rows, previous run {int(float(str(previous)))}",
    )


def null_rate(con: duckdb.DuckDBPyConnection, rule: NullRule) -> CheckResult:
    rate = float(
        str(
            _scalar(con, f"select coalesce(avg(({rule.column} is null)::int), 0) from {rule.table}")
        )
    )
    status: Status = "pass" if rate <= rule.max_rate else rule.severity
    return CheckResult(
        "null_rate",
        f"{rule.table}.{rule.column}",
        status,
        rate,
        rule.max_rate,
        f"{rate:.1%} null (max {rule.max_rate:.0%})",
    )


# ---------------------------------------------------------------- runner


def target(result: CheckResult) -> tuple[str, str]:
    """(table without schema, check name), e.g. ("fct_match", "null_rate_venue_id")."""
    parts = result.table.split(".")
    if result.check == "null_rate":
        return parts[1], f"null_rate_{parts[2]}"
    return parts[1], result.check


# Every (table, check) pair that run_all produces, for declaring them up front.
CHECK_TARGETS: tuple[tuple[str, str], ...] = (
    ("fct_match", "freshness"),
    *((t.split(".")[1], "row_count") for t in ROW_COUNT_TABLES),
    *((r.table.split(".")[1], f"null_rate_{r.column}") for r in NULL_RULES),
)


def run_all(gold_path: Path, as_of: date, run_id: str) -> list[CheckResult]:
    """Run every check in one connection, record the results and return them."""
    with duckdb.connect(str(gold_path)) as con:
        con.execute(RESULTS_DDL)
        results = [
            freshness(con, as_of),
            *(row_count(con, t) for t in ROW_COUNT_TABLES),
            *(null_rate(con, rule) for rule in NULL_RULES),
        ]
        record(con, run_id, results)
    return results


def record(
    con: duckdb.DuckDBPyConnection,
    run_id: str,
    results: Iterable[CheckResult],
    checked_at: datetime | None = None,
) -> None:
    now = checked_at or datetime.now(UTC)
    con.executemany(
        "insert into ops.check_results values (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            [run_id, now, r.check, r.table, r.status, r.observed, r.threshold, r.message]
            for r in results
        ],
    )


def raise_on_failure(results: Sequence[CheckResult]) -> None:
    failures = [r for r in results if r.status == "fail"]
    if failures:
        raise QualityCheckError(failures)


def as_of_date(logical: datetime | None) -> date:
    """The day a run checks against: its logical date, or today for manual runs."""
    return (logical or datetime.now(UTC)).date()
