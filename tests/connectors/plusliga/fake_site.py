"""Fake PLS websites for offline tests (synthetic pages, see pages.py).

FakeSite serves PlusLiga 2024/25 (www.tauronliga.pl, tour 47) and a small
TAURON 1. Liga 2024/25 (www.tauron1liga.pl, tour 49) from one handler. On the
1. Liga site, player 602 "P102" is the same person as PlusLiga player 102
(same name and birth date, different site ID), and "Alpha Juniors" shares a
distinctive name word with PlusLiga's "Team Alpha" (a merge candidate only).

A tiny TAURON Liga Kobiet 2024/25 (tour 48) sets a trap: player 801 "P101" has
the same name and birth date as men's PlusLiga player 101, and "Alpha Ladies"
shares "alpha" with "Team Alpha". Neither may be matched across genders.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime

import httpx

from tests.connectors.plusliga import pages
from vbdata.connectors.plusliga import urls

SEASON = urls.SeasonRef.from_start_year(2024)  # tourId 47
TOUR = SEASON.tour_id
T1 = urls.TAURON1LIGA
T1_SEASON = T1.season(2024)  # tourId 49
T1_TOUR = T1_SEASON.tour_id
GAMMA = (30, "Alpha Juniors")
DELTA = (40, "Delta Club")
W = urls.TAURONLIGAKOBIET
W_SEASON = W.season(2024)  # tourId 48
W_TOUR = W_SEASON.tour_id
LADIES_A = (50, "Alpha Ladies")
LADIES_O = (60, "Omega Ladies")
ALPHA = (10, "Team Alpha")
BETA = (20, "Team Beta")
AFTER_SEASON = datetime(2025, 6, 1, tzinfo=UTC)


class FakeSite:
    """Serves synthetic pages; tracks requests; can fail selected URLs."""

    def __init__(self) -> None:
        self.widget_game = 9000
        self.failing: set[str] = set()  # answered 403: a real failure
        self.missing: set[str] = set()  # answered 404: the source has no such page
        self.requests: Counter[str] = Counter()
        # points per (match, player): Alpha wins both matches.
        # Player 301 moves from Beta to Alpha on 16 Sep: he plays match 1001
        # (13 Sep) for Beta and match 1002 (20 Sep) for Alpha, but the team
        # pages only list him on Alpha's (current) roster.
        self.points = {
            (1001, 101): 40, (1001, 102): 20, (1001, 201): 30, (1001, 202): 15,
            (1001, 301): 5,
            (1002, 101): 35, (1002, 102): 25, (1002, 201): 25, (1002, 202): 20,
            (1002, 301): 5,
        }  # fmt: skip
        self.heights = {101: 198, 102: 190, 201: 201, 202: 185, 301: 194}

    def pages(self) -> dict[str, str]:
        schedule = pages.schedule_page(
            [
                pages.Game(1001, ALPHA, BETA, when="13.09.2024, 20:30"),
                pages.Game(1002, BETA, ALPHA, when="20.09.2024, 18:00", sets=(0, 3)),
                pages.Game(1003, ALPHA, BETA, when="01.01.2030, 18:00", sets=None),
            ],
            widget_games=[pages.Game(self.widget_game, ALPHA, BETA)],
        )
        site = {
            urls.schedule_url(TOUR): schedule,
            urls.match_url(1001): pages.match_page(pages.MatchInfo(1001, ALPHA, BETA)),
            urls.match_url(1002): pages.match_page(
                pages.MatchInfo(1002, BETA, ALPHA, when="20.09.2024, 18:00", sets=[(20, 25)] * 3)
            ),
            urls.team_season_url(TOUR, 10): pages.team_page(
                TOUR,
                "Team Alpha",
                [
                    (101, "Jan Alfa", 7, "Przyjmujący"),
                    (102, "Ola Alfa", 2, "S"),
                    (301, "Tomasz Transfer", 11, "Libero"),
                ],
            ),
            urls.team_season_url(TOUR, 20): pages.team_page(
                TOUR, "Team Beta", [(201, "Jan Beta", 9, "Atakujący"), (202, "Ola Beta", 3, "S")]
            ),
        }
        careers = {
            301: [
                (20, "Team Beta", "01.09.2024", "15.09.2024"),
                (10, "Team Alpha", "16.09.2024", "30.05.2025"),
            ]
        }
        for pid in (101, 102, 201, 202, 301):
            rows = [
                pages.StatsRow(mid, points=self.points[(mid, pid)])
                for mid in (1001, 1002)
                if (mid, pid) in self.points
            ]
            team_id = 10 if pid < 200 or pid == 301 else 20
            site[urls.player_season_url(TOUR, pid)] = pages.player_page(
                f"P{pid}",
                "T",
                rows,
                team_id=team_id,
                height=self.heights[pid],
                career=careers.get(pid),
            )
        site.update(self.first_league_pages())
        site.update(self.women_league_pages())
        return site

    def women_league_pages(self) -> dict[str, str]:
        base = W.base_url
        site = {
            urls.schedule_url(W_TOUR, base): pages.schedule_page(
                [pages.Game(3001, LADIES_A, LADIES_O, when="15.09.2024, 17:00")]
            ),
            urls.match_url(3001, base): pages.match_page(
                pages.MatchInfo(
                    3001, LADIES_A, LADIES_O, when="15.09.2024, 17:00", mvp=(801, "P101")
                )
            ),
            urls.team_season_url(W_TOUR, 50, base): pages.team_page(
                W_TOUR, LADIES_A[1], [(801, "P101", 10, "Przyjmująca")], player_path="zawodnicy"
            ),
            urls.team_season_url(W_TOUR, 60, base): pages.team_page(
                W_TOUR, LADIES_O[1], [(802, "P802", 12, "Atakująca")], player_path="zawodnicy"
            ),
        }
        for pid, team, points in ((801, LADIES_A, 40), (802, LADIES_O, 30)):
            site[urls.player_season_url(W_TOUR, pid, base)] = pages.player_page(
                f"P{pid}" if pid != 801 else "P101",  # same name + birth date as men's P101
                team[1],
                [pages.StatsRow(3001, points=points)],
                team_id=team[0],
                site=base,
                tour=W_TOUR,
            )
        return site

    def first_league_pages(self) -> dict[str, str]:
        base = T1.base_url
        site = {
            urls.schedule_url(T1_TOUR, base): pages.schedule_page(
                [pages.Game(2001, GAMMA, DELTA, when="14.09.2024, 18:00")]
            ),
            urls.match_url(2001, base): pages.match_page(
                pages.MatchInfo(2001, GAMMA, DELTA, when="14.09.2024, 18:00", mvp=(602, "P102"))
            ),
            urls.team_season_url(T1_TOUR, 30, base): pages.team_page(
                T1_TOUR,
                GAMMA[1],
                [(602, "P102", 4, "Rozgrywający"), (603, "P603", 5, "Przyjmujący")],
            ),
            urls.team_season_url(T1_TOUR, 40, base): pages.team_page(
                T1_TOUR,
                DELTA[1],
                [(701, "P701", 6, "Atakujący"), (702, "P702", 8, "Środkowy")],
            ),
        }
        for pid, team, points in (
            (602, GAMMA, 30),
            (603, GAMMA, 30),
            (701, DELTA, 25),
            (702, DELTA, 20),
        ):
            site[urls.player_season_url(T1_TOUR, pid, base)] = pages.player_page(
                f"P{pid}" if pid != 602 else "P102",  # 602 is PlusLiga's P102
                team[1],
                [pages.StatsRow(2001, points=points)],
                team_id=team[0],
                site=base,
                tour=T1_TOUR,
            )
        return site

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests[url] += 1
        if url in self.failing:
            return httpx.Response(403)
        if url in self.missing:
            return httpx.Response(404)
        body = self.pages().get(url)
        if body is None:
            return httpx.Response(404)
        return httpx.Response(200, text=body, headers={"content-type": "text/html"})
