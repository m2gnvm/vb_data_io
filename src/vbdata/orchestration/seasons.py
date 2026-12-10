"""Which PlusLiga season(s) a DAG run should ingest.

A volleyball season runs from about September to May. Nightly runs ingest the
season their logical date falls in and do nothing in summer. A run triggered
with explicit seasons (the UI form, or a backfill) ingests exactly those.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from vbdata.connectors.plusliga.urls import SEASON_TOUR_IDS

SEASON_MONTHS = frozenset({9, 10, 11, 12, 1, 2, 3, 4, 5})


def season_start_year(day: date) -> int:
    """Season a day belongs to: 2024 for any day from July 2024 to June 2025."""
    return day.year if day.month >= 7 else day.year - 1


def in_season(day: date) -> bool:
    """True from September to May, when matches are played."""
    return day.month in SEASON_MONTHS


def resolve_seasons(requested: Sequence[int] | None, logical_date: date) -> list[int]:
    """Seasons to ingest for one DAG run.

    ``requested`` (from the ``seasons`` DAG param) wins. Otherwise a run inside
    the season ingests the current season, and a run in summer ingests nothing.
    """
    if requested:
        unknown = sorted(set(requested) - SEASON_TOUR_IDS.keys())
        if unknown:
            raise ValueError(f"Unknown PlusLiga season(s) {unknown}; add them to SEASON_TOUR_IDS")
        return sorted(set(requested))
    if not in_season(logical_date):
        return []
    season = season_start_year(logical_date)
    return [season] if season in SEASON_TOUR_IDS else []
