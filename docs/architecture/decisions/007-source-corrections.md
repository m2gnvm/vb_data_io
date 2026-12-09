# ADR-007: Handling source corrections and history

- **Status:** Accepted (revised 2026-12-08 for ELT, see ADR-005)
- **Date:** 2026-12-07

## Context
Providers correct results and statistics after a match. PLS data is also
occasionally inconsistent (2024/25 match 1103826 is off by one point). We
need the current truth for analytics, the history of what changed, and
re-runs that do not create duplicates.

## Decision

| Layer | Mechanism | Kind of history |
|---|---|---|
| Bronze HTML | Immutable snapshots. A new one is written only when the *parsed* content fingerprint changes. Pages are re-fetched for 7 days after a match (`--refresh-days`) | every version of every page |
| Bronze tables (Iceberg) | **Append-only**. Every snapshot's rows are kept, tagged with `_snapshot_id` and `_retrieved_at`. Loading is idempotent per snapshot | every version, **queryable in SQL**; Iceberg snapshots per load |
| Silver (dbt) | Takes the newest version of each page (`_is_latest`). Large models are **incremental**: only pages loaded since the last run are processed, and `delete+insert` replaces their previous rows | current truth |
| Gold (dbt) | `dim_team_history` (SCD2 by season, *valid time*) and the `snap_players` dbt snapshot → `dim_player_history` (SCD2, *transaction time*) | versions of names and attributes |

Validation is done with dbt tests, including `assert_player_points_reconcile`
with a ±2 point tolerance for source inconsistencies.

## Alternatives considered
- **Overwrite everything each run:** simple, but no history and no audit trail.
- **Upsert Silver Iceberg tables in Python (first M2 version):** history via
  Iceberg time travel, but the logic lived in Python (see ADR-005).
- **SCD2 columns on every Silver table:** adds complexity everywhere. The
  append-only Bronze tables already keep all versions.
- **Treat completed matches as immutable:** this contradicts observed provider behaviour.

## Consequences
- Positive: idempotent pipeline, cheap re-runs, and a full audit trail in
  plain SQL (`select … from bronze.brz_plusliga__player_match_stats order by _retrieved_at`).
- Negative: Bronze tables grow with every changed page, so they need
  compaction and snapshot expiry later (M9). Incremental Silver models need
  `dbt build --full-refresh` after logic changes.
- Known limitation: a record that disappears from the source (e.g. a deleted
  match) is not removed from Silver.
