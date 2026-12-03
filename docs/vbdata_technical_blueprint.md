# VBdata.io

## Technical Architecture & Implementation Blueprint

**Project:** VBdata.io\
**Tagline:** Turn every rally into intelligence.\
**Focus:** Polish and international volleyball\
**Primary cloud:** AWS\
**Career focus:** Data Engineering + AI\
**Approach:** Local-first, cloud-ready, incremental delivery

**Product identity:** VBdata.io  
**Tagline:** Turn every rally into intelligence.  
**Product modules:** VBdata Core · VBdata Analytics · VBdata Intelligence · VBdata Predict · VBdata API


------------------------------------------------------------------------

## 1. Executive summary

VBdata.io is a cloud-native volleyball data intelligence platform. It
collects data from Polish and international competitions, standardizes
it into a consistent data model, makes it available for analytics, and
progressively adds machine learning and AI-powered analysis.

The project is designed as a long-term portfolio product rather than a
one-off notebook. It should demonstrate the ability to design, build,
deploy, secure, test, and operate a modern data platform.

### Product goals

1.  Collect match, team, player, competition, and (where available) set-
    and rally-level data.
2.  Build reliable, repeatable ingestion pipelines with source lineage
    and data quality checks.
3.  Store raw and curated data in a cloud data lake.
4.  Transform data into analytics-ready models.
5.  Deliver dashboards and APIs for exploring teams, players, matches,
    and competitions.
6.  Develop predictive models using historical data.
7.  Add an AI assistant that answers questions using governed, traceable
    data.

### Target users

-   **Fans:** Explore competitions, match history, rankings, players,
    and trends.
-   **Analysts and coaches:** Compare teams and players, investigate
    opponent tendencies, and prepare scouting reports.
-   **Platform operators:** Monitor data freshness, ingestion failures,
    quality checks, and pipeline health.

### Initial competition scope

Start with: - Poland: PlusLiga - International: one competition with
accessible, permitted historical data, such as a CEV or FIVB competition

Expand later to Tauron Liga, Polish national teams, CEV Champions
League, European Championships, Volleyball Nations League, and World
Championships.

**Important:** These are target domains, not guarantees that each source
provides a free API or equivalent statistical coverage. Verify source
availability, terms of use, licensing, and redistribution rights before
building a dependency on it.

------------------------------------------------------------------------

## 2. Product scope and phased features

  -----------------------------------------------------------------------
  Priority                Feature                 Description
  ----------------------- ----------------------- -----------------------
  P0                      Competition and match   Competition, season,
                          database                team, match, result

  P0                      Data ingestion          Repeatable connectors,
                                                  raw snapshots, metadata

  P0                      Data quality            Schema checks,
                                                  uniqueness, referential
                                                  integrity

  P0                      Analytics model         Curated team, player,
                                                  match and competition
                                                  tables

  P1                      Dashboards              Match, team, player and
                                                  competition views

  P1                      Predictive analytics    Match outcome
                                                  probabilities and
                                                  performance trends

  P1                      AI assistant            Natural-language
                                                  questions over governed
                                                  analytics

  P2                      Live match ingestion    Event-driven updates
                                                  and point-by-point data

  P3                      Video analysis          Computer vision,
                                                  player/ball tracking,
                                                  rally analysis
  -----------------------------------------------------------------------

Build P0 end to end before adding P1 features. Treat live ingestion and
video analysis as later research tracks.

------------------------------------------------------------------------

## 3. Recommended technology stack

