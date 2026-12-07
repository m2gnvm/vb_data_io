"""Map PlusLiga source records to canonical models.

Teams, players, matches and venues get canonical IDs from the
:class:`~vbdata.identity.IdentityResolver` (``tm_…``, ``pl_…``); the source IDs
are kept in the crosswalk. Competition and season IDs are readable constants.
"""

from __future__ import annotations

import re
import unicodedata

from vbdata.connectors.plusliga import SOURCE_NAME
from vbdata.connectors.plusliga.schemas import (
    CareerEntry,
    MatchPage,
    PlayerMatchRow,
    PlayerSeasonPage,
)
from vbdata.identity import IdentityResolver
from vbdata.models import (
    Competition,
    Gender,
    Match,
    MatchSet,
    MatchStatus,
    PlayerMatchStats,
    Position,
)

COMPETITION = Competition(
    competition_id="plusliga", name="PlusLiga", country="POL", gender=Gender.MEN
)

# PLS position labels -> canonical positions.
POSITIONS = {
    "przyjmujący": Position.OUTSIDE_HITTER,
    "atakujący": Position.OPPOSITE,
    "rozgrywający": Position.SETTER,
    "środkowy": Position.MIDDLE_BLOCKER,
    "libero": Position.LIBERO,
}

_CAREER_TEAM = re.compile(r"/teams/id/(\d+)/tour/(\d+)")


def season_id(start_year: int) -> str:
    return f"{COMPETITION.competition_id}-{start_year}"


def position_from_label(label: str | None) -> Position | None:
    return POSITIONS.get((label or "").strip().lower())


def slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")


class PlsIds:
    """Canonical IDs for PlusLiga entities."""

    def __init__(self, resolver: IdentityResolver) -> None:
        self.resolver = resolver

    def team(self, source_id: int, label: str | None = None) -> str:
        return self.resolver.resolve("team", SOURCE_NAME, source_id, label)

    def player(self, source_id: int, label: str | None = None) -> str:
        return self.resolver.resolve("player", SOURCE_NAME, source_id, label)

    def match(self, source_id: int) -> str:
        return self.resolver.resolve("match", SOURCE_NAME, source_id)

    def venue(self, name: str) -> str:
        # PLS has no venue IDs; the slug of the venue name is the source ID.
        return self.resolver.resolve("venue", SOURCE_NAME, slug(name), name)


def match_status(page: MatchPage) -> MatchStatus:
    home, away = page.home_sets, page.away_sets
    if home is None or away is None:
        return MatchStatus.SCHEDULED
    return MatchStatus.COMPLETED if max(home, away) == 3 else MatchStatus.IN_PROGRESS


def to_match(page: MatchPage, start_year: int, ids: PlsIds) -> Match:
    if page.start_time is None:
        raise ValueError(f"match {page.match_id} has no start time")
    status = match_status(page)
    played = status is not MatchStatus.SCHEDULED
    return Match(
        match_id=ids.match(page.match_id),
        competition_id=COMPETITION.competition_id,
        season_id=season_id(start_year),
        home_team_id=ids.team(page.home_team_id, page.home_team_name),
        away_team_id=ids.team(page.away_team_id, page.away_team_name),
        match_date=page.start_time.date(),
        start_time=page.start_time,
        status=status,
        venue_id=ids.venue(page.venue.name) if page.venue else None,
        phase=page.phase,
        round=page.round,
        home_sets_won=page.home_sets if played else None,
        away_sets_won=page.away_sets if played else None,
        attendance=page.attendance,
        mvp_player_id=ids.player(page.mvp_player_id, page.mvp_name) if page.mvp_player_id else None,
    )


def to_sets(page: MatchPage, ids: PlsIds) -> list[MatchSet]:
    return [
        MatchSet(
            match_id=ids.match(page.match_id),
            set_number=row.set_number,
            home_points=row.home_points,
            away_points=row.away_points,
            duration_minutes=row.duration_minutes,
            is_golden_set=row.is_golden_set,
        )
        for row in page.sets
    ]


def career_stints(player: PlayerSeasonPage) -> list[tuple[int, CareerEntry]]:
    """Career entries for this season, with the PLS team ID from the team link."""
    stints = []
    for entry in player.career:
        found = _CAREER_TEAM.search(entry.team_url or "")
        if found and int(found.group(2)) == player.tour_id:
            stints.append((int(found.group(1)), entry))
    return stints


def player_team_for_match(
    player: PlayerSeasonPage, match: MatchPage, roster_team_ids: set[int]
) -> int | None:
    """Which of the two teams in ``match`` the player represented (PLS team ID).

    Team pages only list the *current* roster, so a player who moved mid-season
    is resolved with the dated stints in their career table. Falls back to
    roster membership.
    """
    teams = {match.home_team_id, match.away_team_id}
    stints = career_stints(player)

    if match.start_time is not None:
        day = match.start_time.date()
        covering = {
            team
            for team, entry in stints
            if team in teams
            and (entry.date_from is None or entry.date_from <= day)
            and (entry.date_to is None or day <= entry.date_to)
        }
        if len(covering) == 1:
            return covering.pop()

    candidates = teams & (roster_team_ids | {team for team, _ in stints})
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
    row: PlayerMatchRow, source_player_id: int, source_team_id: int, ids: PlsIds
) -> PlayerMatchStats:
    return PlayerMatchStats(
        match_id=ids.match(row.match_id),
        player_id=ids.player(source_player_id),
        team_id=ids.team(source_team_id),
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
