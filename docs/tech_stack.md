# VBdata.io — Target Tech Stack

> The final shape of the platform: a **modern open lakehouse** that is
> cheap to run (target **~$5–30 / month**), built from tools that are in
> demand for Data Engineering + AI roles.

This document complements [`vbdata_technical_blueprint.md`](vbdata_technical_blueprint.md)
and supersedes its stack tables where they differ. The build order is in
[`milestones.md`](milestones.md).

---

## 1. Guiding principles

1. **Serverless or on-demand by default.** Nothing runs 24/7 except one
   small orchestration host.
2. **Open formats.** Data lives in S3 as JSON, Parquet and Apache Iceberg,
   so any engine (DuckDB, Athena, Spark) can read it. No vendor lock-in.
3. **Right-sized compute.** All of PlusLiga's history is likely tens of MB.
   Single-node engines (DuckDB, Polars) are the correct choice. Distributed
   tools are learned as deliberate experiments, not as core dependencies.
4. **Every tool has a job.** A technology is added when a milestone needs
   it, and its reason is recorded in an ADR.
5. **Local == cloud.** The same code runs on a laptop (DuckDB + local
   files) and on AWS (S3 + Glue + Athena). Only configuration changes.

---

## 2. Architecture

```text
External sources (PlusLiga, TAURON 1. Liga, CEV, FIVB, CSV)
        │
        │  Python connectors: HTTPX + Pydantic (+ optional dlt)
        ▼
┌───────────────────────────────────────────────────────────┐
│ BRONZE   s3://vbdata-lake/bronze/                          │
│          raw JSON, immutable, + ingestion metadata         │
└───────────────────────────────────────────────────────────┘
        │  Dagster assets (Python / Polars / DuckDB → PyIceberg)
        ▼
┌───────────────────────────────────────────────────────────┐
│ SILVER   Iceberg tables, registered in Glue Data Catalog   │
│          canonical entities, dedup, identity mapping       │
└───────────────────────────────────────────────────────────┘
        │  dbt (dbt-duckdb locally, dbt-athena in AWS)
        ▼
┌───────────────────────────────────────────────────────────┐
│ GOLD     facts & dimensions with documented grain          │
│          + metric definitions                              │
└───────────────────────────────────────────────────────────┘
        │
        ├──► Evidence.dev dashboards (static site)
        ├──► FastAPI on Lambda ──► MCP server / AI assistant
        └──► ML features → XGBoost → MLflow

Orchestration: Dagster (software-defined assets, declarative automation, dagster-dbt)
Infra: Terraform · CI/CD: GitHub Actions + OIDC · Monitoring: CloudWatch + Budgets
```

---

## 3. Stack by layer — and what each tool is used for

### 3.1 Ingestion

| Tool | Use case in VBdata.io |
|---|---|
| **Python 3.12 + uv** | Project and dependency management; reproducible environment via `uv.lock`. |
| **HTTPX** | HTTP client for source connectors: timeouts, retries, rate limiting, async when useful. |
| **Pydantic v2** | Two sets of schemas: *source* schemas (validate what PlusLiga returns) and *canonical* schemas (`Competition`, `Team`, `Match`, `Player`, …). Acts as the data contract at the system boundary. |
| **dlt (dltHub)** *(optional)* | Loading layer for connectors: incremental state, schema inference/evolution, write to filesystem/S3/DuckDB. Use it if hand-written load logic grows; keep extraction logic custom. |
| **tenacity** | Retry with exponential backoff for flaky sources. |

**Use case:** "Fetch all PlusLiga matches for season 2024/25, save every raw
response with checksum and run ID, re-run tomorrow and only pick up changes."

### 3.2 Storage and table format

| Tool | Use case |
|---|---|
| **Amazon S3** | Single storage layer for Bronze / Silver / Gold and ML artifacts. Lifecycle rules move old raw snapshots to cheaper storage classes. |
| **JSON** | Bronze format — exact copy of source payloads. |
| **Apache Iceberg** (via **PyIceberg**) | Silver and Gold table format. Gives ACID writes, `MERGE`/upserts, schema evolution and **time travel** — which directly solves "providers correct match statistics later" (you can see what a table looked like before a correction). |
| **AWS Glue Data Catalog** | Iceberg catalog in AWS: one place where Athena, DuckDB, Spark and dbt find tables. Free tier covers this project. |
| **PyIceberg SQL catalog (SQLite)** | Local Iceberg catalog, so the lakehouse works on a laptop without AWS. |

**Use case:** "A referee correction changes a set score from 25:23 to 26:24.
The Silver `matches` table is upserted; Iceberg keeps the old snapshot, and
an audit query shows both versions."

### 3.3 Compute / query engines

