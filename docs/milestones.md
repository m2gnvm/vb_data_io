# VBdata.io — Milestones

> What to build, in what order, and how to know each step is done.
> Stack details and reasons for each tool: [`tech_stack.md`](tech_stack.md).

Milestones are **outcome-based, not date-based**. Each one ends with
something that works end to end and can be shown in the README. Don't start
the next milestone until the current one's *Definition of done* holds.

| # | Milestone | Main outcome | New tech you learn |
|---|---|---|---|
| M0 | Foundation | Reproducible repo, source researched, contracts defined | uv, Ruff, pytest, pre-commit, Pydantic |
| M1 | First connector | Real PlusLiga data in Bronze, idempotent | HTTPX, tenacity, structlog |
| M2 | Local lakehouse | Bronze Iceberg tables + dbt Silver/Gold, queryable locally | PyIceberg, DuckDB, dbt (ELT, SCD2, snapshots) |
| M3 | Orchestration | Whole pipeline runs as Dagster assets with checks | Dagster, dagster-dbt |
| M4 | AWS lakehouse | Same pipeline on S3 + Glue + Athena, via Terraform | S3, Glue Catalog, Athena, Terraform, OIDC |
| M5 | Serving | Public dashboards and API | Evidence.dev, FastAPI, Lambda |
| M6 | Data science | Reproducible match-outcome predictions | scikit-learn, XGBoost, MLflow |
| M7 | AI assistant | Grounded Q&A over Gold data + MCP server | LLM APIs, sqlglot, LanceDB, MCP |
| M8 | Expansion & events | More sources, live/event-driven ingestion | SQS, Redpanda, (optional) dlt |
| M9 | Production maturity | Observable, documented, cost-reviewed platform | CloudWatch, Spark experiment, ADRs |

---

## M0 — Foundation

**Goal:** a clean, reproducible project and a clear understanding of the
first data source.

**Build:**
- Git repo `vbdata` with `uv` project (`pyproject.toml`, `uv.lock`), Python 3.12.
- Ruff, mypy, pytest, pre-commit configured; GitHub Actions CI running them.
- Lean folder structure: `src/vbdata/`, `tests/`, `docs/`, `data/` (gitignored).
- `docs/sources/plusliga.md`: what pages/endpoints exist, what data is
  available (fixtures, results, set scores, player stats), HTML vs JSON,
  rate limits, `robots.txt`, terms of use.
- Canonical Pydantic models: `Competition`, `Season`, `Team`, `Player`,
  `Match`, `MatchSet`, `PlayerMatchStats`.
- README with project goal and setup steps; ADR template + ADR-001 to ADR-004.

**Definition of done:**
- `git clone` → `uv sync` → `uv run pytest` passes on a fresh machine.
- CI is green.
- Source access method and usage terms documented.

---

## M1 — First connector (Bronze)

**Goal:** real historical PlusLiga data collected reliably and repeatably.

**Build:**
- `connectors/plusliga/`: HTTP client (HTTPX, timeouts, retries with
  tenacity, ≤ 1 request/second, custom User-Agent), parsers, source schemas.
- Crawl per season ([ADR-004](architecture/decisions/004-plusliga-player-stats-source.md)):
  1. schedule page → match IDs
  2. match pages → set scores, durations, venue, phase, round, MVP
  3. team season pages → rosters and player IDs
  4. player season pages → per-match player stats and career history
- Season → `tourId` mapping kept as config; find the first season that has
  per-match player tables (between 2004/05 and 2014/15).
- Bronze writer: raw HTML exactly as received, one file per page under
  `data/bronze/source=plusliga/entity=<x>/retrieved_date=<d>/…html`,
  plus a JSON metadata record: `source_name`, `source_record_id`, `entity_type`,
  `source_url`, `retrieved_at`, `ingestion_run_id`, `payload_checksum`,
  `schema_version`, `http_status`, `ingestion_status`.
- Parsers (HTML → source schemas → canonical models) tested on saved pages.
- Checksum-based change detection: unchanged payloads are skipped.
- CLI: `uv run vbdata ingest plusliga --season 2024`.
- Structured JSON logs (structlog) tagged with `ingestion_run_id`.
- Tests using saved sample payloads (fixtures), no network in unit tests.

**Definition of done:**
- At least one full historical season ingested.
- Running the command twice creates no duplicate logical records.
- A failed request is logged, visible, and retryable without corrupting state.
- Malformed payloads fail validation with a clear error.
- Reconciliation check passes for the ingested season: for every completed
  match and team, team points ≥ its players' points + the opponent's serve
  and attack errors (dbt test `assert_player_points_reconcile`).

---

## M2 — Local lakehouse (Bronze tables, Silver, Gold)

**Goal:** turn raw data into trustworthy, analytics-ready tables on a laptop,
using ELT: Python extracts and loads, dbt transforms (ADR-005).

**Build:**
- Local Iceberg catalog (PyIceberg SQL catalog on SQLite) and warehouse dir.
- `vbdata load`: parse Bronze HTML snapshots into **Bronze Iceberg tables**
  (`bronze.plusliga_*`), append-only, every version, lineage columns.
