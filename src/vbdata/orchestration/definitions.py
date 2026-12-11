"""The Dagster code location: ``uv run dagster dev`` (see pyproject [tool.dagster]).

bronze/plusliga_pages ─► bronze/plusliga_* ─► dbt bronze ─► silver ─► gold ─► quality checks
  schedule / backfill      eager                eager         eager     eager    eager
"""

import os

import dagster as dg

from vbdata.orchestration.automation import (
    alert_on_run_failure,
    automation_sensor,
    crawl_jobs,
    crawl_schedules,
    transform_job,
    transform_nightly,
)
from vbdata.orchestration.checks import gold_quality_checks
from vbdata.orchestration.ingest import LEAGUE_ASSETS
from vbdata.orchestration.serving import dashboards, duckdb_read_copy
from vbdata.orchestration.transform import dbt_resource, vbdata_dbt

# Steps of one run execute in parallel processes by default. On a small server
# (production sets VBDATA_MAX_CONCURRENT_STEPS=1) they run one after another,
# each still in its own process, so memory stays bounded.
_max_steps = os.environ.get("VBDATA_MAX_CONCURRENT_STEPS")
EXECUTOR = (
    dg.multiprocess_executor.configured({"max_concurrent": int(_max_steps)})
    if _max_steps
    else dg.multiprocess_executor
)

defs = dg.Definitions(
    assets=[
        *(a for league in LEAGUE_ASSETS.values() for a in (league.pages, league.tables)),
        vbdata_dbt,
        duckdb_read_copy,
        dashboards,
    ],
    asset_checks=[gold_quality_checks],
    jobs=[*crawl_jobs, transform_job],
    schedules=[*crawl_schedules, transform_nightly],
    sensors=[automation_sensor, alert_on_run_failure],
    resources={"dbt": dbt_resource()},
    executor=EXECUTOR,
)
