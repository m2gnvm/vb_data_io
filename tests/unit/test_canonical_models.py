"""Tests for the canonical data contracts."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from vbdata.models import (
    Competition,
    Gender,
    Match,
    MatchSet,
    MatchStatus,
    Player,
    PlayerMatchStats,
    Position,
    Season,
)


def make_match(**overrides: Any) -> Match:
    data: dict[str, Any] = {
        "match_id": "m1",
        "competition_id": "plusliga",
        "season_id": "plusliga_2026",
        "home_team_id": "slepsk",
        "away_team_id": "skra",
        "match_date": date(2026, 11, 28),
        "status": MatchStatus.COMPLETED,
        "home_sets_won": 3,
        "away_sets_won": 1,
    }
    data.update(overrides)
    return Match(**data)


# ------------------------------------------------------------ Competition


def test_competition_valid() -> None:
    c = Competition(competition_id="plusliga", name="PlusLiga", country="POL", gender=Gender.MEN)
    assert c.gender is Gender.MEN


def test_competition_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        Competition(competition_id="x", name="X", sponsor="Y")  # type: ignore[call-arg]


@pytest.mark.parametrize("country", ["PL", "pol", "POLAND"])
def test_competition_rejects_non_iso3_country(country: str) -> None:
    with pytest.raises(ValidationError):
        Competition(competition_id="x", name="X", country=country)


def test_models_are_immutable() -> None:
    c = Competition(competition_id="x", name="X")
    with pytest.raises(ValidationError):
        c.name = "Y"  # type: ignore[misc]


# ----------------------------------------------------------------- Season


def test_season_two_year_and_single_year() -> None:
    Season(season_id="s", competition_id="c", name="2025/2026", start_year=2025, end_year=2026)
    Season(season_id="s", competition_id="c", name="2026", start_year=2026, end_year=2026)


def test_season_rejects_bad_years() -> None:
    with pytest.raises(ValidationError, match="end_year"):
        Season(season_id="s", competition_id="c", name="x", start_year=2025, end_year=2027)


# ------------------------------------------------------------------ Match


def test_completed_match_winner() -> None:
    assert make_match().winner_team_id == "slepsk"
    assert make_match(home_sets_won=2, away_sets_won=3).winner_team_id == "skra"


def test_match_rejects_same_teams() -> None:
    with pytest.raises(ValidationError, match="must differ"):
        make_match(away_team_id="slepsk")


@pytest.mark.parametrize(("home", "away"), [(2, 2), (3, 3), (1, 0), (None, 3)])
def test_completed_match_requires_valid_set_score(home: int | None, away: int | None) -> None:
    with pytest.raises(ValidationError):
        make_match(home_sets_won=home, away_sets_won=away)


def test_scheduled_match_has_no_score() -> None:
    m = make_match(status=MatchStatus.SCHEDULED, home_sets_won=None, away_sets_won=None)
    assert m.winner_team_id is None
    with pytest.raises(ValidationError, match="cannot have a set score"):
        make_match(status=MatchStatus.SCHEDULED)


def test_in_progress_match_allows_partial_score() -> None:
    make_match(status=MatchStatus.IN_PROGRESS, home_sets_won=1, away_sets_won=0)


def test_match_requires_timezone_aware_start_time() -> None:
    make_match(start_time=datetime(2026, 11, 28, 11, 0, tzinfo=UTC))
    with pytest.raises(ValidationError):
        make_match(start_time=datetime(2026, 11, 28, 11, 0))  # noqa: DTZ001


def test_match_rejects_start_time_far_from_match_date() -> None:
    with pytest.raises(ValidationError, match="start_time"):
        make_match(start_time=datetime(2026, 12, 5, 11, 0, tzinfo=UTC))


# --------------------------------------------------------------- MatchSet


def test_set_valid_and_winner() -> None:
    s = MatchSet(match_id="m1", set_number=1, home_points=29, away_points=31, duration_minutes=35)
    assert not s.home_won


def test_set_rejects_tie_and_negative_points() -> None:
    with pytest.raises(ValidationError):
        MatchSet(match_id="m1", set_number=1, home_points=25, away_points=25)
    with pytest.raises(ValidationError):
        MatchSet(match_id="m1", set_number=1, home_points=-1, away_points=25)


def test_golden_set_rules() -> None:
    MatchSet(match_id="m1", set_number=6, home_points=15, away_points=13, is_golden_set=True)
    with pytest.raises(ValidationError, match="golden set"):
        MatchSet(match_id="m1", set_number=6, home_points=15, away_points=13)
    with pytest.raises(ValidationError, match="golden set"):
        MatchSet(match_id="m1", set_number=5, home_points=15, away_points=13, is_golden_set=True)


# ----------------------------------------------------------------- Player


def test_player_position_values() -> None:
    p = Player(player_id="p1", full_name="Ignacio Luengas", position="OH")  # type: ignore[arg-type]
    assert p.position is Position.OUTSIDE_HITTER
    with pytest.raises(ValidationError):
        Player(player_id="p1", full_name="X", position="Receiver")  # type: ignore[arg-type]


# ------------------------------------------------------- PlayerMatchStats


def make_stats(**overrides: Any) -> PlayerMatchStats:
    data: dict[str, Any] = {"match_id": "m1", "player_id": "p1", "team_id": "t1"}
    data.update(overrides)
    return PlayerMatchStats(**data)


def test_missing_stats_are_none_not_zero() -> None:
    s = make_stats()
    assert s.attack_attempts is None
    assert s.attack_efficiency is None
    assert s.positive_reception_pct is None


def test_attack_efficiency() -> None:
    s = make_stats(attack_attempts=20, attack_kills=10, attack_errors=2, attack_blocked=1)
    assert s.attack_efficiency == pytest.approx(7 / 20)


def test_attack_efficiency_zero_attempts_is_none() -> None:
    s = make_stats(attack_attempts=0, attack_kills=0, attack_errors=0, attack_blocked=0)
    assert s.attack_efficiency is None


def test_positive_reception_pct() -> None:
    s = make_stats(reception_attempts=10, positive_receptions=6, perfect_receptions=3)
    assert s.positive_reception_pct == pytest.approx(0.6)


@pytest.mark.parametrize(
    "overrides",
    [
        {"attack_attempts": 5, "attack_kills": 4, "attack_errors": 2},
        {"serve_attempts": 3, "service_aces": 2, "serve_errors": 2},
        {"reception_attempts": 4, "positive_receptions": 3, "reception_errors": 2},
        {"positive_receptions": 2, "perfect_receptions": 3},
    ],
)
def test_subtotals_cannot_exceed_totals(overrides: dict[str, int]) -> None:
    with pytest.raises(ValidationError, match="exceeds"):
        make_stats(**overrides)


def test_negative_counts_rejected() -> None:
    with pytest.raises(ValidationError):
        make_stats(service_aces=-1)
