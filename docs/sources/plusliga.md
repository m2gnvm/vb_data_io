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
ADR-010 (data licensing and publication).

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

IDs are not consecutive (other competitions share the sequence). Only
2026/27 = 53 was verified directly; confirm the rest when building M1 and
store the mapping as config, not code.

## 6. Data available

### Schedule listing (per season)
Date and time, phase, both teams (with `teamId` links), set score
("3 : 0"), set-by-set points, links to the match page.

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

**M1 decision needed:** parse the PDF (e.g. `pdfplumber`) or use the season
player-stats HTML pages (aggregated, not per match). Start with match +
set data from HTML; add player stats once the PDF layout is understood.

### Not available
- Point-by-point / rally events — **do not create `fact_rally_event` from this source.**
- Public JSON API. The site has internal AJAX endpoints (`/ajax/gameList`,
  `/ajax/urlApi`) used for live score refresh; they are undocumented and
  not a supported interface — do not depend on them.

## 7. Historical depth
Schedules and player stats go back to **2000/01** (`tourId=1`). Older
seasons may have fewer statistics; verify coverage per season in M1.

## 8. Mapping to canonical models

| Canonical | Source |
|---|---|
| `Competition` | constant: `plusliga`, POL, men |
| `Season` | `tourId` + season label |
| `Team` | `teamId` → `map_source_team_id` (sponsor names change every season) |
| `Venue` | match page venue block |
| `Match` | schedule listing + match page (phase, round, MVP) |
| `MatchSet` | match page set table (duration → `duration_minutes`) |
| `Player` | `playerId` → `map_source_player_id` |
| `PlayerMatchStats` | match stats PDF (M1/M2) |

## 9. Open questions
1. Get written permission from PLS for publishing derived statistics (before M5).
2. Confirm all `tourId` values and how play-off rounds are labelled.
3. Check PDF layout stability across seasons.
4. Is attendance published anywhere (not seen on the sample match page)?