- dbt project (`dbt-duckdb`, Iceberg sources via the `iceberg` plugin):
  - `bronze`: typed views, `_is_latest` per page.
  - `silver`: canonical entities. Canonical IDs via macro + `id_overrides`
    seed (ADR-006), team resolution for mid-season transfers, incremental
    `silver_matches` / `silver_match_sets` / `silver_player_match_stats`,
    contract on `silver_matches`.
  - `gold`: `dim_competition`, `dim_season`, `dim_team`, `dim_player`,
    `dim_venue`, `dim_date`, bridges, `map_source_*`, `fct_match`, `fct_set`,
    `fct_player_match_stats`, SCD2 `dim_team_history` and
    `dim_player_history` (dbt snapshot), `mart_standings`, `mart_team_form`,
    `mart_player_season_stats`.
  - Seeds: competitions, season mapping, position mapping, ID overrides.
- dbt tests: unique, not_null, relationships, accepted_values, composite keys,
  business rules (set score, points reconciliation, SCD2 no overlaps).
- Metric definitions documented once, as macros, with zero-denominator handling.

**Definition of done:**
- `dbt build` passes locally and in CI (DuckDB target).
- A correction in a re-ingested page is appended to Bronze (old version kept)
  and reaches Silver through an incremental run.
- Example analytical queries in DuckDB (standings, top attackers) return
  sensible results.

---

## M3 — Orchestration ✅

**Goal:** the whole pipeline is one observable, schedulable graph.

**Built** (design in ADR-008, Dagster instead of Airflow):
- **Software-defined assets** from raw pages to marts:
  - `bronze/plusliga_pages`: partitioned by **season**. The nightly
    schedule `plusliga_nightly` (05:00 Warsaw, Sept–May) crawls the current
    season. A whole past season is a partition backfill in the UI.
  - `bronze/plusliga_*`: 8 Bronze Iceberg tables (one multi-asset). They
    update automatically when pages change, and skip when nothing is new.
  - every dbt seed, model and snapshot as an asset (`dagster-dbt`), linked to
    the Bronze tables through dbt sources and grouped by layer.
- **Declarative automation** (`vbdata_automation` sensor): each asset
  rebuilds when its upstream updates (`eager`) or when it is missing.
- **Asset checks:** every dbt test, plus freshness, row-count drop and null
  rates (`vbdata.quality`, stored in `ops.check_results`).
- **Alerts:** a run-failure sensor and failed checks write to
  `data/ops/alerts.jsonl` and an optional Slack webhook.
- Pools: `duckdb` (one writer) and `plusliga_http` (one crawl at a time).
- Definition tests in pytest: the code location loads, assets and sources
  are wired, checks are attached, pools are set, the schedule picks the right season.
- `docker-compose.yml`: Postgres + webserver + daemon. `uv run dagster dev`
  runs it without Docker.

**Definition of done:**
- ✅ `docker compose up` → crawl a season and build Bronze → Silver → Gold from an empty state.
- ✅ A whole past season can be backfilled from the UI.
- ✅ A failed check or run is clearly visible in the UI and triggers an alert.

---

## M4 — AWS lakehouse

**Goal:** the same pipeline running in AWS, infrastructure fully as code,
cost under control.

**Build:**
- **AWS Budgets alerts first** ($10 / $25).
- Terraform (`infrastructure/terraform/`, `dev` env first): S3 lake bucket
  with prefixes and lifecycle rules, Glue databases, IAM roles (least
  privilege), ECR repo, small VM for Dagster (~2 GB RAM, public subnet, no NAT),
  CloudWatch log groups.
- Switch Iceberg catalog to **Glue Data Catalog**; Bronze/Silver/Gold on S3.
- dbt `athena` target for Gold (Iceberg tables); keep `duckdb` target for CI.
- GitHub Actions with **OIDC**: build and push the Dagster image to ECR, deploy
  to the VM.
- Secrets in SSM Parameter Store / Secrets Manager.

**Definition of done:**
- `terraform apply` from scratch recreates the environment.
- Nightly schedule runs in AWS; tables are queryable in Athena **and** in
  local DuckDB pointed at S3.
- No long-lived AWS keys anywhere.
- Monthly cost estimate documented and within target.

---

## M5 — Serving: dashboards and API

**Goal:** people can explore the data.

**Build:**
- ✅ (local, before M4) **Evidence** site in `dashboards/`: standings and table
  race, teams (attack vs defence, skills per set), team pages (form, position
  by round, vs league average, players), player leaderboards and pages,
  matches and fixtures. Built by the Dagster asset `serving/dashboards` after
  every Gold update, served by nginx on :3001 (ADR-009).
- Hosting on S3 + CloudFront (only with synthetic or permitted data).
- **FastAPI** read API: `/competitions`, `/seasons/{id}/matches`,
  `/matches/{id}`, `/teams/{id}`, `/teams/{id}/form`, `/players/{id}/stats`.
  Pagination, response models, OpenAPI docs.
