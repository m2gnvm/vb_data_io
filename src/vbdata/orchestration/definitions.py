"""The Dagster code location: ``uv run dagster dev`` (see pyproject [tool.dagster]).

bronze/plusliga_pages ─► bronze/plusliga_* ─► dbt bronze ─► silver ─► gold ─► quality checks
  schedule / backfill      eager                eager         eager     eager    eager
"""

import dagster as dg

from vbdata.orchestration.automation import (
    alert_on_run_failure,
    automation_sensor,
    crawl_job,
    plusliga_nightly,
    transform_job,
    transform_nightly,
)
from vbdata.orchestration.checks import gold_quality_checks
from vbdata.orchestration.ingest import plusliga_bronze_tables, plusliga_pages
from vbdata.orchestration.serving import dashboards, duckdb_read_copy
from vbdata.orchestration.transform import dbt_resource, vbdata_dbt

defs = dg.Definitions(
    assets=[plusliga_pages, plusliga_bronze_tables, vbdata_dbt, duckdb_read_copy, dashboards],
    asset_checks=[gold_quality_checks],
    jobs=[crawl_job, transform_job],
    schedules=[plusliga_nightly, transform_nightly],
    sensors=[automation_sensor, alert_on_run_failure],
    resources={"dbt": dbt_resource()},
)
