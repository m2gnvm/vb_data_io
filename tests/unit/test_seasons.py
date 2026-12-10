from datetime import date

import pytest

from vbdata.orchestration.seasons import in_season, resolve_seasons, season_start_year


@pytest.mark.parametrize(
    ("day", "season"),
    [(date(2024, 7, 1), 2024), (date(2024, 12, 31), 2024), (date(2025, 5, 31), 2024)],
)
def test_season_start_year(day: date, season: int) -> None:
    assert season_start_year(day) == season


def test_in_season_runs_september_to_may() -> None:
    assert in_season(date(2024, 9, 1))
    assert in_season(date(2025, 5, 15))
    assert not in_season(date(2025, 7, 15))


def test_nightly_run_ingests_current_season() -> None:
    assert resolve_seasons(None, date(2024, 10, 5)) == [2024]
    assert resolve_seasons([], date(2025, 3, 1)) == [2024]


def test_summer_run_ingests_nothing() -> None:
    assert resolve_seasons(None, date(2025, 7, 15)) == []


def test_requested_seasons_win_and_are_deduplicated() -> None:
    assert resolve_seasons([2024, 2023, 2024], date(2025, 7, 15)) == [2023, 2024]


def test_unknown_season_is_rejected() -> None:
    with pytest.raises(ValueError, match="1999"):
        resolve_seasons([1999], date(2025, 1, 1))
