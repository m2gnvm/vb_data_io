"""Source schemas: what PlusLiga pages contain, close to the source's own terms.

These are *not* canonical models. They keep PLS's IDs, names and provider
percentages. Mapping to canonical entities happens in dbt Silver (ADR-005).
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

# Bump when a parser change alters the parsed output (affects fingerprints).
SCHEMA_VERSION = "plusliga.v2"  # v2: schedule entries may have no confirmed hour

Count = Annotated[int, Field(ge=0)]


class SourceModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ------------------------------------------------------------- schedule


class ScheduleEntry(SourceModel):
    match_id: int
    phase_code: str  # CSS filter code, e.g. "RS" (regular season), "PO" (play-off)
    phase_label: str  # e.g. "Faza Zasadnicza"
    match_date: date
    # None until PLS confirms the hour (in the TV schedule, ~2 weeks ahead).
    start_time: AwareDatetime | None
    team_ids: tuple[int, int]  # from data-team; order not guaranteed, use match page
    team_a_name: str
    team_b_name: str
    team_a_sets: int | None  # None when not played
    team_b_sets: int | None

    @property
    def earliest_start(self) -> datetime:
        """Start time, or midnight (Warsaw) of the match day if the hour is unknown."""
        if self.start_time is not None:
            return self.start_time
        return datetime.combine(self.match_date, time(0), tzinfo=ZoneInfo("Europe/Warsaw"))


class SchedulePage(SourceModel):
    tour_id: int
    entries: list[ScheduleEntry]


# ----------------------------------------------------------------- match


class SetRow(SourceModel):
    set_number: int  # 1-5; golden set stored as 6
    is_golden_set: bool
    duration_minutes: Count | None
    home_points: Count
    away_points: Count


class VenueInfo(SourceModel):
    name: str
    address: str | None
    city: str | None
    capacity: Count | None


class MatchPage(SourceModel):
    match_id: int
    home_team_id: int
    home_team_name: str
    away_team_id: int
    away_team_name: str
    start_time: AwareDatetime | None
    home_sets: int | None
    away_sets: int | None
    sets: list[SetRow]
    phase: str | None
    round: int | None  # "Termin"
    match_number: str | None
    mvp_player_id: int | None
    mvp_name: str | None
    attendance: Count | None
    referees: list[str]
    venue: VenueInfo | None


# ------------------------------------------------------------------ team


class RosterEntry(SourceModel):
    player_id: int
    name: str | None
    shirt_number: int | None
    position_label: str | None  # e.g. "Atakujący"


class TeamSeasonPage(SourceModel):
    tour_id: int
    team_id: int
    team_name: str
    roster: list[RosterEntry]


# ---------------------------------------------------------------- player


class CareerEntry(SourceModel):
    date_from: date | None
    date_to: date | None
    position_label: str | None
    shirt_number: int | None
    team_name: str
    team_url: str | None


class PlayerMatchRow(SourceModel):
    """One row of the per-match table on a player season page."""

    match_id: int
    sets_played: Count
    points_total: Count
    break_points: Count
    points_balance: int  # "Bilans" (+/-), can be negative
    serve_total: Count
    serve_errors: Count
    serve_aces: Count
    serve_eff_pct: float | None
    reception_total: Count
    reception_errors: Count
    reception_positive_pct: float | None
    reception_perfect_pct: float | None
    attack_total: Count
    attack_errors: Count
    attack_blocked: Count
    attack_kills: Count
    attack_kill_pct: float | None
    attack_eff_pct: float | None
    block_points: Count
    block_touches: Count  # "Wyblok"
    digs: Count  # "Obrona"
    assists: Count  # "Asysta"


class PlayerSeasonPage(SourceModel):
    tour_id: int
    player_id: int
    full_name: str
    current_team_name: str | None
    birth_date: date | None
    height_cm: int | None
    weight_kg: int | None
    spike_reach_cm: int | None
    position_label: str | None
    career: list[CareerEntry]
    matches: list[PlayerMatchRow]
