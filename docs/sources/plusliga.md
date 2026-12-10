# Source: PlusLiga (PLS S.A.)

| | |
|---|---|
| Status | **Investigated (M0)** — not yet ingested |
| Operator | Polska Liga Siatkówki S.A. (PLS), Warsaw |
| Investigated | 2026-12-03 |
| Access method | Public website, server-rendered HTML (+ PDF stats) |
| Official API | None found |

## 1. Domain and redirect

`https://www.plusliga.pl/` and every path under it now return
**`301 Moved Permanently` → `https://tauronliga.pl/<same path>`**
(verified with `curl -I`, 2026-12-03). Men's top-division content
(e.g. Ślepsk Malow Suwałki, PGE GiEK SKRA Bełchatów) is served from
`www.tauronliga.pl`.

**Connector rule:** use `https://www.tauronliga.pl` as the base URL, keep the
source name `plusliga` for the competition, and store the final URL of every
response in Bronze metadata. Re-check the domain at the start of each season.

## 2. robots.txt

```
User-agent: *
Allow: /
```

No disallowed paths, no `Crawl-delay`, no sitemap.

## 3. Terms of use — read before building the crawler

Regulamin serwisu: <https://www.tauronliga.pl/documents/id/1.html>
(version dated 21.10.2020). Footer: "Copyright © 2008-2026 PLS S.A."

Summary of the relevant clauses (not legal advice; based on a summary of
the Polish text, verify against the original):

- § 10.1 — PLS holds all rights to the site and its content.
- § 10.2.3 / § 10.5 — downloading database contents and reusing them in
  whole or in substantial part requires PLS's prior consent.
- § 10.8 — content may be used **solely for own use**; distribution requires
  PLS's written permission.
- § 7.6 — data is published for informational purposes.
- Scraping / automated access is not mentioned explicitly.

**Consequences for VBdata.io**

| Allowed under this reading | Not allowed without written permission from PLS |
|---|---|
| Private, local, non-commercial analysis | Publishing raw or bulk-derived data (public API, downloads) |
| Polite, low-rate collection for own use | Public dashboards that reproduce PLS's statistics |
| Keeping raw data out of git (`data/` is gitignored) | Commercial use of any kind |

**Open action:** before M5 (public dashboards/API), email PLS asking for
permission to publish derived statistics with attribution, or limit public
pages to aggregated insights and link to the official site. Track as
ADR-011 (data licensing and publication).

## 4. Crawling policy for our connector

- Custom User-Agent identifying the project (no personal contact data in code).
- ≤ 1 request / second, sequential; back off on 429/5xx.
- Historical seasons fetched once and cached in Bronze; re-fetch only the
  current season's recent rounds.
- Never re-download a page whose checksum is unchanged without reason.

## 5. Site map and URL patterns

Base: `https://www.tauronliga.pl`

| Content | URL pattern | Notes |
|---|---|---|
| Schedule & results for a season | `/games/tour/{tourId}/nocookies/1.html` | Season chosen by path, no query params |
| Match page | `/games/action/show/id/{matchId}.html` | Redirects to `.../id/{matchId}/nocookies/1.html` |
| Match statistics | `/games/action/stats/id/{matchId}/nocookies/1.html` | **Returns a PDF**, not HTML |
| Standings | `/table.html` | |
| Team page (per season) | `/teams/tour/{tourId}/id/{teamId}/nocookies/1.html` | Roster, results, venue, season player stats |
| Player (per season) | `/players/id/{playerId}/tour/{tourId}.html` | |
| Player stats listing | `/statsPlayers/tournament_1/{tourId}/nocookies/{page}.html` | `tournament_1/all` = all seasons |
| Rankings | `/statsRanking/type/{Type}/tournament_1/{tourId}.html` | e.g. `ServeRanking`, `SpikeRanking` |

### Season → `tourId`

| Season | tourId | Season | tourId |
|---|---|---|---|
| 2026/27 | 53 | 2018/19 | 29 |
| 2025/26 | 52 | 2017/18 | 27 |
| 2024/25 | 47 | 2016/17 | 25 |
| 2023/24 | 44 | 2015/16 | 23 |
| 2022/23 | 41 | 2014/15 | 21 |
| 2021/22 | 38 | 2013/14 | 19 |
| 2020/21 | 35 | … | … |
| 2019/20 | 32 | 2000/01 | 1 |

