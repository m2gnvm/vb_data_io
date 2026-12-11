"""Serving layer: what people and tools read.

- ``serving/duckdb_read_copy``: a read copy of the warehouse (DBeaver, notebooks).
- ``serving/dashboards``: the Evidence BI site, rebuilt from the read copy.

Read copy:

DuckDB allows one writer *or* several read-only processes, never both, so
any open connection to ``vbdata.duckdb`` (even read-only) blocks dbt. After
each Gold update this asset publishes a consistent copy,
``data/gold/vbdata_read.duckdb``, built in a temporary file and swapped in
atomically. Point DBeaver at the copy. Reconnect (or refresh) to see new data.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import dagster as dg
import duckdb

from vbdata.config import Settings
from vbdata.orchestration.transform import (
    BUILD_IF_MISSING,
    DBT_AUTOMATION,
    DUCKDB_POOL,
    DUCKDB_RETRY,
    vbdata_dbt,
)
from vbdata.pipelines import DBT_PROJECT_DIR

READ_COPY = dg.AssetKey(["serving", "duckdb_read_copy"])
# Older on-disk format so that every reader can open the copy: Evidence 40.x
# bundles a DuckDB that cannot read files written by DuckDB 2.x.
READ_COPY_STORAGE_VERSION = "v1.2.0"
GOLD_KEYS = sorted(
    (key for key in vbdata_dbt.keys if key.path[0] == "gold"), key=lambda k: k.to_user_string()
)


def read_copy_path(settings: Settings) -> Path:
    return settings.gold_path.with_name("vbdata_read.duckdb")


def publish_read_copy(source: Path, target: Path) -> None:
    """Copy every schema of ``source`` into ``target`` and swap it in atomically."""
    tmp = target.with_suffix(".duckdb.tmp")
    tmp.unlink(missing_ok=True)
    with duckdb.connect() as con:
        con.execute(f"attach '{source}' as src (read_only)")
        con.execute(f"attach '{tmp}' as dst (storage_version '{READ_COPY_STORAGE_VERSION}')")
        con.execute("copy from database src to dst")
    os.replace(tmp, target)  # readers holding the old file keep it until reconnect


@dg.asset(
    key=READ_COPY,
    deps=GOLD_KEYS,
    group_name="serving",
    kinds={"duckdb"},
    pool=DUCKDB_POOL,
    retry_policy=DUCKDB_RETRY,
    automation_condition=DBT_AUTOMATION,
    description="data/gold/vbdata_read.duckdb: a copy for DBeaver and notebooks.",
)
def duckdb_read_copy() -> dg.MaterializeResult[None]:
    settings = Settings.from_env()
    target = read_copy_path(settings)
    publish_read_copy(settings.gold_path, target)
    return dg.MaterializeResult(
        metadata={"path": str(target), "size_mb": round(target.stat().st_size / 1e6, 1)}
    )


DASHBOARDS = dg.AssetKey(["serving", "dashboards"])
# Locally the site follows every update. On a small server the build is heavy
# (~2.5-3 GB for a few minutes), so production sets VBDATA_DASHBOARDS_SCHEDULE=
# nightly: automation only builds a missing site (first start) and the 06:00
# catch-up job (transform_all) rebuilds it once a day.
DASHBOARDS_AUTOMATION = (
    BUILD_IF_MISSING
    if os.environ.get("VBDATA_DASHBOARDS_SCHEDULE", "on_update") == "nightly"
    else DBT_AUTOMATION
)
DASHBOARDS_DIR = DBT_PROJECT_DIR.parents[1] / "dashboards"


_ERROR_HINT = re.compile(
    r"error|heap out of memory|killed|not found|cannot|failed|empty", re.IGNORECASE
)


def error_lines(output: str, limit: int = 15) -> str:
    """The lines of npm/Evidence output that explain a failure (for the alert)."""
    lines = [line.strip() for line in output.splitlines() if _ERROR_HINT.search(line)]
    unique = list(dict.fromkeys(line for line in lines if line))
    return "\n".join(unique[:limit]) or "(no error lines; see the log metadata)"


def _npm(context: dg.AssetExecutionContext, args: list[str], env: dict[str, str]) -> None:
    """Run an npm command in the dashboards folder; its output goes to the run log."""
    result = subprocess.run(
        ["npm", *args], cwd=DASHBOARDS_DIR, env=env, capture_output=True, text=True, check=False
    )
    output = result.stdout + "\n" + result.stderr
    tail = output[-4000:]
    if result.returncode != 0:
        command = " ".join(args)
        raise dg.Failure(
            f"npm {command} failed (exit {result.returncode}):\n{error_lines(output)}",
            metadata={"log": tail},
        )
    context.log.info(f"npm {' '.join(args)}: ok\n{tail[-1500:]}")


@dg.asset(
    key=DASHBOARDS,
    deps=[READ_COPY],
    group_name="serving",
    kinds={"evidence"},
    automation_condition=DASHBOARDS_AUTOMATION,
    description=(
        "Evidence BI site (dashboards/build), served on :3001. Rebuilt after every "
        "read-copy update: `npm run sources` (queries -> Parquet) + `npm run build:strict`."
    ),
)
def dashboards(context: dg.AssetExecutionContext) -> dg.MaterializeResult[None]:
    if shutil.which("npm") is None:
        raise dg.Failure("npm not found: run this asset in Docker, or install Node.js 18+")
    env = {
        **os.environ,
        # Evidence resolves the file relative to the source folder (even an
        # absolute path), so pass the read copy relative to sources/vbdata.
        "EVIDENCE_SOURCE__vbdata__filename": os.path.relpath(
            read_copy_path(Settings.from_env()), DASHBOARDS_DIR / "sources" / "vbdata"
        ),
    }
    # A build that was killed half-way (e.g. out of memory) leaves Evidence's
    # generated template broken, and every later build fails on it: start clean.
    shutil.rmtree(DASHBOARDS_DIR / ".evidence" / "template", ignore_errors=True)
    if not (DASHBOARDS_DIR / "node_modules").exists():
        _npm(context, ["ci", "--no-audit", "--no-fund"], env)
    _npm(context, ["run", "sources"], env)
    _npm(context, ["run", "build:strict"], env)  # a broken query fails the run
    build = DASHBOARDS_DIR / "build"
    pages = sum(1 for _ in build.rglob("index.html"))
    site_dir = os.environ.get("VBDATA_SITE_DIR")
    if site_dir:
        published = publish_site(build, Path(site_dir))
        context.log.info(f"Published {pages} pages to {published}")
    url = os.environ.get("VBDATA_SITE_URL", "http://localhost:3001")
    return dg.MaterializeResult(metadata={"pages": pages, "url": url})


def publish_site(build: Path, site_dir: Path, keep: int = 2) -> Path:
    """Copy a finished build to site_dir/releases/<n> and repoint site_dir/current.

    The web server serves ``current`` (a symlink), so a visitor never sees a
    half-copied site, and the previous release stays for a quick rollback.
    """
    releases = site_dir / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    numbers = sorted(int(p.name) for p in releases.iterdir() if p.name.isdigit())
    release = releases / str((numbers[-1] + 1) if numbers else 1)
    shutil.copytree(build, release)
    link = site_dir / "current.tmp"
    link.unlink(missing_ok=True)
    link.symlink_to(release.relative_to(site_dir))
    os.replace(link, site_dir / "current")  # atomic switch
    for old in sorted(int(p.name) for p in releases.iterdir() if p.name.isdigit())[:-keep]:
        shutil.rmtree(releases / str(old))
    return release
