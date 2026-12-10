# ADR-010: More leagues as separate sources, one identity across them

- **Status:** Accepted (extends ADR-006)
- **Date:** 2026-12-10

## Context
TAURON 1. Liga (second tier, `tauron1liga.pl`) runs on the same PLS software
as PlusLiga: identical HTML, and tour IDs from one shared sequence. Clubs and
players move between the leagues every season (promotion, relegation,
transfers). A CEV Champions League source is planned later, where the same
Polish clubs appear again. Findings from the first crawl (2026-12-10):

- **Team IDs differ per site:** Stal Nysa is `68` on PlusLiga and `90` on
  1. Liga, MKS Będzin `52` vs `53`, BBTS `11` vs `12`.
- **Player IDs are mostly shared:** 64 of the first 70 cross-league players
  have the same numeric ID on both sites. The other 6 have different IDs for
  the same person (duplicates on PLS's side).
- Both sites publish full names and birth dates.

## Decision
**One connector, one source per league site.**
- A `League` config (key, name, site URL, season → tour IDs) parametrises the
  crawler and the loader. Each league has its own Bronze HTML namespace,
  Bronze Iceberg tables (`bronze.<league>_*`) and canonical-ID namespace
  (`mint('tauron1liga', 'team', 90)`).
- Dagster builds the Extract + Load assets per league with a factory:
  `bronze/<league>_pages` (season partitions), `<league>_bronze_tables`,
  `<league>_crawl` and `<league>_nightly`, plus an own HTTP pool per site.
  Both sites can be crawled in parallel, each at 1 request/s.
- dbt: per-league Bronze views (`brz_<league>__*`), then **union views**
  `brz_pls__*` that add `source_name` (`union all by name`, so schema evolution
  in one league is tolerated). Silver reads only the unions. Seasons are
  per competition (`plusliga-2026`, `tauron1liga-2026`), from the
  `pls_tours` seed. Gold and the marts are unchanged: a league is a value of
  `competition_id`, and dashboards gain a league-aware season picker.
- A league with no data yet still gets empty Bronze tables, so dbt works with
  any subset of leagues.

**Identity: deterministic per source, merged by evidence.**
- `canonical_id()` looks up `silver_identity_overrides` first, then mints.
  The overrides contain:
  1. **Manual merges** from the `id_overrides` seed (with a `note`), reviewed
     in git. **Teams** are merged only this way, because sponsor names change
     every season and a wrong merge would corrupt standings. The model
     `silver_team_match_candidates` proposes pairs that share a distinctive
     name word (usually the city), with an `already_merged` flag.
  2. **Automatic player matches** (`silver_player_identity_matches`): same
     normalised name (`person_key`: no diacritics, ł → l) and the same birth
     date, with exactly one player per source in the group. Ambiguous groups
     are not merged. Matched records take the ID minted from the
     highest-priority source (`sources` seed: PlusLiga before 1. Liga).
- **Guard:** `assert_team_one_league_per_season` fails if a canonical team
  plays in two leagues in the same season, which means two clubs were merged
  by mistake.
- The overrides are read through privately named columns in `canonical_id()`.
  Otherwise an unqualified caller column (`source_name`) binds to the
  overrides table's own column inside the correlated subquery. That bug
  surfaced only once the overrides were no longer empty.

**Gender (added with TAURON Liga Kobiet, 2026-12-10).** The women's top tier
(`tauronligakobiet.pl`) is a third source on the same platform. Women's and
men's clubs often share a city, and sometimes a club name. A men's and a
women's player can share a name and birth date. So identity is matched only
**within one gender**: the `sources` seed has a `gender` column, automatic
player matches group by (name, birth date, gender), and team candidates pair
only same-gender sources. A fake women's league in the integration test
checks that neither crosses genders.

## Alternatives considered
- **One combined "PLS" source, with shared Bronze tables and a league column:**
  fewer tables, but team IDs collide across sites (`53` is MKS Będzin on
  1. Liga and something else on PlusLiga). Sources are defined by their ID
  space, so one site is one source.
- **Separate Silver and Gold per league:** duplicates every model, and a
  promoted club's history would be split.
- **Merge players by shared PLS player ID:** true for 91% of the first
  matches but not all, and it doesn't generalise to CEV. Name + birth date
  covers both. A second rule (same ID + same birth date) adds nothing today,
  and can be added if spelling differences appear.
- **Fuzzy name matching for teams:** a false merge is worse than a missing one.
  Candidates are suggested, and a human decides.

## Consequences
- Positive:
  - adding a PLS league is a `League` entry plus seeds, with no model changes;
  - clubs and players keep one ID across promotion, relegation and transfers;
  - every merge is explainable (`match_rule`, `note`) and reversible;
  - CEV can plug into the same mechanism with its own connector.
- Negative:
  - team merges need a person to add rows to the seed;
  - two different people with the same name and birth date in different
    leagues would be merged (unlikely, and visible in
    `silver_player_identity_matches`);
  - changing the `sources` priority or an override re-points canonical IDs,
    so treat it like a schema change.
- Follow-ups: CEV connector (M8). Possibly a check that compares a merged
  team's last season in one league with its first in the other.
