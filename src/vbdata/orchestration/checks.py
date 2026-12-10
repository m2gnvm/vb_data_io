"""Quality checks over time (``vbdata.quality``) as Dagster asset checks.

dbt tests already appear as asset checks (rules within one build). These add
checks that compare builds over time: freshness, row-count drops and null
rates. They run automatically after their Gold assets update, show green /
yellow (warn) / red (fail) on the assets, and a ``fail`` sends an alert.
"""

from collections.abc import Iterator
from datetime import datetime
from zoneinfo import ZoneInfo

import dagster as dg

from vbdata.config import Settings
from vbdata.orchestration.alerts import Alert, notify, run_url
from vbdata.orchestration.transform import DUCKDB_POOL, DUCKDB_RETRY
from vbdata.quality import CHECK_TARGETS, CheckResult, run_all, target

CHECK_SPECS = [
    dg.AssetCheckSpec(
        name=check,
        asset=dg.AssetKey(["gold", table]),
        automation_condition=dg.AutomationCondition.eager(),
    )
    for table, check in CHECK_TARGETS
]


def to_check_result(result: CheckResult) -> dg.AssetCheckResult:
    table, check = target(result)
    metadata: dict[str, dg.RawMetadataValue] = {"message": result.message}
    if result.observed is not None:
        metadata["observed"] = float(result.observed)
    if result.threshold is not None:
        metadata["threshold"] = float(result.threshold)
    return dg.AssetCheckResult(
        asset_key=dg.AssetKey(["gold", table]),
        check_name=check,
        passed=result.status == "pass",
        severity=(
            dg.AssetCheckSeverity.WARN if result.status == "warn" else dg.AssetCheckSeverity.ERROR
        ),
        metadata=metadata,
    )


@dg.multi_asset_check(
    specs=CHECK_SPECS,
    name="gold_quality_checks",
    pool=DUCKDB_POOL,
    can_subset=True,
    retry_policy=DUCKDB_RETRY,
)
def gold_quality_checks(context: dg.AssetCheckExecutionContext) -> Iterator[dg.AssetCheckResult]:
    """Freshness, row counts and null rates on Gold, recorded in ops.check_results.

    Subsettable: materializing one Gold asset runs only its checks in the UI.
    """
    as_of = datetime.now(ZoneInfo("Europe/Warsaw")).date()
    results = run_all(Settings.from_env().gold_path, as_of, context.run.run_id)
    selected = context.selected_asset_check_keys
    for result in results:
        table, check = target(result)
        if dg.AssetCheckKey(dg.AssetKey(["gold", table]), check) not in selected:
            continue  # all checks run (one connection); report only the selected ones
        if result.status == "fail":
            notify(
                Alert(
                    job=context.run.job_name,
                    step=f"{table}:{check}",
                    run_id=context.run.run_id,
                    error=result.message,
                    url=run_url(context.run.run_id),
                )
            )
        yield to_check_result(result)
