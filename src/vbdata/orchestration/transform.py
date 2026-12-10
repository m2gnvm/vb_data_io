"""dbt models, seeds and the snapshot as Dagster assets (dagster-dbt).

Every dbt node becomes its own asset and every dbt test an asset check, so the
Dagster asset graph *is* the dbt lineage graph, connected upstream to the
Bronze Iceberg tables. All dbt assets update automatically when their
upstream assets change, or when they are missing (declarative automation).
"""

import os
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import dagster as dg
from dagster_dbt import (
    DagsterDbtCliRuntimeError,
    DagsterDbtTranslator,
    DbtCliResource,
    DbtProject,
    dbt_assets,
)

from vbdata.config import Settings
from vbdata.pipelines import DBT_PROJECT_DIR, dbt_environment, run_dbt

DUCKDB_POOL = "duckdb"  # DuckDB has one writer: dbt and the checks never overlap
# Another process holding the DuckDB file (e.g. DBeaver) makes a step fail with
# a lock error. Used by steps that can only fail that way (checks, read copy);
# dbt retries only lock errors (see vbdata_dbt), never failed tests.
DUCKDB_RETRY = dg.RetryPolicy(max_retries=3, delay=60, backoff=dg.Backoff.EXPONENTIAL)
LOCK_ERROR = "Could not set lock on file"
LOCK_RETRIES = 3
LAYERS = ("bronze", "silver", "gold")
_WATCHED = ("models", "macros", "seeds", "snapshots", "tests", "dbt_project.yml")


def _newest_source_mtime(project_dir: Path) -> float:
    newest = 0.0
    for name in _WATCHED:
        path = project_dir / name
        files = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
        newest = max([newest, *(p.stat().st_mtime for p in files)])
    return newest


# dbt state (manifest, partial-parse cache) holds absolute paths, so each
# environment keeps its own: Docker sets DBT_TARGET_PATH to a container folder,
# the host CLI uses transformations/dbt_vbdata/target.
DBT_TARGET_PATH = Path(os.environ.get("DBT_TARGET_PATH", str(DBT_PROJECT_DIR / "target")))


def ensure_manifest(settings: Settings) -> Path:
    """Run ``dbt parse`` if the manifest is missing or older than the project files."""
    manifest = DBT_TARGET_PATH / "manifest.json"
    stale = not manifest.exists() or (
        manifest.stat().st_mtime < _newest_source_mtime(DBT_PROJECT_DIR)
    )
    if stale and not run_dbt(["parse", "--quiet"], settings.lakehouse_dir, settings.gold_path):
        raise RuntimeError("dbt parse failed; run `uv run vbdata dbt parse` to see why")
    return manifest


# Build when missing (a fresh install: seeds have no upstream, so `eager` alone
# would never build them), but not while running and not again after a failed
# attempt (no retry loop every 30 s; fix and re-materialize from the UI).
BUILD_IF_MISSING = (
    dg.AutomationCondition.missing()
    & ~dg.AutomationCondition.any_deps_missing()
    & ~dg.AutomationCondition.in_progress()
    & ~dg.AutomationCondition.execution_failed()
)
# eager: rebuild when an upstream asset was updated.
DBT_AUTOMATION = dg.AutomationCondition.eager() | BUILD_IF_MISSING


class VbdataTranslator(DagsterDbtTranslator):
    """Maps dbt nodes to Dagster asset keys, groups and automation."""

    def get_asset_key(self, dbt_resource_props: Mapping[str, Any]) -> dg.AssetKey:
        # dbt source bronze_lake.plusliga_x is the Python asset bronze/plusliga_x.
        if dbt_resource_props["resource_type"] == "source":
            return dg.AssetKey(["bronze", dbt_resource_props["name"]])
        return super().get_asset_key(dbt_resource_props)

    def get_group_name(self, dbt_resource_props: Mapping[str, Any]) -> str | None:
        resource_type = dbt_resource_props["resource_type"]
        if resource_type == "seed":
            return "seeds"
        if resource_type == "snapshot":
            return "gold"
        fqn = dbt_resource_props.get("fqn", [])
        return fqn[1] if len(fqn) > 2 and fqn[1] in LAYERS else "dbt"

    def get_automation_condition(
        self, dbt_resource_props: Mapping[str, Any]
    ) -> dg.AutomationCondition[Any] | None:
        return DBT_AUTOMATION


SETTINGS = Settings.from_env()
os.environ.update(dbt_environment(SETTINGS.lakehouse_dir, SETTINGS.gold_path))
ensure_manifest(SETTINGS)
DBT_PROJECT = DbtProject(
    project_dir=DBT_PROJECT_DIR, profiles_dir=DBT_PROJECT_DIR, target_path=DBT_TARGET_PATH
)


@dbt_assets(
    manifest=DBT_PROJECT.manifest_path,
    project=DBT_PROJECT,
    dagster_dbt_translator=VbdataTranslator(),
    pool=DUCKDB_POOL,
)
def vbdata_dbt(context: dg.AssetExecutionContext, dbt: DbtCliResource) -> Iterator[Any]:
    """`dbt build` for the selected nodes: run, test, snapshot, seed.

    `cautious`: run a test only when *all* models it reads are selected. With
    dbt's default (`eager`), building dim_competition alone would also run the
    dim_season -> dim_competition relationships test before dim_season exists.
    """
    try:
        yield from dbt.cli(["build", "--indirect-selection", "cautious"], context=context).stream()
    except DagsterDbtCliRuntimeError as exc:
        # A lock is transient: retry. A failed test or model is not: fail now
        # (alert) instead of retrying the same result for 15 minutes.
        if is_lock_error(exc):
            raise dg.RetryRequested(max_retries=LOCK_RETRIES, seconds_to_wait=120) from exc
        raise


def is_lock_error(exc: BaseException) -> bool:
    return LOCK_ERROR in str(exc)


def dbt_resource() -> DbtCliResource:
    return DbtCliResource(project_dir=DBT_PROJECT)
