"""Map PlusLiga source records to canonical models.

IDs here are *provisional*, source-scoped (``pls-team-61``). The crosswalk to
stable cross-source IDs (``map_source_team_id`` etc.) arrives in M2.
"""

from __future__ import annotations

import re
import unicodedata

from vbdata.connectors.plusliga.schemas import MatchPage, PlayerMatchRow, PlayerSeasonPage
from vbdata.models import Match, MatchSet, MatchStatus, PlayerMatchStats

COMPETITION_ID = "plusliga"


def season_id(start_year: int) -> str:
    return f"plusliga-{start_year}"


def team_id(source_id: int) -> str:
    return f"pls-team-{source_id}"


def player_id(source_id: int) -> str:
    return f"pls-player-{source_id}"


def match_id(source_id: int) -> str:
    return f"pls-match-{source_id}"


def venue_id(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return "pls-venue-" + re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


def match_status(page: MatchPage) -> MatchStatus:
    home, away = page.home_sets, page.away_sets
    if home is None or away is None:
        return MatchStatus.SCHEDULED
    return MatchStatus.COMPLETED if max(home, away) == 3 else MatchStatus.IN_PROGRESS


def to_match(page: MatchPage, start_year: int) -> Match:
    if page.start_time is None:
        raise ValueError(f"match {page.match_id} has no start time")
    status = match_status(page)
    played = status is not MatchStatus.SCHEDULED
    return Match(
        match_id=match_id(page.match_id),
        competition_id=COMPETITION_ID,
        season_id=season_id(start_year),
        home_team_id=team_id(page.home_team_id),
        away_team_id=team_id(page.away_team_id),
        match_date=page.start_time.date(),
        start_time=page.start_time,
        status=status,
        venue_id=venue_id(page.venue.name) if page.venue else None,
        phase=page.phase,
        round=page.round,
        home_sets_won=page.home_sets if played else None,
        away_sets_won=page.away_sets if played else None,
        attendance=page.attendance,
        mvp_player_id=player_id(page.mvp_player_id) if page.mvp_player_id else None,
    )


def to_sets(page: MatchPage) -> list[MatchSet]:
    return [
        MatchSet(
            match_id=match_id(page.match_id),
            set_number=row.set_number,
            home_points=row.home_points,
            away_points=row.away_points,
            duration_minutes=row.duration_minutes,
            is_golden_set=row.is_golden_set,
        )
        for row in page.sets
    ]


_CAREER_TEAM = re.compile(r"/teams/id/(\d+)/tour/(\d+)")


def player_team_for_match(
    player: PlayerSeasonPage, match: MatchPage, roster_team_ids: set[int]
) -> int | None:
    """Which of the two teams in ``match`` the player represented.

    Team pages only list the *current* roster, so a player who moved mid-season
    is resolved with the dated stints in their career table (team URL contains
    the team and season IDs). Falls back to roster membership.
    """
    teams = {match.home_team_id, match.away_team_id}
    stints = []
    for entry in player.career:
        found = _CAREER_TEAM.search(entry.team_url or "")
        if found and int(found.group(2)) == player.tour_id:
            stints.append((int(found.group(1)), entry.date_from, entry.date_to))

    if match.start_time is not None:
        day = match.start_time.date()
        covering = {
            team
            for team, start, end in stints
            if team in teams and (start is None or start <= day) and (end is None or day <= end)
        }
        if len(covering) == 1:
            return covering.pop()

    candidates = teams & (roster_team_ids | {team for team, _, _ in stints})
    return candidates.pop() if len(candidates) == 1 else None


def _count_from_pct(total: int, pct: float | None) -> int | None:
    """PLS publishes reception quality as a rounded percentage; recover the count.

    Unique for totals up to 100 (one count = at least 1 percentage point).
    """
    if total == 0:
        return 0
    if pct is None:
        return None
    return round(total * pct / 100)


def to_player_match_stats(
    row: PlayerMatchRow, source_player_id: int, source_team_id: int
) -> PlayerMatchStats:
    return PlayerMatchStats(
        match_id=match_id(row.match_id),
        player_id=player_id(source_player_id),
        team_id=team_id(source_team_id),
        sets_played=row.sets_played,
        points_total=row.points_total,
        serve_attempts=row.serve_total,
        serve_errors=row.serve_errors,
        service_aces=row.serve_aces,
        reception_attempts=row.reception_total,
        reception_errors=row.reception_errors,
        positive_receptions=_count_from_pct(row.reception_total, row.reception_positive_pct),
        perfect_receptions=_count_from_pct(row.reception_total, row.reception_perfect_pct),
        attack_attempts=row.attack_total,
        attack_errors=row.attack_errors,
        attack_blocked=row.attack_blocked,
        attack_kills=row.attack_kills,
        block_points=row.block_points,
    )
