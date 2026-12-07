"""Build canonical Silver rows for one PlusLiga season from Bronze.

Reads the latest Bronze snapshot of every page of the season, parses it,
maps it to canonical models (validated by Pydantic) and returns rows per
Silver table, each with lineage (source record and ingestion run).

Invalid records are left out and reported in ``errors``; valid ones are
kept, so one bad page does not block a whole season.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pydantic import BaseModel, ValidationError

from vbdata.connectors.plusliga import SOURCE_NAME, normalize
from vbdata.connectors.plusliga.parsers import (
    ParseError,
    parse_match,
    parse_player_season,
    parse_schedule,
    parse_team_season,
)
from vbdata.connectors.plusliga.schemas import MatchPage, PlayerSeasonPage
from vbdata.connectors.plusliga.urls import SeasonRef
from vbdata.identity import IdentityResolver
from vbdata.ingestion.bronze import BronzeStore, Snapshot
from vbdata.models import (
    MatchStatus,
    Player,
    PlayerTeamSeason,
    Season,
    Team,
    TeamSeason,
    Venue,
)

Row = dict[str, Any]

# Natural keys, used to de-duplicate rows within one build (last one wins).
KEYS: dict[str, tuple[str, ...]] = {
    "competitions": ("competition_id",),
    "seasons": ("season_id",),
    "teams": ("team_id",),
    "team_seasons": ("season_id", "team_id"),
    "venues": ("venue_id",),
    "players": ("player_id",),
    "player_team_seasons": ("season_id", "player_id", "team_id"),
    "matches": ("match_id",),
    "match_sets": ("match_id", "set_number"),
    "player_match_stats": ("match_id", "player_id"),
}


@dataclass
class SeasonBuild:
    season: SeasonRef
    tables: dict[str, dict[tuple[Any, ...], Row]] = field(default_factory=lambda: defaultdict(dict))
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    match_source_ids: dict[str, int] = field(default_factory=dict)  # canonical -> PLS id

    def add(self, table: str, model: BaseModel, lineage: Row | None = None) -> None:
        row = {**model.model_dump(), **(lineage or {"source_name": SOURCE_NAME})}
        key = tuple(row[k] for k in KEYS[table])
        self.tables[table][key] = row

    def rows(self, table: str) -> list[Row]:
        return list(self.tables.get(table, {}).values())

    def count(self, table: str) -> int:
        return len(self.tables.get(table, {}))


def _lineage(snapshot: Snapshot) -> Row:
    return {
        "source_name": SOURCE_NAME,
        "source_record_id": snapshot.meta.source_record_id,
        "ingestion_run_id": snapshot.meta.ingestion_run_id,
    }


def _in_range(value: int | None, low: int, high: int) -> int | None:
    return value if value is not None and low <= value <= high else None


def build_season(store: BronzeStore, season: SeasonRef, resolver: IdentityResolver) -> SeasonBuild:
    build = SeasonBuild(season=season)
    ids = normalize.PlsIds(resolver)
    tour = season.tour_id
    sid = normalize.season_id(season.start_year)
    build.add("competitions", normalize.COMPETITION)

    schedule_snap = store.latest(SOURCE_NAME, "schedule", str(tour))
    if schedule_snap is None:
        build.errors.append(f"{season.label}: no schedule in Bronze; run ingestion first")
        return build
    schedule = parse_schedule(schedule_snap.read_bytes(), tour)

    # ---------------------------------------------------------- matches
    pages: dict[int, MatchPage] = {}
    match_dates: list[date] = []
    for entry in schedule.entries:
        snap = store.latest(SOURCE_NAME, "match", str(entry.match_id))
        if snap is None:
            if entry.team_a_sets is not None:
                build.errors.append(f"match {entry.match_id}: completed but not in Bronze")
            continue
        try:
            page = parse_match(snap.read_bytes(), entry.match_id)
            match = normalize.to_match(page, season.start_year, ids)
            sets = normalize.to_sets(page, ids)
        except (ParseError, ValidationError, ValueError) as exc:
            build.errors.append(f"match {entry.match_id}: {exc}")
            continue
        if (page.home_team_id, page.away_team_id) != entry.team_ids:
            build.warnings.append(f"match {entry.match_id}: schedule and match page teams differ")
        if match.status is MatchStatus.COMPLETED:
            regular = sum(1 for s in sets if not s.is_golden_set)
            if regular != (match.home_sets_won or 0) + (match.away_sets_won or 0):
                build.errors.append(f"match {entry.match_id}: set rows do not match set score")
                continue
        pages[entry.match_id] = page
        build.match_source_ids[match.match_id] = entry.match_id
        match_dates.append(match.match_date)
        lineage = _lineage(snap)
        build.add("matches", match, lineage)
        for s in sets:
            build.add("match_sets", s, lineage)
        if page.venue is not None:
            try:
                venue = Venue(
                    venue_id=ids.venue(page.venue.name),
                    name=page.venue.name,
                    city=page.venue.city,
                    country="POL",
                    capacity=page.venue.capacity or None,
                )
                build.add("venues", venue)
            except ValidationError as exc:
                build.warnings.append(f"match {entry.match_id}: venue skipped: {exc}")

    if match_dates:
        build.add(
            "seasons",
            Season(
                season_id=sid,
                competition_id=normalize.COMPETITION.competition_id,
                name=season.label,
                start_year=season.start_year,
                end_year=season.start_year + 1,
                start_date=min(match_dates),
                end_date=max(match_dates),
            ),
        )

    # ------------------------------------------------------------ teams
    teams_of_player: dict[int, set[int]] = defaultdict(set)
    roster_info: dict[tuple[int, int], tuple[int | None, str | None]] = {}
    team_ids = sorted({tid for e in schedule.entries for tid in e.team_ids})
    for team_source_id in team_ids:
        snap = store.latest(SOURCE_NAME, "team_season", f"{tour}-{team_source_id}")
        if snap is None:
            build.warnings.append(f"team {team_source_id}: no team page in Bronze")
            continue
        try:
            team_page = parse_team_season(snap.read_bytes(), tour, team_source_id)
        except ParseError as exc:
            build.errors.append(f"team {team_source_id}: {exc}")
            continue
        team_id = ids.team(team_source_id, team_page.team_name)
        build.add("teams", Team(team_id=team_id, name=team_page.team_name, country="POL"))
        build.add(
            "team_seasons",
            TeamSeason(season_id=sid, team_id=team_id, team_name=team_page.team_name),
            _lineage(snap),
        )
        for entry_ in team_page.roster:
            teams_of_player[entry_.player_id].add(team_source_id)
            roster_info[(entry_.player_id, team_source_id)] = (
                entry_.shirt_number,
                entry_.position_label,
            )

    # ---------------------------------------------------------- players
    for snap in store.iter_latest(SOURCE_NAME, "player_season"):
        record_id = snap.meta.source_record_id
        if not record_id.startswith(f"{tour}-"):
            continue
        player_source_id = int(record_id.split("-", 1)[1])
        try:
            player = parse_player_season(snap.read_bytes(), tour, player_source_id)
        except ParseError as exc:
            build.errors.append(f"player {player_source_id}: {exc}")
            continue
        lineage = _lineage(snap)
        player_id = ids.player(player_source_id, player.full_name)
        try:
            build.add(
                "players",
                Player(
                    player_id=player_id,
                    full_name=player.full_name,
                    birth_date=player.birth_date,
                    position=normalize.position_from_label(player.position_label),
                    height_cm=_in_range(player.height_cm, 120, 250),
                ),
                lineage,
            )
        except ValidationError as exc:
            build.errors.append(f"player {player_source_id}: {exc}")
            continue
        _add_player_team_seasons(build, ids, sid, player, teams_of_player, roster_info, lineage)
        _add_player_stats(build, ids, player, pages, teams_of_player, lineage)

    return build


def _add_player_team_seasons(
    build: SeasonBuild,
    ids: normalize.PlsIds,
    sid: str,
    player: PlayerSeasonPage,
    teams_of_player: dict[int, set[int]],
    roster_info: dict[tuple[int, int], tuple[int | None, str | None]],
    lineage: Row,
) -> None:
    by_team: dict[int, list[Any]] = defaultdict(list)
    for team_source_id, entry in normalize.career_stints(player):
        by_team[team_source_id].append(entry)
    for team_source_id in teams_of_player[player.player_id] - by_team.keys():
        by_team[team_source_id] = []  # on the roster but no career stint

    for team_source_id, stints in by_team.items():
        number, label = roster_info.get((player.player_id, team_source_id), (None, None))
        if stints:
            latest = max(stints, key=lambda e: e.date_from or date.min)
            number = latest.shirt_number if latest.shirt_number is not None else number
            label = latest.position_label or label
        starts = [e.date_from for e in stints if e.date_from]
        ends = [e.date_to for e in stints if e.date_to]
        try:
            build.add(
                "player_team_seasons",
                PlayerTeamSeason(
                    season_id=sid,
                    player_id=ids.player(player.player_id),
                    team_id=ids.team(team_source_id),
                    shirt_number=_in_range(number, 0, 99),
                    position=normalize.position_from_label(label),
                    date_from=min(starts) if starts else None,
                    date_to=max(ends) if ends else None,
                ),
                lineage,
            )
        except ValidationError as exc:
            build.warnings.append(f"player {player.player_id} team {team_source_id}: {exc}")


def _add_player_stats(
    build: SeasonBuild,
    ids: normalize.PlsIds,
    player: PlayerSeasonPage,
    pages: dict[int, MatchPage],
    teams_of_player: dict[int, set[int]],
    lineage: Row,
) -> None:
    for row in player.matches:
        page = pages.get(row.match_id)
        if page is None:
            build.warnings.append(f"player {player.player_id}: unknown match {row.match_id}")
            continue
        team_source_id = normalize.player_team_for_match(
            player, page, teams_of_player[player.player_id]
        )
        if team_source_id is None:
            build.errors.append(
                f"player {player.player_id} in match {row.match_id}: cannot determine team"
            )
            continue
        try:
            stats = normalize.to_player_match_stats(row, player.player_id, team_source_id, ids)
        except ValidationError as exc:
            build.errors.append(f"player {player.player_id} match {row.match_id}: {exc}")
            continue
        key = (stats.match_id, stats.player_id)
        if key in build.tables["player_match_stats"]:
            build.errors.append(f"duplicate stats: match {row.match_id}, player {player.player_id}")
            continue
        build.add("player_match_stats", stats, lineage)
