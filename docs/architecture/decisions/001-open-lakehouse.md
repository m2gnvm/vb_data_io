# ADR-001: Open lakehouse on S3 + Apache Iceberg instead of a data warehouse

- **Status:** Accepted
- **Date:** 2026-12-03

## Context
VBdata.io needs durable storage for raw and curated volleyball data, queryable
locally and in AWS. The data is small (tens of MB for all PlusLiga history),
the budget is ~$5–30/month, and the project should teach modern data
engineering. Source providers correct statistics after matches, so tables
must support updates and an audit trail.

## Decision
Store all layers in object storage (local folder → Amazon S3) using open
formats: JSON for Bronze, **Apache Iceberg** (Parquet files) for Silver and
Gold, with a catalog (PyIceberg SQL catalog locally, AWS Glue Data Catalog in
AWS). Query with DuckDB (local, jobs, API) and Athena (serverless in AWS).

## Alternatives considered
- **Snowflake / BigQuery / Redshift** — managed and powerful, but paid,
  vendor-specific, and oversized for this volume.
- **Plain Parquet on S3** — simplest, but no ACID upserts, schema evolution
  or snapshot history; corrections would mean rewriting files by hand.
- **PostgreSQL** — fine for small data, but not a lake; teaches less of the
  target skill set and needs an always-on instance.
- **Delta Lake** — comparable to Iceberg; Iceberg chosen for its native
  support in Athena/Glue and engine neutrality.

## Consequences
- Positive: near-zero storage/query cost, engine choice stays open
  (DuckDB, Athena, Spark read the same tables), time travel answers "what
  did this match look like before the correction?".
- Negative: more moving parts than a single database (catalog, table
  maintenance such as snapshot expiry and compaction).
- Follow-ups: Iceberg introduced in M2; table maintenance scheduled in M9.
