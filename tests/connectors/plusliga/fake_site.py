"""A fake PlusLiga website for offline tests (synthetic pages, see pages.py)."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime

import httpx

from tests.connectors.plusliga import pages
from vbdata.connectors.plusliga import urls

SEASON = urls.SeasonRef.from_start_year(2024)  # tourId 47
TOUR = SEASON.tour_id
ALPHA = (10, "Team Alpha")
BETA = (20, "Team Beta")
AFTER_SEASON = datetime(2025, 6, 1, tzinfo=UTC)


class FakeSite:
    """Serves synthetic pages; tracks requests; can fail selected URLs."""

    def __init__(self) -> None:
        self.widget_game = 9000
        self.failing: set[str] = set()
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
        return site

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests[url] += 1
        if url in self.failing:
            return httpx.Response(404)
        body = self.pages().get(url)
        if body is None:
            return httpx.Response(404)
        return httpx.Response(200, text=body, headers={"content-type": "text/html"})
