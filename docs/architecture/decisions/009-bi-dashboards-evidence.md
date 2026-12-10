# ADR-009: BI dashboards with Evidence (open-source framework), built by Dagster

- **Status:** Accepted
- **Date:** 2026-12-10

## Context
After M3 the data is current and tested, but insights (standings, team and
player performance, fixtures) need SQL. The goal is local BI first, then
hosting later. Constraints: free, versioned in git, readable by an engineer,
and able to become a static site for S3/CloudFront later. The real data stays
private (see `docs/sources/plusliga.md`).

## Decision
- **Evidence**, the open-source framework (MIT, npm `@evidence-dev/evidence`
  40.1.8): pages are Markdown with SQL and components (`DataTable`,
  `LineChart`, `BarChart`, `ScatterPlot`, `Dropdown`, templated pages
  `[team].md`, `[player].md`). They live in `dashboards/` and build to a
  static site.
  - In 2026 Evidence moved its product to a new CLI for its paid Studio,
    without a documented local DuckDB connector or static export. The
    open-source framework still does both, so it is used with **exact pinned
    versions**. TypeScript is pinned to 5.4.2 (TypeScript 7 breaks its peer
    dependencies).
  - Pages are plain SQL and Markdown, so moving to another tool later means
    porting the queries, not the logic.
- **Data comes from Gold, through marts built for display:**
  `mart_team_season_stats` (skills and what opponents achieved),
  `mart_standings_by_round` (table race, derived from results),
  `mart_fixtures` and `mart_match_results` (names, set scores, local kick-off
  time). Business logic stays in dbt and is tested there. Dashboard SQL only
  selects and filters.
- **Evidence reads the read copy** (`vbdata_read.duckdb`), never the pipeline's
  file. The read copy is written in DuckDB storage format v1.2, because Evidence
  bundles an older DuckDB that cannot read 2.x files.
- **Dagster builds the site:** the asset `serving/dashboards` (after the read
  copy) runs `npm run sources` (queries → Parquet) and `npm run build:strict`.
  Strict mode fails on query errors, unknown columns and unexpected empty
  results. Components that can legitimately be empty say so with
  `emptySet=pass`. A failed build alerts like any other run.
- **Serving:** nginx serves `dashboards/build` on :3001, the way S3/CloudFront
  will. `docker compose --profile dev` runs Evidence's live-reload dev server on
  :3002 for editing pages.

## Alternatives considered
- **Apache Superset / Metabase:** real BI servers with drag-and-drop, but
  dashboards live in their own database (not git), they need more RAM, and
  DuckDB support is via community drivers.
- **Streamlit:** flexible, but every chart is UI code; no "BI as code" model.
- **Evidence's new CLI / Studio:** the Studio is paid, and the CLI lacks a
  documented DuckDB source and static export.

## Consequences
- Positive:
  - dashboards are reviewed like code;
  - the site is static (cheap to host, nothing to hack);
  - every Gold update rebuilds it automatically;
  - the strict build catches broken pages.
- Negative:
  - relies on a framework whose vendor moved on, so updates may stop;
  - a full build takes about 2 minutes;
  - templated pages exist only if linked, hence the player directory page.
- Follow-ups: M5 hosting (only with synthetic or permitted data). Consider
  `hide_title` or layout tweaks for templated page titles.
