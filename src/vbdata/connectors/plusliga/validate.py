"""Validate an ingested season from Bronze and reconcile player stats with scores.

Reconciliation (per completed match, per team)::

    team points  =  its players' points  +  opponent serve errors
                 +  opponent attack errors  +  other opponent errors

"Other errors" (net touches, four hits, rotation faults, ...) are not in the
per-player stats, so ``unexplained = team points - explained`` must be
**>= 0** and is normally small. A negative value means double-counted or wrong
data; a large value usually means a player is missing from the rosters.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass, field

from pydantic import ValidationError

from vbdata.connectors.plusliga import SOURCE_NAME, normalize
from vbdata.connectors.plusliga.parsers import (
    ParseError,
    parse_match,
    parse_player_season,
    parse_schedule,
    parse_team_season,
)
from vbdata.connectors.plusliga.schemas import MatchPage, PlayerMatchRow
from vbdata.connectors.plusliga.urls import SeasonRef
from vbdata.ingestion.bronze import BronzeStore
from vbdata.models import MatchStatus

# Above this many unexplained points per team and match, flag a warning.
UNEXPLAINED_WARN_THRESHOLD = 15
# PLS's own data is occasionally off by a point (e.g. 2024/25 match 1103826:
# 76 explained vs 75 scored). Small negative gaps are warnings, not errors.
SOURCE_TOLERANCE = 2


@dataclass
class TeamReconciliation:
    match_id: int
    team_id: int
    team_points: int
    player_points: int
    opponent_errors: int

    @property
    def unexplained(self) -> int:
        return self.team_points - self.player_points - self.opponent_errors


@dataclass
class SeasonReport:
    season: str
    matches_in_schedule: int = 0
    matches_completed: int = 0
    matches_with_page: int = 0
    players: int = 0
    player_match_rows: int = 0
    canonical_matches: int = 0
    canonical_sets: int = 0
    canonical_player_stats: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    reconciliation: list[TeamReconciliation] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary_lines(self) -> list[str]:
        lines = [
            f"Season {self.season}",
            f"  schedule: {self.matches_in_schedule} matches, {self.matches_completed} completed",
            f"  match pages: {self.matches_with_page}",
            f"  players: {self.players}, per-match rows: {self.player_match_rows}",
            f"  canonical: {self.canonical_matches} matches, {self.canonical_sets} sets, "
            f"{self.canonical_player_stats} player-match stats",
        ]
        if self.reconciliation:
            values = [r.unexplained for r in self.reconciliation]
            lines.append(
                f"  reconciliation: {len(values)} team-matches, unexplained points "
                f"min={min(values)} median={statistics.median(values)} max={max(values)}"
            )
        lines.append(f"  errors: {len(self.errors)}, warnings: {len(self.warnings)}")
        lines += [f"  ERROR {e}" for e in self.errors[:50]]
        lines += [f"  WARN  {w}" for w in self.warnings[:50]]
        return lines


def validate_season(store: BronzeStore, season: SeasonRef) -> SeasonReport:
    report = SeasonReport(season=season.label)
    tour = season.tour_id

    schedule_snap = store.latest(SOURCE_NAME, "schedule", str(tour))
    if schedule_snap is None:
        report.errors.append("no schedule snapshot; run ingestion first")
        return report
    schedule = parse_schedule(schedule_snap.read_bytes(), tour)
    report.matches_in_schedule = len(schedule.entries)

    # ---- matches
    pages: dict[int, MatchPage] = {}
    for entry in schedule.entries:
        snap = store.latest(SOURCE_NAME, "match", str(entry.match_id))
        if snap is None:
            if entry.team_a_sets is not None:
                report.errors.append(f"match {entry.match_id}: completed but no match page")
            continue
        try:
            page = parse_match(snap.read_bytes(), entry.match_id)
        except ParseError as exc:
            report.errors.append(f"match {entry.match_id}: {exc}")
            continue
        pages[entry.match_id] = page
        if (page.home_team_id, page.away_team_id) != entry.team_ids:
            report.warnings.append(
                f"match {entry.match_id}: schedule teams {entry.team_ids} != match page "
                f"({page.home_team_id}, {page.away_team_id})"
            )
        try:
            match = normalize.to_match(page, season.start_year)
            sets = normalize.to_sets(page)
        except (ValidationError, ValueError) as exc:
            report.errors.append(f"match {entry.match_id}: invalid canonical record: {exc}")
            continue
        report.canonical_matches += 1
        report.canonical_sets += len(sets)
        if match.status is MatchStatus.COMPLETED:
            report.matches_completed += 1
            won = sum(1 for s in sets if not s.is_golden_set)
            if won != (page.home_sets or 0) + (page.away_sets or 0):
                report.errors.append(f"match {entry.match_id}: set rows do not match set score")
    report.matches_with_page = len(pages)

    # ---- team memberships (a player can move teams mid-season)
    teams_of_player: dict[int, set[int]] = defaultdict(set)
    for snap in store.iter_latest(SOURCE_NAME, "team_season"):
        if not snap.meta.source_record_id.startswith(f"{tour}-"):
            continue
        team_id = int(snap.meta.source_record_id.split("-")[1])
        team = parse_team_season(snap.read_bytes(), tour, team_id)
        for entry_ in team.roster:
            teams_of_player[entry_.player_id].add(team_id)

    # ---- player stats
    rows_by_match: dict[int, list[tuple[int, PlayerMatchRow]]] = defaultdict(list)
    seen: set[tuple[int, int]] = set()
    for snap in store.iter_latest(SOURCE_NAME, "player_season"):
        if not snap.meta.source_record_id.startswith(f"{tour}-"):
            continue
        pid = int(snap.meta.source_record_id.split("-")[1])
        try:
            player = parse_player_season(snap.read_bytes(), tour, pid)
        except ParseError as exc:
            report.errors.append(f"player {pid}: {exc}")
            continue
        report.players += 1
        for row in player.matches:
            report.player_match_rows += 1
            if (row.match_id, pid) in seen:
                report.errors.append(f"duplicate stats row: match {row.match_id}, player {pid}")
                continue
            seen.add((row.match_id, pid))
            match_page = pages.get(row.match_id)
            if match_page is None:
                report.warnings.append(f"player {pid}: stats for unknown match {row.match_id}")
                continue
            player_team = normalize.player_team_for_match(player, match_page, teams_of_player[pid])
            if player_team is None:
                report.errors.append(
                    f"player {pid} in match {row.match_id}: cannot determine team "
                    f"(rosters: {sorted(teams_of_player[pid])})"
                )
                continue
            try:
                normalize.to_player_match_stats(row, pid, player_team)
            except ValidationError as exc:
                report.errors.append(f"player {pid} match {row.match_id}: {exc}")
                continue
            report.canonical_player_stats += 1
            rows_by_match[row.match_id].append((player_team, row))

    # ---- reconciliation
    for mid, page in pages.items():
        if normalize.match_status(page) is not MatchStatus.COMPLETED:
            continue
        rows = rows_by_match.get(mid)
        if not rows:
            report.warnings.append(f"match {mid}: completed but no player stats")
            continue
        points = {
            page.home_team_id: sum(s.home_points for s in page.sets),
            page.away_team_id: sum(s.away_points for s in page.sets),
        }
        for team_id, opponent_id in (
            (page.home_team_id, page.away_team_id),
            (page.away_team_id, page.home_team_id),
        ):
            rec = TeamReconciliation(
                match_id=mid,
                team_id=team_id,
                team_points=points[team_id],
                player_points=sum(r.points_total for t, r in rows if t == team_id),
                opponent_errors=sum(
                    r.serve_errors + r.attack_errors for t, r in rows if t == opponent_id
                ),
            )
            report.reconciliation.append(rec)
            if -SOURCE_TOLERANCE <= rec.unexplained < 0:
                report.warnings.append(
                    f"match {mid} team {team_id}: player points + opponent errors exceed "
                    f"team points by {-rec.unexplained} (within source tolerance)"
                )
            elif rec.unexplained < 0:
                report.errors.append(
                    f"match {mid} team {team_id}: player points + opponent errors exceed "
                    f"team points by {-rec.unexplained}"
                )
            elif rec.unexplained > UNEXPLAINED_WARN_THRESHOLD:
                report.warnings.append(
                    f"match {mid} team {team_id}: {rec.unexplained} unexplained points "
                    "(missing player?)"
                )
    return report
