"""Leagues on the PLS platform, URL builders and season -> ``tourId`` mappings.

PLS S.A. runs several league sites on the same software (identical page
structure), each with its own ID space for teams, players and matches:

* PlusLiga: ``plusliga.pl`` permanently redirects to ``tauronliga.pl``; we
  request the final URLs directly to avoid an extra redirect per page.
* TAURON 1. Liga (men's second tier): ``tauron1liga.pl``.
* TAURON Liga Kobiet (women's top tier): ``tauronligakobiet.pl``.

Each league is a separate *source* (its own Bronze tables and canonical-ID
namespace). Clubs and players that move between leagues are merged in dbt
(identity resolution, ADR-010).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlparse

BASE_URL = "https://www.tauronliga.pl"

# Season start year -> PLS tourId. Taken from the season selector on the
# schedule page (2026-12-03). IDs are not consecutive because other
# competitions share the sequence.
SEASON_TOUR_IDS: dict[int, int] = {
    2000: 1, 2001: 2, 2002: 3, 2003: 4, 2004: 5, 2005: 6, 2006: 7, 2007: 8,
    2008: 9, 2009: 11, 2010: 13, 2011: 15, 2012: 17, 2013: 19, 2014: 21,
    2015: 23, 2016: 25, 2017: 27, 2018: 29, 2019: 32, 2020: 35, 2021: 38,
    2022: 41, 2023: 44, 2024: 47, 2025: 52, 2026: 53,
}  # fmt: skip


# TAURON 1. Liga, from its season selector (2026-12-10). Same tourId sequence.
TAURON1LIGA_SEASON_TOUR_IDS: dict[int, int] = {
    2018: 31, 2019: 34, 2020: 37, 2021: 40, 2022: 43, 2023: 46, 2024: 49,
    2025: 51, 2026: 55,
}  # fmt: skip


# TAURON Liga Kobiet (women's top tier), from its season selector (2026-12-10).
TAURONLIGAKOBIET_SEASON_TOUR_IDS: dict[int, int] = {
    2008: 10, 2009: 12, 2010: 14, 2011: 16, 2012: 18, 2013: 20, 2014: 22,
    2015: 24, 2016: 26, 2017: 28, 2018: 30, 2019: 33, 2020: 36, 2021: 39,
    2022: 42, 2023: 45, 2024: 48, 2025: 50, 2026: 54,
}  # fmt: skip


@dataclass(frozen=True)
class League:
    """A league site on the PLS platform."""

    key: str  # source name, Bronze table and Dagster asset prefix
    name: str
    base_url: str
    season_tour_ids: Mapping[int, int]
    gender: str = "men"  # identity is only matched within one gender

    @property
    def hosts(self) -> frozenset[str]:
        """Hostnames used in links to this site (with and without www)."""
        host = urlparse(self.base_url).hostname or ""
        return frozenset({host, host.removeprefix("www.")})

    def season(self, start_year: int) -> SeasonRef:
        return SeasonRef.from_start_year(start_year, self)


PLUSLIGA = League("plusliga", "PlusLiga", BASE_URL, SEASON_TOUR_IDS)
TAURON1LIGA = League(
    "tauron1liga", "TAURON 1. Liga", "https://www.tauron1liga.pl", TAURON1LIGA_SEASON_TOUR_IDS
)
TAURONLIGAKOBIET = League(
    "tauronligakobiet",
    "TAURON Liga Kobiet",
    "https://www.tauronligakobiet.pl",
    TAURONLIGAKOBIET_SEASON_TOUR_IDS,
    gender="women",
)
LEAGUES: dict[str, League] = {
    league.key: league for league in (PLUSLIGA, TAURON1LIGA, TAURONLIGAKOBIET)
}


@dataclass(frozen=True)
class SeasonRef:
    start_year: int
    tour_id: int

    @property
    def label(self) -> str:
        return f"{self.start_year}/{self.start_year + 1}"

    @classmethod
    def from_start_year(cls, start_year: int, league: League | None = None) -> SeasonRef:
        league = league or PLUSLIGA
        try:
            return cls(start_year=start_year, tour_id=league.season_tour_ids[start_year])
        except KeyError:
            ids = league.season_tour_ids
            known = f"{min(ids)}-{max(ids)}"
            raise ValueError(
                f"unknown {league.name} season {start_year} (known: {known})"
            ) from None


def schedule_url(tour_id: int, base_url: str = BASE_URL) -> str:
    return f"{base_url}/games/tour/{tour_id}/nocookies/1.html"


def match_url(match_id: int, base_url: str = BASE_URL) -> str:
    return f"{base_url}/games/action/show/id/{match_id}/nocookies/1.html"


def team_season_url(tour_id: int, team_id: int, base_url: str = BASE_URL) -> str:
    return f"{base_url}/teams/tour/{tour_id}/id/{team_id}/nocookies/1.html"


def player_season_url(tour_id: int, player_id: int, base_url: str = BASE_URL) -> str:
    return f"{base_url}/players/id/{player_id}/tour/{tour_id}/nocookies/1.html"