The guiding principle is to choose technologies for a clear
architectural reason, not to maximize the number of tools in the
repository.

  Area                     Initial choice                      Later / optional
  ------------------------ ----------------------------------- ------------------------------------
  Language                 Python, SQL                         ---
  Python tooling           uv, Pydantic, pytest, Ruff          mypy, pre-commit
  Ingestion                HTTPX, source-specific connectors   SQS for decoupling
  Raw storage              Local files, then Amazon S3         ---
  File format              JSON for raw, Parquet for curated   ---
  Local query engine       DuckDB                              Amazon Athena
  Catalog                  Simple metadata initially           AWS Glue Data Catalog
  Transformations          dbt Core                            dbt with larger warehouse patterns
  Orchestration            Dagster locally                     Dagster on ECS Fargate
  Processing               Python and DuckDB                   PySpark / AWS Glue
  Table format             Parquet initially                   Apache Iceberg
  Quality                  Pydantic, pytest, dbt tests         Soda or Great Expectations
  Cloud                    AWS                                 ---
  Containers               Docker                              ECS Fargate
  Infrastructure as code   Terraform                           ---
  CI/CD                    GitHub Actions                      ---
  ML                       scikit-learn, XGBoost               MLflow
  AI                       LLM + controlled text-to-SQL        RAG, Bedrock, vector search
  API                      FastAPI                             ---
  Frontend                 Streamlit                           React, if justified
  Observability            Structured logs                     CloudWatch metrics and alarms

### Recommended progression

1.  Local Python + JSON + Parquet + DuckDB.
2.  Add dbt and Dagster.
3.  Move storage to S3 and query with Athena.
4.  Add Glue Catalog and ECS Fargate deployment.
5.  Introduce Iceberg when schema evolution, updates, or
    table-management needs justify it.
6.  Introduce PySpark only when data volume or processing complexity
    justifies distributed processing.
7.  Add Kafka or SQS when there is a genuine event-driven use case.

For a personal project, this progression keeps complexity and AWS costs
manageable.

------------------------------------------------------------------------

## 4. High-level architecture

``` text
External sources
  PlusLiga / Tauron Liga / CEV / FIVB / permitted APIs / CSV
                         |
                         v
              Python source connectors
                         |
                         v
              Pydantic validation
                         |
                         v
                Dagster orchestration
                         |
                         v
                 BRONZE - raw data
                S3 / immutable snapshots
                         |
                         v
                SILVER - standardized
          normalized entities / deduplication
                         |
                         v
                dbt transformations
                         |
                         v
                 GOLD - analytics
             curated facts and dimensions
                         |
              +----------+-----------+
              |          |           |
              v          v           v
          Dashboards     ML       AI assistant
              |          |           |
              +----------+-----------+
                         |
                         v
                 FastAPI / application
```

### Data layer responsibilities

**Bronze --- raw** - Preserve source payloads with minimal
modification. - Store source name, extraction timestamp, run ID,
checksum, and schema version. - Prefer immutable snapshots so historical
source changes can be investigated. - Partition by source, entity, and
retrieval date where useful.

**Silver --- standardized** - Normalize source-specific payloads into
canonical schemas. - Resolve team and player identities. - Standardize
dates, time zones, competition names, and status values. - Deduplicate
records and validate relationships. - Preserve source identifiers and
lineage.

**Gold --- analytics-ready** - Publish facts and dimensions with
documented grain. - Implement reusable business metrics. - Support
dashboards, ML feature generation, and AI queries. - Track data
freshness and metric definitions.

------------------------------------------------------------------------

## 5. Data sources and ingestion strategy

Potential sources to investigate:

  -----------------------------------------------------------------------
  Source                  Candidate data          Notes
  ----------------------- ----------------------- -----------------------
  PlusLiga                Fixtures, results,      First Polish source to
                          teams, player           investigate
                          statistics

  Tauron Liga             Fixtures, results,      Add after first
                          teams, player           connector
                          statistics

  CEV                     European competitions   Check coverage and
                          and results             access method

  FIVB                    International           Check historical depth
                          competitions and        and terms
                          results

  Manual CSV              Selected player/match   Useful fallback for a
                          statistics              prototype

  Third-party sports data Fixtures, scores, event Evaluate cost,
  API                     statistics              licensing, and coverage
  -----------------------------------------------------------------------

Useful starting websites: - PlusLiga: https://www.plusliga.pl/ - Tauron
Liga: https://www.tauronliga.pl/ - CEV: https://www.cev.eu/ - FIVB:
https://www.fivb.com/

A third-party API may be useful, but verify pricing, historical
coverage, update frequency, and data redistribution rights before
selecting it.

### Connector design

Each connector should: 1. Retrieve data from one source. 2. Preserve the
original response in Bronze. 3. Validate the source payload against a
source-specific schema. 4. Map it to canonical internal entities. 5.
Emit structured logs and ingestion metadata. 6. Support retries, rate
limits, and clear failure states. 7. Be testable using saved sample
payloads.