IDs are not consecutive (other competitions share the sequence). All values
were read from the season selector on the schedule page (2026-12-03) and
are kept in `src/vbdata/connectors/plusliga/urls.py`.

## 6. Data available

### Schedule listing (per season)
Date and time, phase, both teams (with `teamId` links), set score
("3 : 0"), set-by-set points, links to the match page.

Future matches show **only a date** (`26.12.2026`) until PLS confirms the hour
in the TV schedule, about two weeks ahead. A tooltip says *Godzina meczu
zostanie potwierdzona w oficjalnym planie transmisji*. On 2026-12-09, 96 of the
182 entries of 2026/27 had no hour. The parser stores `match_date` always and
`start_time` only when it is known (`plusliga.v2`). Found by the first
scheduled orchestrated run against a season in progress (M3).

**Missing venues:** a few match pages (5 of 2,203 in 2022/23–2026/27, in
both leagues, e.g. PlusLiga playoff 1103393) have no venue. `venue_id` is then
NULL. The quality check allows up to 1 %.

**Golden sets:** in some playoff series a golden set decided the tie. Player
season pages count it in that match's numbers (players credited with 6 sets
in a 5-set match), but the match page has no row for it. Three such matches
in 2022/23–2023/24 (e.g. 1102700) cannot be point-reconciled. The test
`assert_player_sets_within_match` reports them as a warning, and
`assert_player_points_reconcile` skips them.

### Match page (HTML tables) — verified on match `1104866`
| Field | Example |
|---|---|
| Set table: set, duration, points, running score | `1 · 0:35 · 29 : 31 · 0 : 1` |
| Phase | `Zasadnicza` (regular season) |
| Round ("Termin") | `9` |
| Match number | `059` |
| MVP | `Ignacio Luengas` |
| Referees, commissioner | names |
| Venue: name, address, city, seats | `Suwałki Arena`, `2230` |

### Per-player match statistics
**Not present in the match page HTML.** The match page only contains the
legend of column definitions; the "Statystyki" link returns a **PDF**.
Columns per the legend:

