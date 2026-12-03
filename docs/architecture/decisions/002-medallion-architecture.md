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
| **Bronze** | Raw responses exactly as received + ingestion metadata (run ID, checksum, URL, timestamp, schema version) | JSON / HTML / PDF files | Immutable, append-only |
| **Silver** | Canonical entities (`vbdata.models`), deduplicated, source IDs mapped to stable internal IDs | Iceberg | Source-independent; keeps lineage columns |
| **Gold** | Facts and dimensions with documented grain, metrics | Iceberg (dbt) | Only layer read by dashboards, API, ML, AI |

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
