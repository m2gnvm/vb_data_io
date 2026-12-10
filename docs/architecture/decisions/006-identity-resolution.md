# ADR-006: Canonical IDs and the source ID crosswalk

- **Status:** Accepted (revised 2026-12-08 for ELT, see ADR-005)
- **Date:** 2026-12-07

## Context
Every source has its own identifiers: PLS team `61`, player `1023`, match
`1104866`. Club names change with sponsors every season ("PGE Skra Bełchatów"
became "PGE GiEK SKRA Bełchatów"). Later sources (CEV, FIVB) will describe
the same teams and players with different IDs. Gold models, the API and ML
features need IDs that do not depend on the source.

## Decision
- Teams, players, matches and venues get **canonical IDs** with a type prefix:
  `tm_`, `pl_`, `mt_`, `vn_` followed by 12 hex characters.
- IDs are **minted deterministically** in dbt with the `canonical_id` macro:
  `prefix || '_' || left(sha256('<source>:<entity>:<source_id>'), 12)`.
  Rebuilding from scratch always gives the same IDs, without any state.
  `vbdata.identity.mint_id` is the identical Python implementation; an
  integration test checks that SQL and Python agree.
- **Manual merges** live in the `id_overrides` dbt seed (a CSV in git):
  entity, source, source ID, canonical ID. To say that a CEV team is the same
  club as PlusLiga team 61, add a row mapping the CEV ID to `tm_ca3b6e20cf15`.
  The override is reviewed like code and wins over the minted ID.
- `silver_source_id_map` lists every source ID with its canonical ID, and Gold
  exposes it as `map_source_team_id` and `map_source_player_id`.
- Names are attributes, not identity. Per-season team names are in
  `silver_team_seasons`, versioned in `dim_team_history` (SCD2), and the
  latest one is in `dim_team`.
- Competition and season IDs stay readable (`plusliga`, `plusliga-2024`).

## Alternatives considered
- **Use source IDs directly:** this breaks as soon as a second source arrives.
- **Random UUIDs stored in a mapping table:** IDs would depend on state that
  must be preserved forever. Deterministic IDs are reproducible.
- **Append-only mapping table written by Python (first M2 version):** it
  worked, but needed state and Python. Deterministic minting plus a seed for
  exceptions is simpler, and every exception is visible in git history.
- **Merge by similar names:** this is unsafe. Merges need evidence (team,
  season, birth date, position) and are recorded as explicit overrides.

## Consequences
- Positive: stable, reproducible IDs, computable anywhere (SQL, Python) without a lookup.
- Negative: IDs are not human-readable. Changing an override re-points
  history, so treat override changes like schema changes.
- Follow-ups (done for TAURON 1. Liga, see ADR-010: automatic player
  matches, team merge candidates, a `note` column in the seed). Originally: in M8 (second source), add a matching step that proposes
  overrides for review.