Keep source-specific code inside its connector. The downstream model
should not need to know whether a record came from PlusLiga, CEV, or a
CSV import.

### Ingestion metadata

Capture at least: - `source_name` - `source_record_id` - `entity_type` -
`retrieved_at` - `ingestion_run_id` - `payload_checksum` -
`schema_version` - `http_status` (where applicable) -
`ingestion_status` - source URL or endpoint identifier, where permitted

### Incremental loading

-   Prefer source modification timestamps or updated-since endpoints
    when available.
-   Otherwise compare payload checksums.
-   Insert new records and update changed records.
-   Preserve raw snapshots so corrections can be audited.
-   Do not assume completed matches are immutable; providers may correct
    statistics later.
-   Make pipeline runs idempotent.

### Identity resolution

External sources may represent the same person or team with different
names and identifiers. Maintain crosswalk tables such as:

-   `map_source_team_id`
-   `map_source_player_id`

Map external IDs to stable internal IDs. Preserve source names and
identifiers for traceability. Do not merge people solely because their
names look similar; use additional evidence such as team, season,
nationality, position, and source IDs.

------------------------------------------------------------------------

## 6. Canonical data model

Use a dimensional model with explicit grain. Do not place every
statistic in one wide match table.

### Dimensions and bridges

  -----------------------------------------------------------------------
  Model                               Grain / purpose
  ----------------------------------- -----------------------------------
  `dim_competition`                   One row per competition

  `dim_season`                        One row per season

  `dim_team`                          One row per canonical team

  `dim_player`                        One row per canonical player

  `dim_venue`                         One row per venue

  `dim_date`                          One row per calendar date

  `bridge_team_season`                One team participating in one
                                      season

  `bridge_player_team_season`         One player's roster membership in a
                                      team/season

  `map_source_team_id`                One source-to-canonical team
                                      mapping

  `map_source_player_id`              One source-to-canonical player
                                      mapping
  -----------------------------------------------------------------------

### Fact tables

#### `fact_match`

**Grain:** one row per match.

Suggested columns: - `match_id` - `competition_id` - `season_id` -
`home_team_id` - `away_team_id` - `venue_id` - `match_date` - `status` -
`home_sets_won` - `away_sets_won` - `winner_team_id` - `source_id` -
`last_updated_at`

#### `fact_set`

**Grain:** one row per set in a match.

Suggested columns: - `set_id` - `match_id` - `set_number` -
`home_points` - `away_points` - `winner_team_id`

#### `fact_player_match_stats`

**Grain:** one player per match (and team representation, if needed).

Suggested columns: - `match_id` - `player_id` - `team_id` -
`attack_attempts` - `attack_kills` - `attack_errors` - `service_aces` -
`serve_errors` - `block_points` - `reception_attempts` -
`positive_receptions` - `source_id`

#### `fact_rally_event` --- advanced

**Grain:** one event within a rally.

Suggested columns: - `event_id` - `match_id` - `set_id` -
`rally_number` - `event_sequence` - `player_id` (nullable if unknown) -
`team_id` - `action_type` - `outcome` - `event_timestamp` (if available)

Only create rally-event records when the source actually provides
point-by-point or event-level data. Do not fabricate events from
aggregate match statistics.

### Example relationships

``` text
dim_competition 1---* dim_season
dim_season      1---* fact_match
dim_team        1---* fact_match (home role)
dim_team        1---* fact_match (away role)
fact_match      1---* fact_set
fact_match      1---* fact_player_match_stats
dim_player      1---* fact_player_match_stats
fact_set        1---* fact_rally_event
dim_player      1---* fact_rally_event
```

### Volleyball positions

Use controlled values: - `OH` --- Outside hitter - `OPP` --- Opposite -
`S` --- Setter - `MB` --- Middle blocker - `L` --- Libero

Allow unknown or source-specific values during ingestion, then map them
to canonical values where evidence supports it.

### Metric definitions

Keep metric formulas and definitions in a documented metrics layer.
Definitions can differ between data providers, so preserve the
provider's definition and document the canonical VBdata.io definition.

