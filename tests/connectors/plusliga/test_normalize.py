"""Tests for mapping PlusLiga source records to canonical models."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from vbdata.connectors.plusliga import normalize
from vbdata.connectors.plusliga.parsers import WARSAW
from vbdata.connectors.plusliga.schemas import CareerEntry, MatchPage, PlayerSeasonPage, SetRow
from vbdata.models import MatchStatus


def match(home: int, away: int, day: date, sets: tuple[int, int] | None = (3, 0)) -> MatchPage:
    return MatchPage(
        match_id=1,
        home_team_id=home,
        home_team_name="H",
        away_team_id=away,
        away_team_name="A",
        start_time=datetime(day.year, day.month, day.day, 18, 0, tzinfo=WARSAW),
        home_sets=sets[0] if sets else None,
        away_sets=sets[1] if sets else None,
        sets=[SetRow(set_number=i, is_golden_set=False, duration_minutes=25,
                     home_points=25, away_points=20) for i in (1, 2, 3)] if sets else [],
        phase="Zasadnicza", round=1, match_number="001", mvp_player_id=None, mvp_name=None,
        attendance=None, referees=[], venue=None,
    )  # fmt: skip


def stint(team: int, start: date, end: date, tour: int = 47) -> CareerEntry:
    return CareerEntry(
        date_from=start,
        date_to=end,
        position_label="Libero",
        shirt_number=7,
        team_name=f"Team {team}",
        team_url=f"https://www.tauronliga.pl/teams/id/{team}/tour/{tour}.html",
    )


def player(career: list[CareerEntry]) -> PlayerSeasonPage:
    return PlayerSeasonPage(
        tour_id=47, player_id=478, full_name="P", current_team_name=None, birth_date=None,
        height_cm=None, weight_kg=None, spike_reach_cm=None, position_label=None,
        career=career, matches=[],
    )  # fmt: skip


# ---------------------------------------------------- team resolution


def test_mid_season_transfer_uses_dated_career_stint() -> None:
    """Real case: a libero moved from team 18 to team 3 in December 2024. The team
    pages only list him for team 3, but his early matches were for team 18."""
    p = player(
        [
            stint(3, date(2024, 12, 11), date(2025, 5, 31)),
            stint(18, date(2024, 9, 5), date(2024, 12, 10)),
            stint(3, date(2023, 9, 1), date(2024, 5, 31), tour=44),  # other season
        ]
    )
    early = match(home=18, away=45, day=date(2024, 10, 20))
    late = match(home=3, away=45, day=date(2025, 1, 15))
    assert normalize.player_team_for_match(p, early, roster_team_ids={3}) == 18
    assert normalize.player_team_for_match(p, late, roster_team_ids={3}) == 3


def test_transfer_between_the_two_opponents_is_resolved_by_date() -> None:
    p = player(
        [
            stint(10, date(2024, 9, 1), date(2024, 12, 31)),
            stint(20, date(2025, 1, 1), date(2025, 5, 31)),
        ]
    )
    assert normalize.player_team_for_match(p, match(10, 20, date(2024, 10, 1)), {10, 20}) == 10
    assert normalize.player_team_for_match(p, match(10, 20, date(2025, 2, 1)), {10, 20}) == 20


def test_roster_fallback_without_career() -> None:
    assert normalize.player_team_for_match(player([]), match(10, 20, date(2024, 10, 1)), {20}) == 20
    assert (
        normalize.player_team_for_match(player([]), match(10, 20, date(2024, 10, 1)), {30}) is None
    )


# ---------------------------------------------------------- canonical


def test_completed_and_scheduled_status() -> None:
    assert (
        normalize.to_match(match(10, 20, date(2024, 10, 1)), 2024).status is MatchStatus.COMPLETED
    )
    scheduled = normalize.to_match(match(10, 20, date(2024, 10, 1), sets=None), 2024)
    assert scheduled.status is MatchStatus.SCHEDULED
    assert scheduled.home_sets_won is None


def test_provisional_ids() -> None:
    m = normalize.to_match(match(10, 20, date(2024, 10, 1)), 2024)
    assert (m.match_id, m.home_team_id, m.season_id) == (
        "pls-match-1",
        "pls-team-10",
        "plusliga-2024",
    )
    assert normalize.venue_id("Hala Łódź Sport-Arena") == "pls-venue-hala-odz-sport-arena"


@pytest.mark.parametrize(
    ("total", "pct", "expected"),
    [(7, 43.0, 3), (19, 58.0, 11), (100, 51.0, 51), (0, None, 0), (5, None, None)],
)
def test_count_from_rounded_percentage(total: int, pct: float | None, expected: int | None) -> None:
    assert normalize._count_from_pct(total, pct) == expected