| Tool | Use case |
|---|---|
| **DuckDB** | Main engine: Bronze→Silver processing, local dbt target, ad-hoc analysis, API query engine, AI text-to-SQL target. Reads Parquet and Iceberg directly from S3. |
| **Polars** | DataFrame work in Python (normalization, feature engineering). Replaces pandas. |
| **Amazon Athena** | Serverless SQL over the lake in AWS; dbt-athena target for Gold. Pay per data scanned — cents for this volume. |
| **PySpark** *(learning experiment only)* | Run locally against the same Iceberg tables to re-implement one Silver job; compare with DuckDB in an ADR. |

### 3.4 Transformation

| Tool | Use case |
|---|---|
| **dbt Core** | All transformations (ELT, ADR-005): `bronze` (typed views) → `silver` (canonical, incremental) → `gold` (star schema, SCD2, snapshots, marts); seeds for lookup data. Tests (unique, not_null, relationships, accepted_values), docs, lineage. |
| **dbt-duckdb** | Local and CI target — whole dbt project runs with no cloud. |
| **dbt-athena** | AWS target; materializes Gold as Iceberg tables. |
| **sqlfluff** | SQL linting in CI. |

**Use case:** `fct_player_match_stats`, `dim_team`, `mart_team_form_last_10`,
with metric formulas (attack efficiency, positive reception %) defined once.

### 3.5 Orchestration

| Tool | Use case |
|---|---|
| **Dagster (OSS)** | **Software-defined assets** from raw pages to marts. Season **partitions** (backfill = select partitions), **declarative automation** (an asset rebuilds when its upstream updates), **asset checks**, schedules, sensors for alerts, **pools** for shared resources. `dagster dev` runs locally without Docker. Chosen over Airflow (ADR-008): asset-centric and about half the resources. |
| **dagster-dbt** | Every dbt model, seed and snapshot becomes a Dagster asset and every dbt test an asset check, linked to the Python Bronze assets through dbt sources: one lineage graph. |
| **Hosting** | One VM with Docker Compose: Postgres + `dagster-webserver` + `dagster-daemon` (the daemon also executes runs). About 2 GB RAM: a Hetzner 2–4 GB VPS (a few €/mo) or AWS t4g.small (~$12/mo, stop it outside the season). Public subnet, no NAT Gateway. **Not Dagster+ / MWAA** (managed orchestration is paid). |

### 3.6 Data quality and contracts

| Tool | Use case |
|---|---|
| **Pydantic** | Contract at ingestion: reject or quarantine malformed records. |
| **dbt tests** | Uniqueness, referential integrity, accepted values (positions `OH/OPP/S/MB/L`), sets-won consistent with set scores. |
| **Dagster asset checks** | Next to the dbt tests on each Gold asset: freshness ("no new PlusLiga match for 14 days during the season"), row-count drops, null rates (`vbdata.quality`, history in `ops.check_results`). Failed checks and failed runs alert to Slack. |

### 3.7 Serving: dashboards and API

| Tool | Use case |
|---|---|
| **Evidence (open-source framework)** | Dashboards as code (SQL + Markdown) in `dashboards/`, built into a static site by the Dagster asset `serving/dashboards` and served by nginx locally (S3 + CloudFront later). Pages: standings and table race, teams (skills vs league), team pages, player leaderboards and pages, matches and fixtures. Pinned versions (ADR-009). |
| **FastAPI** | Public read API: `/competitions`, `/matches/{id}`, `/teams/{id}/form`, `/players/{id}/stats`. OpenAPI docs out of the box. |
| **AWS Lambda** (+ Mangum, function URL or API Gateway HTTP API) | Runs FastAPI serverless. Queries a compact Gold export (DuckDB / Parquet in S3). Pay per request; free tier covers a portfolio project. |
| **Streamlit** *(optional)* | Quick internal tools (identity-resolution review, data-quality explorer). |

### 3.8 Machine learning

| Tool | Use case |
|---|---|
| **scikit-learn, XGBoost** | Match outcome model `P(home_team_wins)`: logistic regression baseline → XGBoost → calibration. |
| **dbt + Polars** | Point-in-time features (rolling form, efficiencies, rest days, head-to-head) computed only from data available before the match. |
| **MLflow** | Experiment tracking and model registry; backend local/SQLite, artifacts in S3. |
| **Dagster** | Training and batch prediction assets; weekly predictions for upcoming fixtures, rebuilt automatically when the Gold features update. |

### 3.9 AI

| Tool | Use case |
|---|---|
| **LLM via Amazon Bedrock or Claude API** | Behind a small provider-agnostic interface. |
| **Metric catalog (YAML)** | Semantic layer: allowed tables, columns, metric formulas and descriptions fed to the LLM. |
| **sqlglot** | Parse generated SQL, enforce allow-list of tables/columns, block DDL/DML, inject `LIMIT`. |
| **DuckDB (read-only)** | Executes validated queries against Gold. |
| **MCP server** (Python MCP SDK) | Exposes tools such as `list_metrics`, `query_gold`, `get_team_form` so any MCP client (Claude Desktop, IDEs) can query VBdata.io. |
| **LanceDB** | Embedded vector store (files on S3) for RAG over metric docs, data dictionary and scouting reports. |
| **Eval suite (pytest)** | Fixed questions with expected SQL / answers, run in CI. |

