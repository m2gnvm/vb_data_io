"""Demo: print 2024/25 leaders straight from the Bronze layer.

A quick look at what M1 collected. From M2 on, this kind of question is
answered with dbt/DuckDB over Silver and Gold tables instead.

    uv run python scripts/demo_season_leaders.py --season 2024
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

from vbdata.connectors.plusliga import SOURCE_NAME
from vbdata.connectors.plusliga.parsers import parse_match, parse_player_season
from vbdata.connectors.plusliga.urls import SeasonRef
from vbdata.ingestion.bronze import BronzeStore


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--season", type=int, default=2024)
    parser.add_argument("--data-dir", type=Path, default=Path("data/bronze"))
    args = parser.parse_args()

    store = BronzeStore(args.data_dir)
    season = SeasonRef.from_start_year(args.season)
    prefix = f"{season.tour_id}-"

    # --- team table from match pages
    table: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])  # W, L, sets won, sets lost
    for snap in store.iter_latest(SOURCE_NAME, "match"):
        page = parse_match(snap.read_bytes(), int(snap.meta.source_record_id))
        if page.home_sets is None or page.away_sets is None or page.phase != "Zasadnicza":
            continue
        for name, won, lost in (
            (page.home_team_name, page.home_sets, page.away_sets),
            (page.away_team_name, page.away_sets, page.home_sets),
        ):
            row = table[name]
            row[0 if won > lost else 1] += 1
            row[2] += won
            row[3] += lost

    # --- player totals from player pages
    players = []
    for snap in store.iter_latest(SOURCE_NAME, "player_season"):
        if not snap.meta.source_record_id.startswith(prefix):
            continue
        pid = int(snap.meta.source_record_id.removeprefix(prefix))
        p = parse_player_season(snap.read_bytes(), season.tour_id, pid)
        m = p.matches
        # The page header can show the current club; use the stint for this season.
        stints = [c.team_name for c in p.career if f"/tour/{season.tour_id}." in (c.team_url or "")]
        players.append(
            {
                "name": p.full_name,
                "team": " / ".join(reversed(stints)) or p.current_team_name or "",
                "matches": len(m),
                "points": sum(r.points_total for r in m),
                "aces": sum(r.serve_aces for r in m),
                "blocks": sum(r.block_points for r in m),
                "att": sum(r.attack_total for r in m),
                "kills": sum(r.attack_kills for r in m),
                "att_err": sum(r.attack_errors + r.attack_blocked for r in m),
            }
        )

    print(f"PlusLiga {season.label} - regular season (W-L, sets)")
    ranked = sorted(table.items(), key=lambda kv: (-kv[1][0], -(kv[1][2] - kv[1][3])))
    for i, (team, (w, lost, sw, sl)) in enumerate(ranked, 1):
        print(f"  {i:2}. {team:<34} {w:2}-{lost:<2}  sets {sw}:{sl}")

    def top(title: str, key: str, n: int = 5) -> None:
        print(f"\n{title}")
        for p in sorted(players, key=lambda p: -p[key])[:n]:
            print(f"  {p[key]:4}  {p['name']:<26} {p['team']}")

    top("Most points", "points")
    top("Most aces", "aces")
    top("Most block points", "blocks")

    print("\nBest attack efficiency, (kills - errors - blocked) / attempts, min. 300 attempts")
    eligible = [p for p in players if p["att"] >= 300]
    for p in sorted(eligible, key=lambda p: -(p["kills"] - p["att_err"]) / p["att"])[:5]:
        eff = (p["kills"] - p["att_err"]) / p["att"]
        print(f"  {eff:6.1%}  {p['name']:<26} {p['kills']}/{p['att']} kills")


if __name__ == "__main__":
    main()