**Attack efficiency**

`(attack_kills - attack_errors) / attack_attempts`

**Serve efficiency (one possible definition)**

`(service_aces - serve_errors) / serve_attempts`

**Positive reception percentage**

`positive_receptions / reception_attempts`

Handle zero denominators and missing values explicitly. Do not treat
missing statistics as zero without a justified rule.

------------------------------------------------------------------------

## 7. Repository structure

Recommended monorepo:

``` text
vbdata/
├── README.md
├── pyproject.toml
├── uv.lock
├── .env.example
├── .gitignore
│
├── docs/
│   ├── architecture/
│   │   ├── system-architecture.md
│   │   ├── data-flow.md
│   │   └── decisions/
│   ├── data-dictionary/
│   ├── metrics/
│   └── sources/
│
├── ingestion/
│   ├── connectors/
│   │   ├── plusliga/
│   │   ├── tauron_liga/
│   │   ├── cev/
│   │   └── fivb/
│   ├── clients/
│   ├── schemas/
│   ├── normalizers/
│   └── tests/
│
├── orchestration/
│   ├── definitions.py
│   ├── assets/
│   ├── schedules/
│   └── sensors/
│
├── transformations/
│   └── dbt_vbdata/
│       ├── models/
│       │   ├── staging/
│       │   ├── intermediate/
│       │   └── marts/
│       ├── macros/
│       ├── tests/
│       └── dbt_project.yml
│
├── analytics/
│   ├── metrics/
│   ├── notebooks/
│   └── reports/
│
├── ml/
│   ├── features/
│   ├── training/
│   ├── evaluation/
│   ├── inference/
│   └── experiments/
│
├── ai/
│   ├── retrieval/
│   ├── agents/
│   ├── prompts/
│   └── evaluation/
│
├── api/
│   ├── routes/
│   ├── services/
│   └── main.py
│
├── frontend/
│   └── streamlit_app/
│
├── infrastructure/
│   └── terraform/
│       ├── modules/
│       └── environments/
│           ├── dev/
│           └── prod/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── end_to_end/
│
└── .github/
    └── workflows/
        ├── ci.yml
        ├── deploy-dev.yml
        └── deploy-prod.yml
```

Keep the first version lean. Add directories when their corresponding
capability is actually implemented.

------------------------------------------------------------------------

## 8. AWS infrastructure and deployment

### AWS service mapping

  -----------------------------------------------------------------------
  Service                             Responsibility
  ----------------------------------- -----------------------------------
  Amazon S3                           Bronze, Silver, and Gold storage

  AWS Glue Data Catalog               Table metadata and schema catalog

  Amazon Athena                       SQL analytics over lake data

  Amazon ECS Fargate                  Run containerized services and jobs

  Amazon ECR                          Docker image registry

  Amazon RDS PostgreSQL               Dagster metadata and application
                                      metadata, when needed

  Amazon EventBridge                  Scheduled triggers

  AWS Secrets Manager                 API keys and secrets

  Amazon CloudWatch                   Logs, metrics, and alarms

  AWS IAM                             Identity and permissions

  Amazon SQS                          Decoupled ingestion jobs, later
  -----------------------------------------------------------------------

### Deployment stages

**Stage 1 --- Local** - Docker Compose where useful. - Local JSON and
Parquet files. - DuckDB. - Dagster development environment. - dbt. -
Streamlit. - One documented command sequence to run tests and a sample
pipeline.

**Stage 2 --- AWS development** - S3 buckets and prefixes. - Glue
Catalog and Athena. - Container images in ECR. - ECS Fargate tasks for
scheduled work. - Secrets Manager and IAM roles. - CloudWatch logs and
alarms. - Terraform-managed infrastructure.

**Stage 3 --- Public application** - FastAPI backend. - Streamlit
frontend initially, or React if there is a clear need. - ECS Fargate. -
Application Load Balancer and HTTPS. - Authentication and
authorization. - Monitoring, backups, and operational documentation.

### Terraform layout

``` text
infrastructure/terraform/
├── modules/
│   ├── s3/
│   ├── ecs/
│   ├── iam/
│   ├── networking/
│   └── monitoring/
└── environments/
    ├── dev/
    └── prod/
```

