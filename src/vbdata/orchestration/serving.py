"""A read copy of the warehouse for people and tools (DBeaver, notebooks).

DuckDB allows one writer *or* several read-only processes, never both, so
any open connection to ``vbdata.duckdb`` (even read-only) blocks dbt. After
each Gold update this asset publishes a consistent copy,
``data/gold/vbdata_read.duckdb``, built in a temporary file and swapped in
atomically. Point DBeaver at the copy. Reconnect (or refresh) to see new data.
"""

import os
from pathlib import Path

import dagster as dg
import duckdb

from vbdata.config import Settings
from vbdata.orchestration.transform import (
    DBT_AUTOMATION,
    DUCKDB_POOL,
    DUCKDB_RETRY,
    vbdata_dbt,
)

READ_COPY = dg.AssetKey(["serving", "duckdb_read_copy"])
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
        con.execute(f"attach '{tmp}' as dst")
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
