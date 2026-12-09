# ADR-002: Medallion architecture (Bronze / Silver / Gold)

- **Status:** Accepted
- **Date:** 2026-12-03

## Context
Data comes from several sources (PlusLiga HTML and PDFs first; CEV, FIVB and
CSV later) with different formats, IDs and team names. Sources change their
markup and correct past results. We need to reprocess history without
re-downloading it and to trace every number back to its source.

## Decision
Use three layers:

| Layer | Content | Format | Rules |
|---|---|---|---|
| **Bronze** | Raw responses exactly as received + ingestion metadata (run ID, checksum, URL, timestamp, schema version); then the same pages parsed into **Bronze tables** with the source's own fields | HTML files + Iceberg tables | Immutable, append-only, every version |
| **Silver** | Canonical entities: canonical IDs, newest version of each page, business rules (dbt `silver_*`) | dbt models (DuckDB locally; Iceberg/Snowflake in the cloud) | Source-independent; keeps lineage columns |
| **Gold** | Facts, dimensions, bridges, SCD2 history and marts with documented grain (dbt) | dbt models | Only layer read by dashboards, API, ML, AI |

Since ADR-005 (ELT), Python builds Bronze only and dbt builds Silver and Gold.

## Alternatives considered
- **Transform on ingest (no raw layer)** — less storage, but a parser bug or
  source correction would require re-scraping, and there is no audit trail.
- **Two layers (raw + marts)** — mixes source cleaning with business logic
  in one dbt project; harder to add new sources.

## Consequences
- Positive: parsers can be fixed and replayed from Bronze; new sources only
  touch Bronze→Silver; consumers are insulated from source quirks.
- Negative: data is stored up to three times (irrelevant at this volume).
- Follow-ups: Bronze in M1, Silver and Gold in M2.
