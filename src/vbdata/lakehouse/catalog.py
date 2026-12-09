"""Iceberg catalog access.

Locally the catalog is a PyIceberg *SQL catalog* backed by SQLite, with data
files under ``<lakehouse>/warehouse``. In AWS (M4) the same code points at the
Glue Data Catalog and S3; only these properties change.
"""

from __future__ import annotations

from pathlib import Path

from pyiceberg.catalog import Catalog, load_catalog

CATALOG_NAME = "vbdata"
BRONZE = "bronze"  # Python writes Bronze tables; dbt builds Silver and Gold (ADR-005)


def catalog_properties(lakehouse_dir: Path) -> dict[str, str]:
    root = lakehouse_dir.resolve()
    return {
        "type": "sql",
        "uri": f"sqlite:///{root / 'catalog.db'}",
        "warehouse": f"file://{root / 'warehouse'}",
    }


def open_catalog(lakehouse_dir: Path) -> Catalog:
    (lakehouse_dir / "warehouse").mkdir(parents=True, exist_ok=True)
    catalog = load_catalog(CATALOG_NAME, **catalog_properties(lakehouse_dir))
    catalog.create_namespace_if_not_exists(BRONZE)
    return catalog
