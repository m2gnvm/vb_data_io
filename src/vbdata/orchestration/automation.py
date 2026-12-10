"""When things run: the nightly crawl, declarative automation and alerts.

- ``plusliga_nightly`` (schedule) crawls the current season at 05:00 Warsaw,
  September to May. It starts *stopped*: turn it on in the UI.
- ``vbdata_automation`` (sensor) evaluates every asset's automation condition
  every 30 s: new pages → Bronze tables → dbt → quality checks.
- ``transform_nightly`` (schedule, on by default) runs every dbt asset and the
  checks at 06:00 Warsaw: a safety net when an automated run failed or was
  skipped (e.g. dbt failed after Bronze was loaded). Incremental Silver keeps
  it cheap: only Bronze pages loaded since the last run are processed.
- ``alert_on_run_failure`` (sensor) sends an alert for every failed run.
"""

import dagster as dg

from vbdata.orchestration.alerts import Alert, notify, run_url
from vbdata.orchestration.ingest import PAGES
from vbdata.orchestration.seasons import resolve_seasons
from vbdata.orchestration.serving import DASHBOARDS, READ_COPY
from vbdata.orchestration.transform import vbdata_dbt

WARSAW = "Europe/Warsaw"

crawl_job = dg.define_asset_job(
    "plusliga_crawl",
    selection=dg.AssetSelection.assets(PAGES),  # partitioned by season (from the asset)
    description="Crawl one PlusLiga season into Bronze HTML.",
)


@dg.schedule(
    job=crawl_job,
    cron_schedule="0 5 * * *",
    execution_timezone=WARSAW,
    default_status=dg.DefaultScheduleStatus.STOPPED,
)
def plusliga_nightly(context: dg.ScheduleEvaluationContext) -> dg.SkipReason | list[dg.RunRequest]:
    """Crawl the season of the scheduled day; nothing in summer."""
    when = context.scheduled_execution_time
    seasons = resolve_seasons(None, when.date())
    if not seasons:
        return dg.SkipReason(f"{when.date()} is off-season")
    return [
        dg.RunRequest(run_key=f"{season}-{when:%Y%m%d}", partition_key=str(season))
        for season in seasons
    ]


transform_job = dg.define_asset_job(
    "transform_all",
    # every dbt asset (with its checks), the read copy and the dashboards
    selection=dg.AssetSelection.assets(vbdata_dbt)
    | dg.AssetSelection.assets(READ_COPY, DASHBOARDS),
    description="dbt build of every Silver and Gold asset, then the quality checks.",
)

transform_nightly = dg.ScheduleDefinition(
    name="transform_nightly",
    job=transform_job,
    cron_schedule="0 6 * * *",
    execution_timezone=WARSAW,
    default_status=dg.DefaultScheduleStatus.RUNNING,
    description="Daily catch-up: makes sure Silver/Gold reflect everything in Bronze.",
)


automation_sensor = dg.AutomationConditionSensorDefinition(
    "vbdata_automation",
    target=dg.AssetSelection.all(),
    default_status=dg.DefaultSensorStatus.RUNNING,
    minimum_interval_seconds=30,
)


@dg.run_failure_sensor(default_status=dg.DefaultSensorStatus.RUNNING)
def alert_on_run_failure(context: dg.RunFailureSensorContext) -> None:
    run = context.dagster_run
    steps = sorted({e.step_key for e in context.get_step_failure_events() if e.step_key})
    notify(
        Alert(
            job=run.job_name,
            step=", ".join(steps) or None,
            run_id=run.run_id,
            error=(context.failure_event.message or "run failed")[:500],
            url=run_url(run.run_id),
        )
    )
