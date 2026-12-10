"""Parser tests on synthetic pages that mirror the real PlusLiga markup."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from tests.connectors.plusliga import pages
from vbdata.connectors.plusliga.parsers import (
    WARSAW,
    ParseError,
    parse_match,
    parse_player_season,
    parse_schedule,
    parse_team_season,
)

ALPHA = (10, "Team Alpha")
BETA = (20, "Team Beta")


# --------------------------------------------------------------- schedule


def test_schedule_ignores_latest_games_widget() -> None:
    html = pages.schedule_page(
        games=[pages.Game(1001, ALPHA, BETA), pages.Game(1002, BETA, ALPHA, sets=None)],
        widget_games=[pages.Game(9999, ALPHA, BETA)],
    )
    schedule = parse_schedule(html, tour_id=47)
    assert [e.match_id for e in schedule.entries] == [1001, 1002]


def test_schedule_entry_fields() -> None:
    html = pages.schedule_page([pages.Game(1001, ALPHA, BETA, sets=(3, 2), phase="PO")])
    entry = parse_schedule(html, tour_id=47).entries[0]
    assert entry.team_ids == (10, 20)
    assert (entry.team_a_name, entry.team_b_name) == ("Team Alpha", "Team Beta")
    assert (entry.team_a_sets, entry.team_b_sets) == (3, 2)
    assert entry.phase_code == "PO"
    assert entry.start_time == datetime(2024, 9, 13, 20, 30, tzinfo=WARSAW)


def test_schedule_unplayed_match_has_no_score() -> None:
    entry = parse_schedule(pages.schedule_page([pages.Game(1, ALPHA, BETA, sets=None)]), 47)
    assert entry.entries[0].team_a_sets is None


def test_schedule_future_match_without_confirmed_hour() -> None:
    # PLS shows only a date until the TV schedule confirms the hour.
    html = pages.schedule_page([pages.Game(1, ALPHA, BETA, when="26.12.2026", sets=None)])
    entry = parse_schedule(html, 53).entries[0]
    assert entry.match_date == date(2026, 12, 26)
    assert entry.start_time is None
    assert entry.earliest_start == datetime(2026, 12, 26, tzinfo=WARSAW)


def test_schedule_entry_with_hour_has_both() -> None:
    entry = parse_schedule(pages.schedule_page([pages.Game(1, ALPHA, BETA)]), 47).entries[0]
    assert entry.match_date == date(2024, 9, 13)
    assert entry.earliest_start == entry.start_time == datetime(2024, 9, 13, 20, 30, tzinfo=WARSAW)


def test_schedule_entry_without_date_is_an_error() -> None:
    with pytest.raises(ParseError, match="missing date"):
        parse_schedule(pages.schedule_page([pages.Game(1, ALPHA, BETA, when="TBA")]), 47)


def test_schedule_golden_set_score_is_ignored() -> None:
    html = pages.schedule_page([pages.Game(1, ALPHA, BETA, sets=(3, 2), golden=(15, 12))])
    entry = parse_schedule(html, 47).entries[0]
    assert (entry.team_a_sets, entry.team_b_sets) == (3, 2)


def test_schedule_without_matches_is_an_error() -> None:
    with pytest.raises(ParseError, match="no season matches"):
        parse_schedule(pages.schedule_page([], widget_games=[pages.Game(1, ALPHA, BETA)]), 47)


# ------------------------------------------------------------------ match


def test_match_page() -> None:
    info = pages.MatchInfo(
        1001,
        home=ALPHA,
        away=BETA,
        sets=[(29, 31), (25, 20), (25, 18), (25, 19)],
        durations=["0:35", "0:24", "1:02", "0:27"],
    )
    page = parse_match(pages.match_page(info), match_id=1001)
    assert (page.home_team_id, page.away_team_id) == (10, 20)
    assert page.home_team_name == "Team Alpha"
    assert (page.home_sets, page.away_sets) == (3, 1)
    first = page.sets[0]
    assert (first.set_number, first.home_points, first.away_points) == (1, 29, 31)
    assert [s.duration_minutes for s in page.sets] == [35, 24, 62, 27]
    assert page.round == 1
    assert page.phase == "Zasadnicza"
    assert page.mvp_player_id == 101
    assert page.attendance == 1500
    assert page.referees == ["Anna Sędzia", "Piotr Sędzia"]
    assert page.venue is not None
    assert (page.venue.name, page.venue.capacity) == ("Hala Testowa", 3000)


def test_match_not_played() -> None:
    info = pages.MatchInfo(1, ALPHA, BETA, sets=[], mvp=None, attendance=None, venue=None)
    page = parse_match(pages.match_page(info), match_id=1)
    assert page.home_sets is None
    assert page.sets == []
    assert page.venue is None
    assert page.mvp_player_id is None


def test_match_page_without_header_is_an_error() -> None:
    with pytest.raises(ParseError, match="match header"):
        parse_match("<html><body><h1>Mecze</h1></body></html>", match_id=1)


# ------------------------------------------------------------------- team


def test_team_page_roster() -> None:
    html = pages.team_page(
        47, "Team Alpha", [(101, "Jan Alfa", 7, "Przyjmujący"), (102, "Adam Beta", 1, "Libero")]
    )
    team = parse_team_season(html, tour_id=47, team_id=10)
    assert team.team_name == "Team Alpha"
    assert [(r.player_id, r.name, r.shirt_number) for r in team.roster] == [
        (101, "Jan Alfa", 7),
        (102, "Adam Beta", 1),
    ]
    assert team.roster[1].position_label == "Libero"


def test_team_page_roster_with_polish_player_links() -> None:
    # The women's site links players as /zawodnicy/id/<id>/tour/<tour>.
    html = pages.team_page(54, "Volley Ladies", [(3276, "Ola", 5, "Przyjmująca")], "zawodnicy")
    team = parse_team_season(html, tour_id=54, team_id=1)
    assert [(r.player_id, r.position_label) for r in team.roster] == [(3276, "Przyjmująca")]


def test_team_page_without_players_is_an_error() -> None:
    # An empty roster means the markup changed; silently crawling no players
    # is worse than failing.
    with pytest.raises(ParseError, match="no players"):
        parse_team_season(pages.team_page(47, "Team Alpha", []), tour_id=47, team_id=10)


# ----------------------------------------------------------------- player


def test_player_page() -> None:
    html = pages.player_page(
        "Jan Alfa",
        "Team Alpha",
        [pages.StatsRow(1001, points=14), pages.StatsRow(1002, reception=(0, "-", "-"))],
    )
    player = parse_player_season(html, tour_id=47, player_id=101)
    assert player.full_name == "Jan Alfa"
    assert player.current_team_name == "Team Alpha"
    assert player.birth_date == date(2000, 6, 3)
    assert (player.height_cm, player.weight_kg, player.spike_reach_cm) == (198, 86, 350)
    assert player.position_label == "Przyjmujący"
    assert player.career[0].shirt_number == 7
    assert player.career[0].date_from == date(2024, 9, 11)

    first, second = player.matches
    assert first.match_id == 1001
    assert first.points_total == 14
    assert first.points_balance == 5
    assert first.serve_eff_pct == -8.0
    assert first.reception_positive_pct == 60.0
    assert (first.attack_total, first.attack_kills, first.attack_blocked) == (20, 9, 1)
    assert second.reception_positive_pct is None


def test_player_without_per_match_table() -> None:
    player = parse_player_season(pages.player_page("Old Timer", "Team", []), 5, 1)
    assert player.matches == []


def test_player_table_column_change_is_an_error() -> None:
    header = pages.HEADER.replace("<th>Wyblok</th>", "<th>Nowa</th>")
    html = pages.player_page("Jan", "Team", [pages.StatsRow(1)], header=header)
    with pytest.raises(ParseError, match="columns changed"):
        parse_player_season(html, 47, 1)