| Group | Columns (PLS name → meaning) |
|---|---|
| Sets | per-set starting rotation, GS = golden set |
| Points | Suma (total), BP (break points), Bilans (+/-) |
| Serve | Suma, Błąd (error), As (ace), Eff% |
| Reception | Suma, Błąd, Poz% ((R+ + R#) / total), Perf% (R# / total) |
| Attack | Suma, Błąd, Blok (blocked), Pkt (kill), Skut% (kill %), Eff% |
| Block | Pkt (block point), Wyblok (block touch allowing counter) |
| Other | Obrona (dig), Asysta (assist) |

Three places hold player statistics (investigated 2026-12-03):

| Option | Where | Per match? | Format | Depth |
|---|---|---|---|---|
| A. Match report PDF | `/games/action/stats/id/{matchId}/...` | Yes, plus per-set team totals, rotation and attack-after-reception splits | VolleyStation report produced with "Microsoft Print to PDF": **no text layer**, needs OCR | Recent seasons |
| B. Season stats listing | `/statsPlayers/tournament_1/{tourId}/...` | No, season totals only | HTML | 2000/01 → |
| C. **Player season page** | `/players/id/{playerId}/tour/{tourId}.html` | **Yes, one row per match**, each linking to `/games/id/{matchId}.html` | HTML table, same columns as the legend above, plus a "Łącznie" (total) or "Średnia meczowa" (average) row | Verified for 2026/27 and 2014/15; **absent for 2004/05** |

**Decision: option C** ([ADR-004](../architecture/decisions/004-plusliga-player-stats-source.md)).

The player season page also has the player's career history (date range,
position, shirt number, team), which feeds `dim_player` and
`bridge_player_team_season`. Players are found through each team's season
page (`/teams/tour/{tourId}/id/{teamId}/...`, ~14 players per team).

### Not available
- Point-by-point / rally events — **do not create `fact_rally_event` from this source.**
- Public JSON API. The site has internal AJAX endpoints (`/ajax/gameList`,
  `/ajax/urlApi`) used for live score refresh; they are undocumented and
  not a supported interface — do not depend on them.

## 7. Ingestion results

2024/25 (`tourId` 47), first full run on 2026-12-03:

| | |
|---|---|
| Requests | 533 (1 schedule, 264 matches, 16 teams, 252 players), 0 failures, ~9 min |
| Bronze size | ~248 MB raw HTML (pages are ~0.5 MB each) |
| Player-match rows | 5,504, all valid canonical records |
| Reconciliation | 528 team-matches; unexplained points min -1, median 2, max 8 |
| Known source issue | Match 1103826: Projekt Warszawa's explained points are 76, but set scores total 75 |
| Re-run | 1 request (schedule only), no new snapshots |

Lessons:
- Team pages list only the **current** roster. Players who moved mid-season
  (e.g. a libero who moved from team 18 to team 3 in December 2024) are
  assigned to a team using the dated stints in their career table.
- Raw HTML also contains a changing "latest games" widget, so snapshots are
  deduplicated by a fingerprint of the *parsed* content, not the raw bytes.

## 8. Historical depth
Schedules and player stats go back to **2000/01** (`tourId=1`). Older
seasons may have fewer statistics; verify coverage per season in M1.

## 9. Mapping to canonical models

| Canonical | Source |
|---|---|
| `Competition` | constant: `plusliga`, POL, men |
| `Season` | `tourId` + season label |
| `Team` | `teamId` → `map_source_team_id` (sponsor names change every season) |
| `Venue` | match page venue block |
| `Match` | schedule listing + match page (phase, round, MVP) |
| `MatchSet` | match page set table (duration → `duration_minutes`) |
| `Player` | `playerId` → `map_source_player_id` |
| `PlayerMatchStats` | player season page, one row per match (ADR-004) |

## 10. Open questions
1. Get written permission from PLS for publishing derived statistics (before M5).
2. ~~Confirm all `tourId` values~~ (done). Check how play-off rounds are labelled.
3. Check PDF layout stability across seasons.
4. ~~Is attendance published?~~ Yes: "Liczba widzów" on the match page.

## TAURON 1. Liga (second tier)

`https://www.tauron1liga.pl` runs on the same PLS software as PlusLiga: the
same page structure (parsed by the same parsers), robots.txt allows all, and
tour IDs come from the same sequence (2026/27 = 55; PlusLiga 2026/27 = 53).
Seasons available in the selector (2026-12-10): 2018/19 (31) to 2026/27 (55).

- **Team IDs are per site:** Stal Nysa is 68 on PlusLiga and 90 on 1. Liga.
  Clubs that move between the leagues are merged with reviewed rows in the
  `id_overrides` seed. `silver_team_match_candidates` proposes them.
- **Player IDs are mostly shared** with PlusLiga, but not always. Players are
  matched by normalised name and birth date (ADR-010).
- Career tables on each site link to team pages on *both* sites. Stints are
  attributed to a league by the link's host (`pls_sites` seed).
- Same terms of use as PlusLiga: private, non-commercial analysis.

## TAURON Liga Kobiet (women's top tier)

`https://www.tauronligakobiet.pl`: the same PLS software. robots.txt allows
all, and the PlusLiga parser reads it unchanged. Tour IDs come from the shared
sequence (2026/27 = 54); seasons 2008/09–2026/27 are in the selector. 12 teams
in 2026/27. Positions use feminine labels (przyjmująca, atakująca,
rozgrywająca, środkowa); `position_map` has both forms. It is a separate
source with `gender = women`: identity is never matched with the men's leagues.

**Player links are Polish:** rosters and MVPs link to
`/zawodnicy/id/<id>/tour/<tour>` instead of `/players/id/…`. Both URLs serve
the same page, so the crawler keeps requesting `/players/…`, and the parser
accepts both link forms. The first crawl found no players because of this:
team pages parsed with an empty roster. An empty roster is now a parse error.
