# ADR-004: PlusLiga per-match player statistics come from player season pages

- **Status:** Accepted
- **Date:** 2026-12-03

## Context
`fact_player_match_stats` (one player in one match) needs per-match player
statistics. PlusLiga publishes them in three places (details in
[`docs/sources/plusliga.md`](../../sources/plusliga.md)):

- **A.** A match report PDF. It is the richest, but it is made with
  "Microsoft Print to PDF" and has no text layer, so it needs OCR.
- **B.** Season stats listings. They contain season totals only.
- **C.** Player season pages: HTML tables with one row per match, each
  linking to the match ID.

## Decision
Use **option C**: `/players/id/{playerId}/tour/{tourId}.html`. Players are
found through team season pages. Match and set data come from the schedule
and match pages.

Crawl order for a season:
1. Schedule page → match IDs.
2. Match pages → sets, durations, venue, phase, round, MVP.
3. Team season pages → rosters and player IDs.
4. Player season pages → per-match player stats and career history.

## Alternatives considered
- **A. OCR the PDF.** OCR misreads digits without any warning, the layout
  varies because the reports are made by hand, and coverage is uncertain.
  It is kept as an optional research track for recent seasons (rotation and
  reception-quality splits).
- **B. Season totals only.** These cannot build `fact_player_match_stats`
  or rolling-form ML features.

## Consequences
- Positive: exact numbers from HTML. History goes back to at least
  2014/15. Career history (position, shirt number, team) feeds `dim_player`
  and `bridge_player_team_season`, and source player IDs help identity
  resolution.
- Negative: one request per player per season (~220 per season, ~4 minutes
  at 1 request/second). There is no per-set split and no rotation data.
- Quality check (per match and team, since player stats have no per-set split):
  team points ≥ its players' points + the opponent's serve and attack errors.
  The gap is the opponent's other errors (net touches, rotation faults),
  which are not in the player stats. It must not be negative, and a large
  gap usually means a player is missing from the rosters.
- Follow-ups: in M1, find the first season that has per-match tables
  (somewhere between 2004/05 and 2014/15).
