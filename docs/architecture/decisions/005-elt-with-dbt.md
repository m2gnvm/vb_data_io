# ADR-005: ELT: Python loads Bronze tables, dbt builds Silver and Gold

- **Status:** Accepted (supersedes the Python Silver layer from M2)
- **Date:** 2026-12-08

## Context
In the first M2 version, Python parsed Bronze HTML, applied business rules
(canonical IDs, team resolution for transfers, validation) and upserted
**Silver Iceberg tables**. dbt only built Gold. Two problems:

- Business logic was split between Python and SQL, so lineage was incomplete in dbt.
- The goal is to learn modern data modelling and later run on **Snowflake**,
  which is SQL-first. Python Silver code would not move with the models.

## Decision
Use **ELT**. Python does only what SQL cannot do; dbt does all transformations.

| Step | Tool | Output |
|---|---|---|
| Extract | Python crawler | Bronze HTML snapshots (`data/bronze/`) |
| Load | Python (`vbdata load`) | **Bronze Iceberg tables** (`bronze.plusliga_*`): pages parsed into rows *as the source has them*, append-only, every version, lineage columns |
| Transform: bronze | dbt views `brz_plusliga__*` | typed views; `_is_latest` marks the newest version of each page |
| Transform: silver | dbt models `silver_*` | canonical IDs, latest version, transfers, business rules; incremental for large tables; contract on `silver_matches` |
| Transform: gold | dbt models (dims, facts, bridges, SCD2, marts) | star schema and analytics |

Engines:
- **Locally**, dbt materializes Silver and Gold in **DuckDB**
  (`data/gold/vbdata.duckdb`). It reads Bronze Iceberg tables through the
  dbt-duckdb `iceberg` plugin.
- **In AWS (M4a)**, the same models run with `dbt-athena` and are materialized as Iceberg tables in S3.
- **On Snowflake (M4b)**, the same models run with `dbt-snowflake`. Bronze
  Iceberg tables can be read by Snowflake directly.

DuckDB stays the primary local engine. Spark is evaluated as an experiment in M9.

## Alternatives considered
- **Keep Silver in Python:** works, but logic is split across two languages,
  lineage is incomplete, and it doesn't port to Snowflake.
- **Load raw HTML into tables and parse in SQL:** not realistic. HTML parsing
  belongs in Python, with strict, tested parsers.
- **dbt writes Silver as Iceberg locally:** dbt-duckdb's Iceberg plugin reads
  but does not write, so local Silver/Gold live in DuckDB. This is a local
  limitation only.

## Consequences
- Positive: one lineage graph from Bronze tables to marts. All rules are in
  SQL and tested by dbt (139 nodes). Models port to Athena and Snowflake. The
  full history of every page is queryable in SQL (Bronze tables).
- Negative: locally, Silver has no Iceberg time travel. History lives in the
  append-only Bronze tables and in dbt snapshots instead (ADR-007).
  Incremental models must be rebuilt with `--full-refresh` after their logic changes.
- Python canonical Pydantic models are no longer on the pipeline path. They
  stay as documented contracts and for API response models (M5).