**Use case:** "Which outside hitters had the best attack efficiency in
PlusLiga 2024/25 (min. 100 attempts)?" → validated SQL → answer with metric
definition, season and source cited.

### 3.10 Event-driven / live data (later)

| Tool | Use case |
|---|---|
| **Redpanda (Docker, local)** | Kafka-compatible broker to learn streaming: replay a match point-by-point as events. |
| **Amazon SQS + Lambda** | Cloud version: live score updates queued and appended to an Iceberg `rally_events` table. No always-on cluster. |

### 3.11 Infrastructure, CI/CD, observability

| Tool | Use case |
|---|---|
| **Terraform** | All AWS resources: S3 buckets, Glue databases, IAM roles, Lambda, ECR, VM, CloudWatch alarms, Budgets. `dev` and `prod` environments. |
| **Docker** | Platform image (Dagster + project code + dbt, from `uv.lock`) and API image. |
| **Amazon ECR** | Image registry. |
| **GitHub Actions + OIDC** | CI: ruff, mypy, pytest, sqlfluff, `dbt build` on DuckDB, AI eval. CD: build/push images, deploy Lambda, sync the image to the Dagster host. No long-lived AWS keys. |
| **pre-commit** | Ruff, formatting and basic checks before each commit. |
| **AWS Secrets Manager / SSM Parameter Store** | API keys (LLM, third-party data). Parameter Store standard tier is free. |
| **CloudWatch** | Logs from Lambda/VM, alarms on failures. |
| **structlog** | Structured JSON logs with `ingestion_run_id`. |
| **AWS Budgets** | Billing alerts at $10 and $25 — set up on day one of AWS work. |

---

## 4. Cost guardrails

**Expected monthly cost:** ~$5–30 (mostly the Dagster VM; S3, Glue
Catalog, Athena, Lambda and CloudFront are cents or free tier at this scale).

**Avoid — these quietly cost money:**

| Avoid | Why | Use instead |
|---|---|---|
| NAT Gateway | ~$33/mo just to exist | Public subnet + security groups, VPC endpoints for S3 |
| Application Load Balancer | ~$16+/mo | Lambda function URL / API Gateway HTTP API / CloudFront |
| RDS | Always-on instance | Postgres in Docker on the Dagster VM; SQLite for MLflow |
| Always-on Fargate services | Billed per second, 24/7 | Lambda, or scheduled tasks |
| Glue ETL jobs, EMR | Per-minute billing with minimums | DuckDB / Polars in Dagster assets |
| MWAA, Dagster+, Redshift, MSK, OpenSearch | Expensive managed services | Self-hosted Dagster, Athena/DuckDB, SQS/Redpanda, LanceDB |
| Databricks / Snowflake | Overkill and paid | Iceberg + DuckDB + Athena |

---

## 5. Skills this stack demonstrates

| Area | Evidence |
|---|---|
| Lakehouse design | Medallion layers on S3 + Iceberg + Glue Catalog |
| Ingestion | Idempotent, incremental connectors with contracts and lineage metadata |
| Modelling | dbt with explicit grain, tests, docs, metrics |
| Orchestration | Dagster software-defined assets, declarative automation, partition backfills, dbt via dagster-dbt, asset checks |
| Multi-engine | Same tables read by DuckDB, Athena and (experiment) Spark |
| Serverless | Lambda API, Athena, SQS |
| MLOps | Point-in-time features, time-based validation, MLflow |
| Applied AI | Guarded text-to-SQL, RAG, MCP server, automated evals |
| Platform | Terraform, OIDC CI/CD, observability, cost control |

---

## 6. Decisions to record as ADRs

- ADR-001: Open lakehouse on S3 + Iceberg instead of a warehouse
- ADR-002: Medallion architecture (Bronze / Silver / Gold)
- ADR-003: Self-hosted Airflow (LocalExecutor) instead of MWAA (superseded by ADR-008)
- ADR-004: PlusLiga per-match player stats from player season pages
- ADR-005: ELT: Python loads Bronze tables, dbt builds Silver and Gold; DuckDB local engine (written)
- ADR-006: Canonical IDs and the source ID crosswalk (written)
- ADR-007: Handling source corrections and history (written)
- ADR-008: Dagster for orchestration: assets, dbt as assets, one DuckDB writer (written)
- ADR-009: BI dashboards with Evidence (open-source framework), built by Dagster (written)
- ADR-010: More leagues as separate sources, one identity across them (written)
- ADR-011: Restricting LLM-generated SQL
- ADR-012: Serverless serving (Lambda) instead of Fargate + ALB
- ADR-013: Data licensing and what may be published (see `docs/sources/plusliga.md`)
