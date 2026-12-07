"""Pipeline steps that connect layers (Bronze -> Silver, Silver -> Gold).

Kept free of CLI concerns so Airflow tasks (M3) can call the same functions.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import structlog
from pyiceberg.catalog import Catalog

from vbdata.connectors.plusliga.silver import KEYS, build_season
from vbdata.connectors.plusliga.urls import SeasonRef
from vbdata.identity import IdentityResolver
from vbdata.ingestion.bronze import BronzeStore
from vbdata.lakehouse.catalog import catalog_properties
from vbdata.lakehouse.silver import WriteResult, mapping_rows, read_mappings, write_rows

log = structlog.get_logger(__name__)

DBT_PROJECT_DIR = Path(__file__).resolve().parents[2] / "transformations" / "dbt_vbdata"


@dataclass
class SilverLoad:
    season: str
    results: list[WriteResult]
    errors: list[str]
    warnings: list[str]


def load_plusliga_season(store: BronzeStore, catalog: Catalog, season: SeasonRef) -> SilverLoad:
    """Bronze -> canonical rows -> Iceberg upserts for one PlusLiga season."""
    resolver = IdentityResolver(read_mappings(catalog))
    build = build_season(store, season, resolver)
    now = datetime.now(UTC)
    results = [write_rows(catalog, "source_id_map", mapping_rows(resolver.new_mappings, now))]
    for table in KEYS:
        results.append(write_rows(catalog, table, build.rows(table)))
    for r in results:
        log.info("silver_table_written", table=r.table, rows=r.rows_in, inserted=r.inserted,
                 updated=r.updated)  # fmt: skip
    return SilverLoad(season.label, results, build.errors, build.warnings)


def dbt_environment(lakehouse_dir: Path, gold_path: Path) -> dict[str, str]:
    """Environment variables read by transformations/dbt_vbdata/profiles.yml."""
    props = catalog_properties(lakehouse_dir)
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