### CI/CD

Use GitHub Actions: 1. Run formatting, linting, and unit tests. 2.
Validate dbt models and tests. 3. Build Docker images. 4. Authenticate
to AWS using GitHub OIDC federation. 5. Push images to ECR. 6. Update
ECS task definitions. 7. Deploy to development. 8. Run integration
tests. 9. Promote to production after approval.

Avoid long-lived AWS access keys in GitHub secrets. Use OIDC federation
and least-privilege IAM roles.

### Cost controls

For a personal project: - Begin locally and deploy only what is
needed. - Use S3 for persistent data. - Use Athena for occasional
analytical queries. - Run ECS tasks on demand where possible. - Avoid
always-on Kafka or Spark clusters. - Avoid oversized RDS instances. -
Configure AWS Budgets and billing alerts. - Apply S3 lifecycle policies
where appropriate. - Review logs, storage, NAT Gateway, and
data-transfer costs.

------------------------------------------------------------------------

## 9. Analytics and data science

### Project A --- Match outcome prediction

Target:

`P(home_team_wins)`

Potential pre-match features: - Home team's win rate over its previous
10 matches. - Away team's win rate over its previous 10 matches. -
Recent attack efficiency. - Recent serve efficiency. - Recent reception
performance. - Head-to-head history. - Rest days. - Home-court
indicator.

Suggested model progression: 1. Logistic Regression baseline. 2. Random
Forest. 3. XGBoost. 4. Probability calibration.

Use time-based train/test splits. Every feature must reflect information
available before the match. Avoid leakage from match results or
statistics that were not known at prediction time.

Evaluate with appropriate metrics such as log loss, Brier score, ROC
AUC, and calibration plots. Compare against simple baselines.

### Project B --- Player performance analysis

Create position-specific comparisons for: - Attack efficiency. -
Reception quality. - Serve contribution. - Blocking. - Consistency
across matches.

Do not compare players in different positions using one unadjusted
score. Account for playing time, attempts, role, and sample size.

### Project C --- Opponent weakness detection

Generate evidence-based summaries from historical data, such as: -
Performance against strong serving teams. - Reception trends. - Attack
efficiency by rotation or set, if source data supports it. - Changes in
performance across recent matches.

The system must distinguish measured facts from hypotheses. Do not
generate claims unsupported by the available data.

### ML lifecycle

Use MLflow to track: - Model parameters. - Training dataset version. -
Feature definitions. - Evaluation metrics. - Model artifacts. - Model
versions.

------------------------------------------------------------------------

## 10. AI assistant

Example questions: - Which Polish outside hitters have the highest
attack efficiency this season? - Compare two teams over their last ten
matches. - How has a team's reception changed over the season? - Which
players have improved most compared with the previous season? - What are
the next opponent's statistically supported weaknesses?

### Recommended architecture

``` text
User question
    |
    v
LLM intent interpretation
    |
    v
Metric catalog / semantic definitions
    |
    v
SQL generation
    |
    v
SQL parsing and policy validation
    |
    v
Read-only query against Gold data
    |
    v
Result validation and formatting
    |
    v
Answer with metric definitions and evidence
```

### Guardrails

-   Use read-only database permissions.
-   Allowlist approved tables and columns.
-   Parse and validate SQL before execution.
-   Restrict query duration and result size.
-   Prevent access to sensitive infrastructure metadata.
-   Include source, season, and metric definitions in answers.
-   Log prompts, generated queries, and outcomes appropriately.
-   Build a fixed evaluation set of questions with expected SQL/results.

Use RAG for documentation, metric definitions, and scouting reports. Use
SQL for structured statistical questions. These are complementary
capabilities, not interchangeable ones.

Amazon Bedrock is one possible managed model option, but keep the LLM
interface abstract so the application is not locked to one provider.

------------------------------------------------------------------------

## 11. Implementation roadmap