- Deploy API on **Lambda** (Mangum) behind a function URL or API Gateway
  HTTP API; it queries a compact Gold export (DuckDB/Parquet on S3).
- ✅ Dagster asset that rebuilds the dashboards after a Gold update (`serving/dashboards`).

**Definition of done:**
- Public dashboard URL and API URL in the README.
- API endpoints covered by tests; contract tests against Gold schemas.
- Dashboard numbers match the documented metric definitions.

---

## M6 — Data science: match outcome prediction

**Goal:** a reproducible, honest prediction pipeline.

**Build:**
- Point-in-time feature models (dbt/Polars): rolling win rate (last 10),
  rolling attack/serve/reception efficiency, head-to-head, rest days, home
  indicator — each computed only from matches **before** the target match.
- **Leakage tests:** assert every feature timestamp < match start.
- Time-based train/validation/test split by season.
- Models: naive baseline (home win rate) → logistic regression → XGBoost
  → probability calibration.
- Metrics: log loss, Brier score, ROC AUC, calibration plot.
- **MLflow** tracking (params, dataset version, metrics, artifacts in S3) and
  model registry.
- Dagster assets: `training_dataset`, `match_outcome_model`,
  `upcoming_match_predictions`; predictions shown in dashboard and API.

**Definition of done:**
- Training is reproducible from a pinned dataset version.
- Every model is compared to the baseline; results documented in
  `docs/ml/match_outcome.md`.
- Weekly predictions for upcoming fixtures are generated automatically.

---

## M7 — AI assistant

**Goal:** answer natural-language questions with grounded, verifiable data.

**Build:**
- **Metric catalog (YAML):** allowed tables/columns, metric formulas,
  descriptions, example questions.
- Text-to-SQL pipeline: intent → SQL generation (LLM via Bedrock or Claude
  API, behind a provider interface) → **sqlglot** validation (allow-list,
  read-only, forced `LIMIT`, timeout) → DuckDB read-only execution → answer
  with metric definition, season and source.
- Honest refusal for unsupported questions (e.g. data not available).
- **RAG** with **LanceDB** over metric docs, data dictionary and ADRs.
- **MCP server** exposing tools: `list_metrics`, `describe_table`,
  `query_gold`, `get_team_form`, `get_prediction`.
- Eval set (30–50 questions with expected SQL/results), run in CI with a
  pass-rate threshold. Log prompts, generated SQL and outcomes.

**Definition of done:**
- Assistant answers the blueprint's example questions correctly, citing
  scope and metric definitions.
- Malicious/invalid SQL is blocked (tested).
- MCP server usable from an MCP client (e.g. Claude Desktop).
- Eval pass rate tracked over time.

---

## M8 — Expansion and event-driven ingestion

**Goal:** prove the design scales to more sources and to live data.

**Build:**
- ✅ Second connector: **TAURON 1. Liga** (same PLS platform, so the
  connector is reused with a `League` config; own Bronze tables, assets and
  schedule). Identity resolution across sources: automatic player matches and
  reviewed team merges (ADR-010).
- ✅ Third PLS source: **TAURON Liga Kobiet** (women's top tier). Identity is
  matched only within one gender (ADR-010).
- Next connector: one international source (CEV Champions League or FIVB),
  using the same identity mechanism.
- Optionally migrate load logic to **dlt** if it reduces custom code.
- Local streaming lab: **Redpanda** in Docker; a replay producer that emits
  a historical match point-by-point; a consumer appending to an Iceberg
  `rally_events` table (only where the source really has point-by-point data).
- Cloud version: **SQS + Lambda** for live score updates during match days.

**Definition of done:**
- Adding a source requires no changes to Gold models.
- Cross-source players/teams map to the same canonical IDs (tested).
- A replayed match produces correct `fct_rally_event` and `fct_set` results.

---

## M9 — Production maturity

**Goal:** a platform someone else could operate.

**Build:**
- CloudWatch alarms on pipeline failures and stale data; alert to email.
- Runbooks: failed ingestion, source format change, backfill, cost spike.
- **Spark experiment:** re-implement one Silver job in PySpark against the
  same Iceberg tables; benchmark vs DuckDB; write ADR-005 conclusion.
- Iceberg table maintenance: snapshot expiry, compaction (scheduled asset).
- Security review: IAM least privilege, public endpoints, secrets.
- Cost review vs target; architecture diagram and ADRs up to date.
- README "tour": what the platform does, how to run it, links to live demo.

**Definition of done:**
- Another developer can clone, follow the README, and run the full local
  pipeline — and deploy dev to their own AWS account.
- All ADRs written; monthly cost within budget.

---

## Rules that apply to every milestone

- Get real data flowing before adding new tools.
- Never fabricate data (e.g. rally events from aggregate stats).
- Missing ≠ zero — handle missing statistics explicitly.
- Pipelines are idempotent; completed matches can still be corrected.
- Every new tool gets a reason in an ADR.
- Only claim on a CV what is actually built and working.
