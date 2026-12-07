"""Validate a season and reconcile player stats with scores.

Builds the season's canonical records (exactly what Silver would receive) and
checks them. Reconciliation, per completed match and team::

    team points  =  its players' points  +  opponent serve errors
                 +  opponent attack errors  +  other opponent errors

"Other errors" (net touches, four hits, rotation faults, ...) are not in the
per-player stats, so ``unexplained = team points - explained`` must be
**>= 0** and is normally small. A negative value means wrong data; a large
value usually means a player is missing from the rosters.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from dataclasses import dataclass, field

from vbdata.connectors.plusliga.silver import SeasonBuild, build_season
from vbdata.connectors.plusliga.urls import SeasonRef
from vbdata.identity import IdentityResolver
from vbdata.ingestion.bronze import BronzeStore

# Above this many unexplained points per team and match, flag a warning.
UNEXPLAINED_WARN_THRESHOLD = 15
# PLS's own data is occasionally off by a point (e.g. 2024/25 match 1103826:
# 76 explained vs 75 scored). Small negative gaps are warnings, not errors.
SOURCE_TOLERANCE = 2


@dataclass
class TeamReconciliation:
    match_id: str
    source_match_id: int
    team_id: str
    team_points: int
    player_points: int
    opponent_errors: int

    @property
    def unexplained(self) -> int:
        return self.team_points - self.player_points - self.opponent_errors


@dataclass
class SeasonReport:
    season: str
    build: SeasonBuild
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    reconciliation: list[TeamReconciliation] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def summary_lines(self) -> list[str]:
        b = self.build
        completed = sum(1 for m in b.rows("matches") if m["status"] == "completed")
        lines = [
            f"Season {self.season}",
            f"  matches: {b.count('matches')} ({completed} completed), "
            f"sets: {b.count('match_sets')}",
            f"  teams: {b.count('team_seasons')}, players: {b.count('players')}, "
            f"roster rows: {b.count('player_team_seasons')}",
            f"  player-match stats: {b.count('player_match_stats')}",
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


def reconcile(build: SeasonBuild) -> list[TeamReconciliation]:
    points: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    matches = {m["match_id"]: m for m in build.rows("matches") if m["status"] == "completed"}
    for s in build.rows("match_sets"):
        match = matches.get(s["match_id"])
        if match is not None:
            points[s["match_id"]][match["home_team_id"]] += s["home_points"]
            points[s["match_id"]][match["away_team_id"]] += s["away_points"]

    player_points: dict[tuple[str, str], int] = defaultdict(int)
    errors: dict[tuple[str, str], int] = defaultdict(int)
    has_stats: set[str] = set()
    for r in build.rows("player_match_stats"):
        key = (r["match_id"], r["team_id"])
        has_stats.add(r["match_id"])
        player_points[key] += r["points_total"] or 0
        errors[key] += (r["serve_errors"] or 0) + (r["attack_errors"] or 0)

    result = []
    for match_id, match in matches.items():
        if match_id not in has_stats:
            continue
        for team, opponent in (
            (match["home_team_id"], match["away_team_id"]),
            (match["away_team_id"], match["home_team_id"]),
        ):
            result.append(
                TeamReconciliation(
                    match_id=match_id,
                    source_match_id=build.match_source_ids[match_id],
                    team_id=team,
                    team_points=points[match_id][team],
                    player_points=player_points[(match_id, team)],
                    opponent_errors=errors[(match_id, opponent)],
                )
            )
    return result


def validate_season(store: BronzeStore, season: SeasonRef) -> SeasonReport:
    build = build_season(store, season, IdentityResolver())
    report = SeasonReport(
        season=season.label, build=build, errors=list(build.errors), warnings=list(build.warnings)
    )
    with_stats = {r["match_id"] for r in build.rows("player_match_stats")}
    for m in build.rows("matches"):
        if m["status"] == "completed" and m["match_id"] not in with_stats:
            report.warnings.append(f"match {m['source_record_id']}: completed but no player stats")

    report.reconciliation = reconcile(build)
    for rec in report.reconciliation:
        where = f"match {rec.source_match_id} team {rec.team_id}"
        if -SOURCE_TOLERANCE <= rec.unexplained < 0:
            report.warnings.append(
                f"{where}: player points + opponent errors exceed team points by "
                f"{-rec.unexplained} (within source tolerance)"
            )
        elif rec.unexplained < 0:
            report.errors.append(
                f"{where}: player points + opponent errors exceed team points by {-rec.unexplained}"
            )
        elif rec.unexplained > UNEXPLAINED_WARN_THRESHOLD:
            report.warnings.append(f"{where}: {rec.unexplained} unexplained points")
    return report
