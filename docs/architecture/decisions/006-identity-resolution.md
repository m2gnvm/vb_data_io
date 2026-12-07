# ADR-006: Canonical IDs and the source ID crosswalk

- **Status:** Accepted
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
- An ID is **minted deterministically** the first time an entity is seen:
  `sha256("<source>:<entity>:<source_id>")`. Rebuilding Silver from scratch
  gives the same IDs.
- Every mapping is stored in `silver.source_id_map` (entity type, source,
  source ID, canonical ID, source label). The table is **append-only**: a
  mapping is never rewritten.
- The crosswalk is the authority. `IdentityResolver` loads it first and mints
  a new ID only for unknown source IDs. To merge a CEV team into an existing
  team, a mapping row pointing the CEV ID at the existing `tm_…` ID is added
  before the CEV data is loaded.
- Names are attributes, not identity. Per-season team names live in
  `team_seasons`, and `dim_team.team_name` is the most recent one.
- Competition and season IDs stay readable (`plusliga`, `plusliga-2024`).
- Gold exposes the crosswalk as `map_source_team_id` and `map_source_player_id`.

## Alternatives considered
- **Use source IDs directly:** this breaks as soon as a second source arrives,
  and it couples every model to PLS.
- **Random UUIDs:** a rebuild from scratch would change every ID unless the
  crosswalk is always restored first. Deterministic IDs are reproducible.
- **Merge by similar names:** this is unsafe. Two players can share a name,
  and one club changes its name every season. Merges need evidence (team,
  season, birth date, position) and are recorded as explicit mappings.

## Consequences
- Positive: stable, reproducible IDs. Sources can be added without changing
  Gold models, and every canonical ID traces back to its source ID.
- Negative: IDs are not human-readable, so join `dim_*` tables for names.
- Follow-ups: in M8 (second source), add a matching step that proposes
  cross-source mappings for review.
