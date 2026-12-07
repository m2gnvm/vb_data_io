"""Command line interface: ``uv run vbdata --help``."""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum
from typing import Annotated

import typer

from vbdata.config import Settings
from vbdata.connectors.plusliga.crawler import PlusLigaCrawler
from vbdata.connectors.plusliga.urls import SeasonRef
from vbdata.connectors.plusliga.validate import validate_season
from vbdata.ingestion.bronze import BronzeStore
from vbdata.ingestion.http import PoliteHttpClient
from vbdata.logs import configure_logging

app = typer.Typer(help="VBdata.io - turn every rally into intelligence.", no_args_is_help=True)


class Source(StrEnum):
    PLUSLIGA = "plusliga"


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
        crawler = PlusLigaCrawler(
            client, store, refresh_window=timedelta(days=refresh_days), full_refresh=full_refresh
        )
        for year in season:
            manifest = crawler.ingest_season(SeasonRef.from_start_year(year))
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
def validate(source: Source, season: SeasonOpt) -> None:
    """Validate ingested seasons against canonical schemas and reconcile points."""
    store = BronzeStore(Settings.from_env().bronze_dir)
    ok = True
    for year in season:
        report = validate_season(store, SeasonRef.from_start_year(year))
        typer.echo("\n".join(report.summary_lines()))
        ok = ok and report.ok
    raise typer.Exit(code=0 if ok else 1)
