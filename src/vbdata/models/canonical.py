"""Canonical data contracts.

These models describe VBdata.io's internal, source-independent entities.
Source connectors validate raw payloads against their own *source* schemas
and then map them into these models. Downstream code (Silver, dbt, API, AI)
only ever sees canonical entities.

Conventions
-----------
* IDs are stable internal string IDs (e.g. ``"plusliga"``, ``"team_skra"``).
  Mapping from source IDs lives in crosswalk tables, not here.
* ``None`` means "not provided by the source". It is never silently
  treated as zero.
* Models are immutable (``frozen``) and reject unknown fields.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

# A volleyball match is best of five: the first team to win this many sets wins.
SETS_TO_WIN = 3

Id = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
# ISO 3166-1 alpha-3 (the convention FIVB/CEV use), e.g. "POL".
CountryCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Count = Annotated[int, Field(ge=0)]


class CanonicalModel(BaseModel):
    """Base class for all canonical entities."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)


# --------------------------------------------------------------------- enums


class Gender(StrEnum):
    MEN = "men"
    WOMEN = "women"
    MIXED = "mixed"


class MatchStatus(StrEnum):
    SCHEDULED = "scheduled"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    POSTPONED = "postponed"
    CANCELLED = "cancelled"


class Position(StrEnum):
    OUTSIDE_HITTER = "OH"
    OPPOSITE = "OPP"
    SETTER = "S"
    MIDDLE_BLOCKER = "MB"
    LIBERO = "L"


_NOT_PLAYED = frozenset({MatchStatus.SCHEDULED, MatchStatus.POSTPONED, MatchStatus.CANCELLED})


# ------------------------------------------------------------- dimensions


class Competition(CanonicalModel):
    """A competition, e.g. PlusLiga or the CEV Champions League."""

    competition_id: Id
    name: Name
    country: CountryCode | None = None  # None for international competitions
    gender: Gender | None = None


class Season(CanonicalModel):
    """One edition of a competition, e.g. PlusLiga 2025/2026."""

    season_id: Id
    competition_id: Id
    name: Name  # display name, e.g. "2025/2026"
    start_year: Annotated[int, Field(ge=1900, le=2100)]
    end_year: Annotated[int, Field(ge=1900, le=2100)]
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def _check_years_and_dates(self) -> Self:
        # League seasons span two years (2025/2026); tournaments such as the
        # Nations League fit in one calendar year.
        if self.end_year not in (self.start_year, self.start_year + 1):
            raise ValueError("end_year must equal start_year or start_year + 1")
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


class Team(CanonicalModel):
    """A canonical club or national team (sponsor names live in source mappings)."""

    team_id: Id
    name: Name
    short_name: Name | None = None
    country: CountryCode | None = None


class Venue(CanonicalModel):
    venue_id: Id
    name: Name
    city: Name | None = None
    country: CountryCode | None = None
    capacity: Annotated[int, Field(gt=0)] | None = None


class Player(CanonicalModel):
    player_id: Id
    full_name: Name
    first_name: Name | None = None
    last_name: Name | None = None
    birth_date: date | None = None
    nationality: CountryCode | None = None
    position: Position | None = None  # None until mapped with evidence
    height_cm: Annotated[int, Field(ge=120, le=250)] | None = None


# ---------------------------------------------------------------- bridges


class TeamSeason(CanonicalModel):
    """A team's participation in a season, with that season's (sponsor) name."""

    season_id: Id
    team_id: Id
    team_name: Name


class PlayerTeamSeason(CanonicalModel):
    """A player's roster membership in one team and season."""

    season_id: Id
    player_id: Id
    team_id: Id
    shirt_number: Annotated[int, Field(ge=0, le=99)] | None = None
    position: Position | None = None
    date_from: date | None = None
    date_to: date | None = None


class SourceIdMapping(CanonicalModel):
    """Crosswalk row: one source identifier -> one canonical identifier."""

    entity_type: Annotated[str, StringConstraints(pattern=r"^(team|player|match|venue)$")]
    source_name: Id
    source_id: Id
    canonical_id: Id
    source_label: Name | None = None  # e.g. the source's team name when first seen


# ------------------------------------------------------------------ facts


