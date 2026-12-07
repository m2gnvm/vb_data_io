"""URL builders and the season -> ``tourId`` mapping.

``plusliga.pl`` permanently redirects to ``tauronliga.pl``; we request the
final URLs directly to avoid an extra redirect per page.
"""

from __future__ import annotations

from dataclasses import dataclass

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


@dataclass(frozen=True)
class SeasonRef:
    start_year: int
    tour_id: int

    @property
    def label(self) -> str:
        return f"{self.start_year}/{self.start_year + 1}"

    @classmethod
    def from_start_year(cls, start_year: int) -> SeasonRef:
        try:
            return cls(start_year=start_year, tour_id=SEASON_TOUR_IDS[start_year])
        except KeyError:
            known = f"{min(SEASON_TOUR_IDS)}-{max(SEASON_TOUR_IDS)}"
            raise ValueError(f"unknown PlusLiga season {start_year} (known: {known})") from None


def schedule_url(tour_id: int) -> str:
    return f"{BASE_URL}/games/tour/{tour_id}/nocookies/1.html"


def match_url(match_id: int) -> str:
    return f"{BASE_URL}/games/action/show/id/{match_id}/nocookies/1.html"


def team_season_url(tour_id: int, team_id: int) -> str:
    return f"{BASE_URL}/teams/tour/{tour_id}/id/{team_id}/nocookies/1.html"


def player_season_url(tour_id: int, player_id: int) -> str:
    return f"{BASE_URL}/players/id/{player_id}/tour/{tour_id}/nocookies/1.html"
