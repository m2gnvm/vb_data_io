# ADR-008: Dagster for orchestration: software-defined assets, dbt as assets, one DuckDB writer

- **Status:** Accepted (supersedes ADR-003)
- **Date:** 2026-12-09

## Context
ADR-003 chose Airflow 3 because the author already knew it. M3 was first
built and verified with Airflow 3.4 + Astronomer Cosmos. Running it showed
the costs for this project:
- **Footprint:** four containers (api-server, scheduler, dag-processor,
  Postgres) and about 4 GB RAM for one nightly job.
- **Ceremony:** around 110 Cosmos tasks per transform run, pools, an init container.
- **Model mismatch:** the pipeline is a chain of *data* (pages → Bronze
  tables → dbt models). Airflow needed assets bolted onto tasks to express that.

The project is single-node, asset-shaped and built for learning modern data
engineering. Since the Airflow version was never committed, switching cost
nothing in history.

## Decision
Use **Dagster** (OSS, 1.13), self-hosted with Docker Compose: Postgres,
`dagster-webserver` and `dagster-daemon`. The daemon also executes runs
(default run launcher). For development, `uv run dagster dev` needs no Docker.

**Assets, not tasks:**

| Asset(s) | How it's built | When it runs |
|---|---|---|
| `bronze/plusliga_pages` (partitioned by **season**) | crawler → Bronze HTML | `plusliga_nightly` schedule (05:00 Warsaw, Sept–May), or a backfill of chosen partitions in the UI |
| `bronze/plusliga_*` (8 tables, one multi-asset) | loader → Bronze Iceberg tables | automatically when any season's pages update |
| dbt seeds, `bronze/brz_*`, `silver/*`, `snapshots/*`, `gold/*` | `dagster-dbt`: one asset per dbt node, `dbt build` for the selected nodes | automatically when upstream updates, or when missing |
| asset checks | every dbt test, plus `vbdata.quality` (freshness, row counts, null rates) | after the assets they check |

- **Declarative automation** replaces DAG wiring. `vbdata_automation`, a sensor
  that is on by default, evaluates each asset's condition every 30 s:
  - Bronze tables use `eager()` without "all deps present", so they don't
    wait for all 27 season partitions.
  - dbt assets use `eager()`, plus *build if missing* (missing, deps present,
    not in progress, and the last attempt didn't fail).
- **No-op nights stop early:** the Bronze multi-asset has skippable outputs.
  When nothing new was loaded it materializes nothing, so dbt doesn't run.
- **dbt sources = Python assets:** the translator maps the dbt source
  `bronze_lake.plusliga_x` to the Dagster asset `bronze/plusliga_x`, so lineage
  is one graph from HTML pages to marts. Asset keys carry the dbt schema
  (`silver/…`, `gold/…`) and groups match layers.
- **Pools** (instance config `concurrency.pools.default_limit: 1`):
  - `duckdb` for dbt and the quality checks (DuckDB has one writer);
  - `plusliga_http` for crawls (one season at a time, ≤ 1 request/s).
  - At most 3 concurrent runs.
- **Alerts:** `alert_on_run_failure` (run-failure sensor) for failed runs,
  and the quality checks themselves for a failed check. Both go through
  `vbdata.orchestration.alerts`: log, `data/ops/alerts.jsonl`, and an
  optional Slack webhook (`VBDATA_ALERT_WEBHOOK_URL`). A failed check is
  red on the asset but doesn't fail the run, because data problems and code
  failures are different signals.
- **One environment:** Dagster, dagster-dbt, dbt and `vbdata` come from the
  same `uv.lock` (group `orchestration`) in CI, locally and in the image.
- **Manifest:** the code location runs `dbt parse` on load if
  `target/manifest.json` is missing or older than any dbt project file.
- **Catch-up:** automation only reacts to *new* upstream updates. If dbt
  fails after Bronze was loaded (e.g. a DuckDB lock held by DBeaver), the next
  load finds nothing new and dbt would stay behind. So the dbt step and the
  checks retry 3 times (1, 2, 4 min), and the `transform_nightly` schedule
  (06:00, on by default) runs every dbt asset daily. Incremental Silver
  processes only Bronze pages loaded since its last run, so the catch-up is
  cheap and always complete: event-driven plus a periodic reconcile.
- **Read copy:** DuckDB allows one writer *or* several read-only processes.
  An open DBeaver connection, even read-only, blocks dbt. The asset
  `serving/duckdb_read_copy` publishes `vbdata_read.duckdb` after each Gold
  update (`COPY FROM DATABASE` into a temp file, then an atomic rename). People
  and tools read the copy, and only the pipeline touches `vbdata.duckdb`.
- **Paths:** `./data` is mounted at the same absolute path as on the host,
  because the local Iceberg SQL catalog stores absolute paths. This is a
  local-only constraint that S3 removes.

## Alternatives considered
- **Keep Airflow 3 + Cosmos (built and verified first):** familiar and in
  demand, but about twice the resources and a task-centric model with assets
  added on top. Still a good choice for task-heavy or polyglot workflows.
- **Dagster+ (managed):** hosted UI and alerting, but paid beyond the trial.
  OSS covers this scale.
- **Separate code-server container (gRPC):** the production pattern for many
  code locations. With one code location, loading the module directly in
  the webserver and daemon is simpler.
- **Prefect:** also lightweight, but flow-centric rather than asset-centric,
  with a weaker dbt integration.

## Consequences
- Positive:
  - one asset graph from raw pages to marts, with dbt tests and custom checks on the same assets;
  - backfills are a partition selection;
  - three containers, about 2 GB RAM;
  - a full dbt build is one process (about 1 minute) instead of about 110 tasks;
  - local development without Docker.
- Negative:
  - Dagster is less common in job ads than Airflow;
  - automation conditions take learning (`eager` alone never builds seeds);
  - a failed check doesn't fail the run, so alerts come from the check itself.
- Follow-ups: in M4 the same definitions point at S3 / Athena through
  environment variables. On Athena or Snowflake the `duckdb` pool can go.
