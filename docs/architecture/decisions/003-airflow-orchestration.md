# ADR-003: Self-hosted Apache Airflow (LocalExecutor) for orchestration

- **Status:** Accepted
- **Date:** 2026-12-03

## Context
The pipeline (ingest → Silver → dbt → ML) needs schedules, retries,
backfills by season and visible failures. Budget is ~$5–30/month. The author
already knows Airflow.

## Decision
Use **Apache Airflow 3**, self-hosted with Docker Compose (api-server,
scheduler, dag-processor, Postgres) and the **LocalExecutor**. Use modern
features: TaskFlow API, asset-aware scheduling, dynamic task mapping, and
**Astronomer Cosmos** to run dbt models as individual tasks.

## Alternatives considered
- **Dagster** — asset-first and lighter (~2 GB RAM vs ~4 GB), but would mean
  relearning orchestration for a saving of a few €/month.
- **Amazon MWAA** — managed Airflow, but costs hundreds of $/month.
- **Celery/Kubernetes executors** — unnecessary at this scale.
- **Cron / GitHub Actions only** — free, but no backfills, lineage or UI.

## Consequences
- Positive: leverages existing skills; Airflow is the most requested
  orchestrator in job ads; Cosmos gives per-model dbt visibility.
- Negative: needs a ~4 GB VM (Hetzner VPS or t4g.medium).
- Follow-ups: local Docker Compose in M3; VM via Terraform in M4.
