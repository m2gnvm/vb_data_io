"""Extract and Load as Dagster assets, one set per PLS league (factory).

    bronze/<league>_pages  (partitioned by season)  raw HTML snapshots, data/bronze/
            │
            ▼
    bronze/<league>_*      (8 assets, one multi-asset) Bronze Iceberg tables

for <league> in plusliga, tauron1liga. Each league is its own source: own
season partitions, own crawl job and nightly schedule, own Bronze tables and
an own HTTP pool (each site gets at most 1 request/s, both can run at once).
dbt unions the leagues in Silver (brz_pls__* views).

Season partitions make backfills a UI action: select partition ``2023`` and
materialize. The Bronze tables are not partitioned: the loader appends every
snapshot that is not loaded yet, whichever season it belongs to.
"""

# No `from __future__ import annotations`: Dagster reads the real CrawlConfig
# type from the asset signature.
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import dagster as dg

from vbdata.config import Settings
from vbdata.connectors.plusliga.bronze_tables import all_tables
from vbdata.connectors.plusliga.urls import LEAGUES, PLUSLIGA, League


class CrawlConfig(dg.Config):
    full_refresh: bool = False
    refresh_days: int = 7


# Runs when any season's pages were updated. The stock "eager" condition waits
# until no dependency is missing, which would wait for all season partitions.
# Also runs once when the assets are missing (e.g. a new Dagster instance on an
# existing lakehouse), but not again after a failed attempt.
BRONZE_AUTOMATION = dg.AutomationCondition.eager().without(
    ~dg.AutomationCondition.any_deps_missing()
) | (
    dg.AutomationCondition.missing()
    & ~dg.AutomationCondition.in_progress()
    & ~dg.AutomationCondition.execution_failed()
)


@dataclass(frozen=True)
class LeagueAssets:
    league: League
    seasons: dg.StaticPartitionsDefinition
    pages_key: dg.AssetKey
    http_pool: str
    pages: dg.AssetsDefinition
    tables: dg.AssetsDefinition


def pages_key(league: League) -> dg.AssetKey:
    return dg.AssetKey(["bronze", f"{league.key}_pages"])


def league_assets(league: League) -> LeagueAssets:
    """The Extract + Load assets of one PLS league."""
    seasons = dg.StaticPartitionsDefinition([str(year) for year in sorted(league.season_tour_ids)])
    key = pages_key(league)
    http_pool = f"{league.key}_http"

    @dg.asset(
        key=key,
        partitions_def=seasons,
        group_name="bronze",
        kinds={"python", "html"},
        pool=http_pool,
        retry_policy=dg.RetryPolicy(max_retries=2, delay=600),
        description=(
            f"Raw {league.name} pages of one season ({league.base_url}: schedule, "
            "matches, teams, players) as immutable Bronze snapshots in data/bronze/. "
            "Only new or recently played matches are fetched (refresh window)."
        ),
    )
    def pages(context: dg.AssetExecutionContext, config: CrawlConfig) -> dg.MaterializeResult[Any]:
        from vbdata.connectors.plusliga.crawler import PlusLigaCrawler
        from vbdata.ingestion.bronze import BronzeStore
        from vbdata.ingestion.http import PoliteHttpClient

        season = int(context.partition_key)
        settings = Settings.from_env()
        with PoliteHttpClient(settings.user_agent, settings.request_interval_s) as client:
            crawler = PlusLigaCrawler(
                client,
                BronzeStore(settings.bronze_dir),
                refresh_window=timedelta(days=config.refresh_days),
                full_refresh=config.full_refresh,
                league=league,
            )
            manifest = crawler.ingest_season(league.season(season))

        metadata: dict[str, dg.RawMetadataValue] = {
            "ingestion_run_id": manifest.run_id,
            "status": manifest.status,
            "http_requests": manifest.http_requests,
            "counts": dg.MetadataValue.json(manifest.counts),
            "failures": len(manifest.failures),
        }
        if manifest.status != "succeeded":
            examples = "; ".join(f"{f.source_record_id}: {f.error}" for f in manifest.failures[:5])
            raise dg.Failure(
                f"{league.name} season {season} crawl {manifest.status}: {examples}",
                metadata=metadata,
            )
        return dg.MaterializeResult(metadata=metadata)

    specs = all_tables(league)

    @dg.multi_asset(
        specs=[
            dg.AssetSpec(
                key=["bronze", spec.name],
                deps=[key],
                group_name="bronze",
                kinds={"iceberg"},
                skippable=True,
                automation_condition=BRONZE_AUTOMATION,
                description=(
                    f"Bronze Iceberg table bronze.{spec.name} ({league.name}): "
                    "append-only, every page version."
                ),
            )
            for spec in specs
        ],
        name=f"{league.key}_bronze_tables",
        can_subset=False,
    )
    def tables(context: dg.AssetExecutionContext) -> Iterator[dg.MaterializeResult[Any]]:
        """Append new Bronze snapshots of this league to its Bronze Iceberg tables.

        When nothing new was loaded, no asset is materialized, so nothing
        downstream (dbt) is triggered (except to register existing tables once).
        """
        from vbdata.connectors.plusliga.bronze_tables import load_bronze_tables
        from vbdata.ingestion.bronze import BronzeStore
        from vbdata.lakehouse.catalog import open_catalog

        settings = Settings.from_env()
        catalog = open_catalog(settings.lakehouse_dir)
        report = load_bronze_tables(BronzeStore(settings.bronze_dir), catalog, league)
        if report.errors:
            raise dg.Failure(
                f"{len(report.errors)} snapshot(s) failed to load: {report.errors[:5]}"
            )
        if report.snapshots_loaded == 0:
            # Nothing new. Still register Iceberg tables that exist but that this
            # Dagster instance has never seen (e.g. loaded earlier by the CLI).
            unseen = [
                spec
                for spec in specs
                if catalog.table_exists(spec.identifier)
                and context.instance.get_latest_materialization_event(
                    dg.AssetKey(["bronze", spec.name])
                )
                is None
            ]
            context.log.info(
                f"No new Bronze snapshots; registering {len(unseen)} existing table(s)."
            )
            for spec in unseen:
                yield dg.MaterializeResult(
                    asset_key=["bronze", spec.name],
                    metadata={"rows_appended": 0, "note": "existing table registered"},
                )
            return
        for result in report.results:
            yield dg.MaterializeResult(
                asset_key=["bronze", result.table],
                metadata={"rows_appended": result.appended, "rows_in": result.rows_in},
            )

    return LeagueAssets(league, seasons, key, http_pool, pages, tables)


LEAGUE_ASSETS: dict[str, LeagueAssets] = {key: league_assets(lg) for key, lg in LEAGUES.items()}

# PlusLiga shortcuts (used across the code base and in tests).
PAGES = LEAGUE_ASSETS[PLUSLIGA.key].pages_key
SEASONS = LEAGUE_ASSETS[PLUSLIGA.key].seasons
