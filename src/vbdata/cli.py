"""Command line interface: ``uv run vbdata --help``."""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum
from typing import Annotated

import typer

from vbdata.config import Settings
from vbdata.connectors.plusliga.bronze_tables import load_bronze_tables
from vbdata.connectors.plusliga.crawler import PlusLigaCrawler
from vbdata.connectors.plusliga.urls import LEAGUES
from vbdata.ingestion.bronze import BronzeStore
from vbdata.ingestion.http import PoliteHttpClient
from vbdata.lakehouse.catalog import open_catalog
from vbdata.logs import configure_logging
from vbdata.pipelines import run_dbt

app = typer.Typer(help="VBdata.io - turn every rally into intelligence.", no_args_is_help=True)


class Source(StrEnum):
    PLUSLIGA = "plusliga"
    TAURON1LIGA = "tauron1liga"
    TAURONLIGAKOBIET = "tauronligakobiet"


SeasonOpt = Annotated[
    list[int],
    typer.Option("--season", "-s", help="Season start year, e.g. 2024 for 2024/2025. Repeatable."),
]


@app.callback()
def main() -> None:
    """Configure logging for every command."""
    settings = Settings.from_env()
    configure_logging(settings.log_level, settings.log_json)


@app.command()
def ingest(
    source: Source,
    season: SeasonOpt,
    full_refresh: Annotated[bool, typer.Option(help="Re-fetch every page.")] = False,
    refresh_days: Annotated[
        int, typer.Option(help="Re-fetch pages for matches played within this many days.")
    ] = 7,
) -> None:
    """Fetch raw pages for one or more seasons into Bronze."""
    settings = Settings.from_env()
    store = BronzeStore(settings.bronze_dir)
    failed = False
    with PoliteHttpClient(settings.user_agent, settings.request_interval_s) as client:
        league = LEAGUES[source.value]
        crawler = PlusLigaCrawler(
            client,
            store,
            refresh_window=timedelta(days=refresh_days),
            full_refresh=full_refresh,
            league=league,
        )
        for year in season:
            manifest = crawler.ingest_season(league.season(year))
            typer.echo(
                f"{source.value} {manifest.params['season']}: {manifest.status}, "
                f"{manifest.http_requests} requests, {manifest.counts}"
            )
            for failure in manifest.failures[:20]:
                typer.echo(
                    f"  FAILED {failure.entity_type} {failure.source_record_id}: {failure.error}"
                )
            failed = failed or manifest.status != "succeeded"
    raise typer.Exit(code=1 if failed else 0)


@app.command()
def load(source: Source) -> None:
    """Parse Bronze snapshots into Bronze Iceberg tables (append-only, idempotent)."""
    settings = Settings.from_env()
    report = load_bronze_tables(
        BronzeStore(settings.bronze_dir),
        open_catalog(settings.lakehouse_dir),
        LEAGUES[source.value],
    )
    typer.echo(
        f"{source.value}: {report.snapshots_loaded} snapshots loaded, "
        f"{report.snapshots_skipped} already loaded or unparseable"
    )
    for r in report.results:
        typer.echo(f"  bronze.{r.table:<30} rows={r.rows_in:<6} appended={r.appended}")
    for error in report.errors[:20]:
        typer.echo(f"  ERROR {error}")
    raise typer.Exit(code=1 if report.errors else 0)


@app.command(
    context_settings={"allow_extra_args": True, "ignore_unknown_options": True},
)
def dbt(ctx: typer.Context) -> None:
    """Run dbt (Silver and Gold) against the local lakehouse, e.g. `vbdata dbt build`."""
    settings = Settings.from_env()
    args = ctx.args or ["build"]
    ok = run_dbt(args, settings.lakehouse_dir, settings.gold_path)
    raise typer.Exit(code=0 if ok else 1)