class Match(CanonicalModel):
    """Grain: one row per match."""

    match_id: Id
    competition_id: Id
    season_id: Id
    home_team_id: Id
    away_team_id: Id
    match_date: date
    start_time: AwareDatetime | None = None  # always timezone-aware
    status: MatchStatus
    venue_id: Id | None = None
    phase: Name | None = None  # e.g. "regular season", "play-off"
    round: Annotated[int, Field(ge=1)] | None = None
    home_sets_won: Annotated[int, Field(ge=0, le=SETS_TO_WIN)] | None = None
    away_sets_won: Annotated[int, Field(ge=0, le=SETS_TO_WIN)] | None = None
    attendance: Count | None = None
    mvp_player_id: Id | None = None

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if self.home_team_id == self.away_team_id:
            raise ValueError("home_team_id and away_team_id must differ")
        # match_date is the local date; allow one day of time zone difference.
        if self.start_time is not None and abs((self.start_time.date() - self.match_date).days) > 1:
            raise ValueError("start_time does not match match_date")

        home, away = self.home_sets_won, self.away_sets_won
        if self.status is MatchStatus.COMPLETED:
            if home is None or away is None:
                raise ValueError("a completed match must have home_sets_won and away_sets_won")
            if max(home, away) != SETS_TO_WIN or min(home, away) >= SETS_TO_WIN:
                raise ValueError(f"exactly one team must win {SETS_TO_WIN} sets")
        elif self.status in _NOT_PLAYED and (home is not None or away is not None):
            raise ValueError(f"a {self.status.value} match cannot have a set score")
        return self

    @property
    def winner_team_id(self) -> str | None:
        """Winning team, or ``None`` if the match is not completed."""
        home, away = self.home_sets_won, self.away_sets_won
        if self.status is not MatchStatus.COMPLETED or home is None or away is None:
            return None
        return self.home_team_id if home > away else self.away_team_id


class MatchSet(CanonicalModel):
    """Grain: one row per set in a match.

    A golden set (CEV cups) is a tie-break played after a two-legged tie. It is
    stored as ``set_number=6`` with ``is_golden_set=True`` and does not count
    towards ``Match.home_sets_won`` / ``away_sets_won``.
    """

    match_id: Id
    set_number: Annotated[int, Field(ge=1, le=6)]
    home_points: Count
    away_points: Count
    duration_minutes: Count | None = None
    is_golden_set: bool = False

    @model_validator(mode="after")
    def _check_set(self) -> Self:
        if (self.set_number == 6) != self.is_golden_set:
            raise ValueError("set_number 6 is reserved for (and required by) a golden set")
        if self.home_points == self.away_points:
            raise ValueError("a finished set cannot be tied")
        return self

    @property
    def home_won(self) -> bool:
        return self.home_points > self.away_points


class PlayerMatchStats(CanonicalModel):
    """Grain: one player in one match (for one team).

    Every statistic is optional: ``None`` means the source did not report it.
    """

    match_id: Id
    player_id: Id
    team_id: Id

    sets_played: Annotated[int, Field(ge=0, le=6)] | None = None
    points_total: Count | None = None

    serve_attempts: Count | None = None
    serve_errors: Count | None = None
    service_aces: Count | None = None

    reception_attempts: Count | None = None
    reception_errors: Count | None = None
    positive_receptions: Count | None = None  # includes perfect receptions
    perfect_receptions: Count | None = None

    attack_attempts: Count | None = None
    attack_errors: Count | None = None
    attack_blocked: Count | None = None
    attack_kills: Count | None = None

    block_points: Count | None = None

    @model_validator(mode="after")
    def _check_subtotals(self) -> Self:
        _require_le(self, "attack_attempts", "attack_kills", "attack_errors", "attack_blocked")
        _require_le(self, "serve_attempts", "service_aces", "serve_errors")
        _require_le(self, "reception_attempts", "positive_receptions", "reception_errors")
        _require_le(self, "positive_receptions", "perfect_receptions")
        return self

    # Canonical metric definitions (see docs/metrics). Return None when the
    # metric cannot be computed instead of pretending it is zero.

    @property
    def attack_efficiency(self) -> float | None:
        """(kills - errors - blocked) / attempts."""
        if not self.attack_attempts or None in (
            self.attack_kills,
            self.attack_errors,
            self.attack_blocked,
        ):
            return None
        assert self.attack_kills is not None
        assert self.attack_errors is not None
        assert self.attack_blocked is not None
        return (self.attack_kills - self.attack_errors - self.attack_blocked) / self.attack_attempts

    @property
    def positive_reception_pct(self) -> float | None:
        """positive_receptions / reception_attempts."""
        if not self.reception_attempts or self.positive_receptions is None:
            return None
        return self.positive_receptions / self.reception_attempts


def _require_le(model: BaseModel, total_field: str, *part_fields: str) -> None:
    """Raise if the sum of known parts exceeds a known total."""
    total = getattr(model, total_field)
    if total is None:
        return
    parts = [getattr(model, f) for f in part_fields]
    known = sum(p for p in parts if p is not None)
    if known > total:
        raise ValueError(f"{' + '.join(part_fields)} ({known}) exceeds {total_field} ({total})")