The roadmap is milestone-based rather than deadline-based. It is
suitable for a long-term side project.

  -----------------------------------------------------------------------
  Milestone               Main work               Definition of done
  ----------------------- ----------------------- -----------------------
  M0 --- Foundation       Scope, source research, Documented project and
                          schemas, repository     first data contract

  M1 --- Ingestion        First connector, raw    Repeatable ingestion
                          snapshots, metadata,    with tests
                          retries

  M2 --- Data lake        S3, Bronze/Silver/Gold, Queryable curated
                          Parquet, dbt            analytics tables

  M3 --- Orchestration    Dagster, schedules,     Automated cloud
                          incremental loads, ECS  pipeline

  M4 --- Analytics        Dashboards, FastAPI,    Usable first
                          player/team views       application

  M5 --- Data science     Features, model         Reproducible prediction
                          training, MLflow        pipeline

  M6 --- AI               Metric catalog,         Grounded volleyball
                          text-to-SQL, RAG,       assistant
                          evaluation

  M7 --- Advanced         Iceberg, PySpark,       Justified advanced data
  engineering             SQS/Kafka, event        architecture
                          processing

  M8 --- Production       Observability, lineage, Documented,
  maturity                security, cost review   maintainable portfolio
                                                  product
  -----------------------------------------------------------------------

### Suggested milestone acceptance criteria

**M0** - Repository created. - Local environment reproducible. - First
source investigated. - Source terms and access method documented. -
Canonical competition, team, and match schemas defined.

**M1** - Connector can be run repeatedly. - Raw responses are
retained. - Failures are visible and retryable. - Duplicate records are
controlled. - Tests use saved sample payloads.

**M2** - Raw and curated data are separated. - Canonical IDs are
stable. - dbt models have documentation and tests. - Data can be queried
with DuckDB locally and Athena in AWS.

**M3** - Pipeline schedule works. - Backfills are possible. - Logs and
failures are observable. - Infrastructure can be recreated from
Terraform.

**M4** - Users can explore competitions, matches, teams, and players. -
API endpoints have tests and documentation. - Dashboard metrics match
documented definitions.

**M5** - Training data is reproducible. - Time leakage is tested for. -
Baseline comparisons are recorded. - Model quality is evaluated and
documented.

**M6** - AI answers cite the relevant data scope and metric
definitions. - Generated SQL is validated. - Unsupported questions are
handled honestly. - Evaluation examples are automated.

------------------------------------------------------------------------

## 12. First sprint --- actionable checklist

The first objective is a reproducible local ingestion pipeline for one
competition.

-   [ ] Create a GitHub repository named `vbdata`.
-   [ ] Initialize the Python project using `uv`.
-   [ ] Create the initial repository structure.
-   [ ] Configure Ruff, pytest, and pre-commit.
-   [ ] Write the README and initial architecture document.
-   [ ] Research PlusLiga data access and usage permissions.
-   [ ] Define Pydantic schemas for competitions, teams, and matches.
-   [ ] Implement the first source connector.
-   [ ] Save raw responses as JSON with ingestion metadata.
-   [ ] Test schema validation, duplicates, and ingestion failures.

### Initial dependencies

``` toml
[project]
name = "vbdata"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "httpx",
    "pydantic",
    "pandas",
    "pyarrow",
    "duckdb",
    "boto3",
]

[dependency-groups]
dev = [
    "pytest",
    "ruff",
    "mypy",
]
```

Add Dagster, dbt, and cloud-specific dependencies as the relevant
milestones begin.

### Initial canonical schemas

``` python
from datetime import date
from pydantic import BaseModel


class Competition(BaseModel):
    competition_id: str
    name: str
    country: str | None = None
    gender: str | None = None


class Team(BaseModel):
    team_id: str
    name: str
    country: str | None = None


class Match(BaseModel):
    match_id: str
    competition_id: str
    season_id: str
    home_team_id: str
    away_team_id: str
    match_date: date
    status: str
    home_sets_won: int | None = None
    away_sets_won: int | None = None
```

These are internal canonical models. Create source-specific schemas
separately, then map source records into the canonical models.

### First pipeline acceptance test

A developer should be able to: 1. Run the ingestion command. 2. Retrieve
real historical match records from the selected permitted source. 3.
Validate records against canonical schemas. 4. Store original payloads
as JSON. 5. Normalize records and write Parquet. 6. Query the Parquet
data with DuckDB. 7. Run automated tests. 8. Re-run ingestion without
creating duplicate logical records.

