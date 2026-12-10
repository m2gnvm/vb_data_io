"""Pipeline steps that connect layers, free of CLI concerns so Dagster assets
(M3) can call the same functions.

    ingest (crawler)  ->  Bronze HTML snapshots
    load              ->  Bronze Iceberg tables      (Python, this module)
    dbt build         ->  Silver and Gold models     (SQL, ADR-005)
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

from vbdata.lakehouse.catalog import catalog_properties

DBT_PROJECT_DIR = Path(__file__).resolve().parents[2] / "transformations" / "dbt_vbdata"


def dbt_environment(lakehouse_dir: Path, gold_path: Path) -> dict[str, str]:
    """Environment variables read by transformations/dbt_vbdata/profiles.yml."""
    props = catalog_properties(lakehouse_dir)
    # The dbt iceberg plugin opens the SQLite catalog on every run, even for
    # seeds, so its folder must exist before the first Bronze load.
    lakehouse_dir.mkdir(parents=True, exist_ok=True)
    gold_path.parent.mkdir(parents=True, exist_ok=True)
    return {
        "VBDATA_ICEBERG_URI": props["uri"],
        "VBDATA_ICEBERG_WAREHOUSE": props["warehouse"],
        "VBDATA_GOLD_PATH": str(gold_path.resolve()),
    }


def run_dbt(args: Sequence[str], lakehouse_dir: Path, gold_path: Path) -> bool:
    """Run a dbt command (e.g. ``["build"]``) against the local lakehouse."""
    from dbt.cli.main import dbtRunner  # imported lazily: dbt is slow to import

    os.environ.update(dbt_environment(lakehouse_dir, gold_path))
    cli_args = [
        *args,
        "--project-dir", str(DBT_PROJECT_DIR),
        "--profiles-dir", str(DBT_PROJECT_DIR),
    ]  # fmt: skip
    result = dbtRunner().invoke(cli_args)
    return bool(result.success)
