# ADR-007: Handling source corrections with snapshots and upserts

- **Status:** Accepted
- **Date:** 2026-12-07

## Context
Providers correct results and statistics after a match. PLS data is also
occasionally inconsistent (2024/25 match 1103826 is off by one point). We
need the current truth for analytics, the history of what changed, and
re-runs that do not create duplicates.

## Decision
Corrections are handled at both storage layers:

| Layer | Mechanism |
|---|---|
| Bronze | Immutable snapshots. A new snapshot is written only when the *parsed* content fingerprint changes. Pages are re-fetched for 7 days after a match (`--refresh-days`). |
| Silver | Iceberg **upserts** on natural keys (`match_id`, `(match_id, player_id)`, …). Unchanged rows create no snapshot. Changed rows create a new Iceberg snapshot, and the previous one stays readable with `scan(snapshot_id=…)` (time travel). |
| Gold | Rebuilt by dbt from current Silver. |

Validation (`vbdata validate`, dbt test `assert_player_points_reconcile`)
tolerates gaps of up to 2 points between player stats and set scores, and
reports them as warnings.

## Alternatives considered
- **Overwrite tables on every run:** simple, but there is no change history,
  and every run produces a new snapshot even when nothing changed.
- **SCD type 2 columns (valid_from / valid_to) in Silver:** this gives a full
  history in SQL, but adds complexity to every table. Iceberg snapshots give
  the same audit capability for free. SCD2 can be added in Gold if
  "as of" analytics are needed.
- **Treat completed matches as immutable:** this contradicts observed
  provider behaviour.

## Consequences
- Positive: idempotent pipeline, cheap re-runs, and an auditable history of
  corrections in both Bronze and Silver.
- Negative: snapshots accumulate over time, so Iceberg snapshot expiry and
  compaction are needed (M9).
- Known limitation: a record that disappears from the source is not deleted
  from Silver. Add tombstones if a provider removes matches.
