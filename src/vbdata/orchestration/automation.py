"""When things run: the nightly crawl, declarative automation and alerts.

- ``plusliga_nightly`` and ``tauron1liga_nightly`` (schedules) crawl the
  current season of each league at 05:00 Warsaw, September to May. They start
  *stopped*: turn them on in the UI.
- ``vbdata_automation`` (sensor) evaluates every asset's automation condition
  every 30 s: new pages → Bronze tables → dbt → quality checks.
- ``transform_nightly`` (schedule, on by default) runs every dbt asset and the
  checks at 06:00 Warsaw: a safety net when an automated run failed or was
  skipped (e.g. dbt failed after Bronze was loaded). Incremental Silver keeps
  it cheap: only Bronze pages loaded since the last run are processed.
- ``alert_on_run_failure`` (sensor) sends an alert for every failed run.
"""

import os

import dagster as dg
from dagster._core.definitions.unresolved_asset_job_definition import UnresolvedAssetJobDefinition

from vbdata.orchestration.alerts import Alert, notify, run_url
from vbdata.orchestration.ingest import LEAGUE_ASSETS, LeagueAssets
from vbdata.orchestration.seasons import resolve_seasons
from vbdata.orchestration.serving import DASHBOARDS, READ_COPY
from vbdata.orchestration.transform import vbdata_dbt

WARSAW = "Europe/Warsaw"
# Crawl schedules start stopped locally; production sets
# VBDATA_SCHEDULES=running so a fresh server crawls nightly on its own.
CRAWL_SCHEDULE_STATUS = (
    dg.DefaultScheduleStatus.RUNNING
    if os.environ.get("VBDATA_SCHEDULES", "stopped").lower() == "running"
    else dg.DefaultScheduleStatus.STOPPED
)


def crawl_job_and_schedule(
    assets: LeagueAssets, cron: str
) -> tuple[UnresolvedAssetJobDefinition, dg.ScheduleDefinition]:
    """Crawl job (one season partition per run) and nightly schedule of a league."""
    league = assets.league
    job = dg.define_asset_job(
        f"{league.key}_crawl",
        selection=dg.AssetSelection.assets(assets.pages_key),  # partitioned by season
        description=f"Crawl one {league.name} season into Bronze HTML.",
    )

    @dg.schedule(
        name=f"{league.key}_nightly",
        job=job,
        cron_schedule=cron,
        execution_timezone=WARSAW,
        default_status=CRAWL_SCHEDULE_STATUS,
        description=f"Crawl the current {league.name} season (September to May).",
    )
    def nightly(context: dg.ScheduleEvaluationContext) -> dg.SkipReason | list[dg.RunRequest]:
        when = context.scheduled_execution_time
        seasons = resolve_seasons(None, when.date(), known=league.season_tour_ids)
        if not seasons:
            return dg.SkipReason(f"{when.date()} is off-season")
        return [
            dg.RunRequest(run_key=f"{season}-{when:%Y%m%d}", partition_key=str(season))
            for season in seasons
        ]

    return job, nightly


# Both sites are crawled at 05:00 (different hosts, separate pools: in parallel).
CRAWLS = {key: crawl_job_and_schedule(a, "0 5 * * *") for key, a in LEAGUE_ASSETS.items()}
crawl_jobs = [job for job, _ in CRAWLS.values()]
crawl_schedules = [schedule for _, schedule in CRAWLS.values()]
crawl_job, plusliga_nightly = CRAWLS["plusliga"]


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