**Milestone 1 is complete when another developer can clone the
repository, follow the README, and reproduce this pipeline locally.**

------------------------------------------------------------------------

## 13. Engineering quality and portfolio evidence

The project should demonstrate engineering outcomes, not just a list of
technologies.

  Area             Evidence
  ---------------- ------------------------------------------------------
  Ingestion        Idempotency, retries, incremental loading
  Data modeling    Explicit grain, dimensions, facts, identity mapping
  Storage          Parquet, partitioning, schema evolution
  Transformation   Modular dbt models, tests, documentation
  Orchestration    Dependencies, retries, backfills
  Quality          Freshness, uniqueness, relationships, anomaly checks
  Cloud            Terraform, IAM, networking, secrets
  CI/CD            Automated testing and deployment
  AI               Grounded answers, SQL validation, evaluation
  ML               Reproducibility, time-based evaluation
  Observability    Logs, metrics, alerts, lineage
  Operations       Cost controls, recovery and runbooks

### Architecture Decision Records

Keep decisions in `docs/architecture/decisions/`.

Suggested ADRs: - ADR-001: Why S3 for raw data storage? - ADR-002: Why
use a medallion architecture? - ADR-003: Why Dagster instead of
Airflow? - ADR-004: How is player identity resolved? - ADR-005: When
should Apache Iceberg be introduced? - ADR-006: How is LLM-generated SQL
restricted? - ADR-007: How are source corrections and historical changes
handled?

Each ADR should state the context, decision, alternatives, consequences,
and date.

### Example portfolio achievements

Once implemented and measured, the project could support CV statements
such as: - Designed a cloud-native volleyball analytics platform using
AWS and a medallion data lake architecture. - Developed incremental
ingestion pipelines with schema validation, idempotency, and data
quality checks. - Built analytics models using dbt and SQL across match,
team, and player performance data. - Deployed containerized
orchestration and API services using ECS Fargate and Terraform. -
Developed reproducible match prediction experiments and an LLM-powered
analytics assistant.

Only claim technologies and outcomes that are actually implemented.

------------------------------------------------------------------------

## 14. Recommended decisions to lock in

  Decision            Initial recommendation
  ------------------- ---------------------------------
  Project             VBdata.io
  Repository          GitHub monorepo
  Cloud               AWS
  Language            Python + SQL
  Development style   Local-first
  Raw storage         S3
  File format         JSON raw, Parquet curated
  Query engine        DuckDB locally, Athena on AWS
  Catalog             Glue Catalog when deployed
  Transformations     dbt
  Orchestration       Dagster
  Processing          Python initially, PySpark later
  Table format        Iceberg when justified
  ML                  XGBoost + MLflow
  AI                  Controlled text-to-SQL + RAG
  API                 FastAPI
  Frontend            Streamlit initially
  Infrastructure      Terraform
  CI/CD               GitHub Actions

------------------------------------------------------------------------

## 15. Immediate next step

Create the repository and implement the first PlusLiga ingestion
connector. Do not begin with Kafka, Spark, or an AI agent. Get real data
into a reproducible local pipeline first, then let actual requirements
drive the architecture.

A small, reliable platform with a few well-understood data sources is
more valuable than a large architecture diagram full of disconnected
technologies.

### Useful technical references

-   AWS Modern Data Architecture:
    https://docs.aws.amazon.com/prescriptive-guidance/latest/modern-data-architecture/welcome.html
-   Apache Iceberg documentation:
    https://iceberg.apache.org/docs/latest/
-   dbt documentation: https://docs.getdbt.com/
-   Dagster documentation: https://docs.dagster.io/
-   Amazon Athena and Iceberg:
    https://docs.aws.amazon.com/athena/latest/ug/querying-iceberg.html
-   Amazon ECS documentation:
    https://docs.aws.amazon.com/AmazonECS/latest/developerguide/Welcome.html
-   MLflow documentation: https://mlflow.org/docs/latest/index.html

------------------------------------------------------------------------

**VBdata.io --- Turn every rally into intelligence.**
