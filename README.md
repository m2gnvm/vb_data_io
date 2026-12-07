# VBdata.io

**Turn every rally into intelligence.**

VBdata.io is a volleyball data platform for Polish and international
competitions. It collects match, team and player data, standardizes it into
one canonical model, and builds analytics, match predictions and an AI
assistant on top. It is built as an open lakehouse (S3 + Apache Iceberg,
DuckDB, dbt, Airflow) designed to run for ~$5–30/month.

> **Status:** M2 — local lakehouse. PlusLiga 2024/25 flows Bronze → Silver (Iceberg) → Gold (dbt + DuckDB).

## Documentation

| Document | What's in it |
|---|---|
| [Technical blueprint](docs/vbdata_technical_blueprint.md) | Product vision, data model, original plan |
| [Tech stack](docs/tech_stack.md) | Target stack, what each tool is used for, cost guardrails |
| [Milestones](docs/milestones.md) | What to build in M0–M9 and when each is done |
| [PlusLiga source](docs/sources/plusliga.md) | URLs, available data, terms of use |
| [Metric definitions](docs/metrics/metrics.md) | Canonical formulas |
| [Architecture decisions](docs/architecture/decisions/) | ADRs |

## Quick start

Requirements: [uv](https://docs.astral.sh/uv/) and git. uv installs the
right Python (3.12) automatically.

```bash
git clone <repo-url> vbdata
cd vbdata
uv sync                      # create .venv and install all dependencies
uv run pre-commit install    # run checks automatically before each commit
uv run pytest                # run the tests
```

## Run the pipeline

```bash
uv run vbdata ingest plusliga --season 2024     # 1. Bronze: raw pages (~9 min first time)
uv run vbdata validate plusliga --season 2024   #    checks + points reconciliation
uv run vbdata silver plusliga --season 2024     # 2. Silver: canonical Iceberg tables (upserts)
uv run vbdata dbt build                          # 3. Gold: dbt models + 58 data tests in DuckDB
```

Then query Gold, for example from Python:

```python
import duckdb

con = duckdb.connect("data/gold/vbdata.duckdb", read_only=True)
con.sql("select position, team_name, wins, losses, league_points from marts.mart_standings")
```

| Layer | Where | What |
|---|---|---|
| Bronze | `data/bronze/` | Raw HTML snapshots + `.meta.json`, run manifests in `_runs/` |
| Silver | `data/lakehouse/` | Iceberg tables in namespace `silver` (SQLite catalog + Parquet files) |
| Gold | `data/gold/vbdata.duckdb` | dbt schemas `staging`, `intermediate`, `marts` |

Gold marts: `dim_competition`, `dim_season`, `dim_team`, `dim_player`,
`dim_venue`, `dim_date`, `bridge_team_season`, `bridge_player_team_season`,
`map_source_team_id`, `map_source_player_id`, `fct_match`, `fct_set`,
`fct_player_match_stats`, `mart_standings`, `mart_team_form`,
`mart_player_season_stats`. Browse them with `uv run vbdata dbt docs generate`
then `uv run vbdata dbt docs serve`.

Notes:
- Ingestion re-fetches pages only while results can still be corrected
  (7 days after a match, `--refresh-days`) or with `--full-refresh`.
  Requests are sequential at 1 per second (`VBDATA_REQUEST_INTERVAL_S`).
- Every step is idempotent. Re-running with unchanged data writes nothing;
  corrections create new Bronze and Iceberg snapshots (ADR-007).
- Canonical IDs (`tm_…`, `pl_…`) and the source ID crosswalk: ADR-006.

## Development commands

```bash
uv run ruff check .          # lint
uv run ruff format .         # format
uv run mypy                  # type check (strict)
uv run pytest                # tests
uv run pre-commit run --all-files   # everything at once
uv add <package>             # add a runtime dependency
uv add --dev <package>       # add a development dependency
```

## Repository layout

```text
src/vbdata/          Python package
  models/            canonical Pydantic data contracts
  ingestion/         HTTP client (rate limit, retries) and Bronze store
  connectors/        one package per source (plusliga/: urls, parsers, crawler,
                     normalize, silver build, validation)
  lakehouse/         Iceberg catalog and Silver table specs / upsert writer
  identity.py        canonical IDs and source ID crosswalk
  pipelines.py       layer-to-layer steps (Bronze->Silver, dbt)
  cli.py             `vbdata` command
transformations/dbt_vbdata/   dbt project (staging, intermediate, marts, tests)
scripts/             demos
tests/integration/   offline end-to-end pipeline test (fake site -> Gold)
tests/unit/          fast tests, no network
docs/                blueprint, stack, milestones, sources, metrics, ADRs
data/                local lake (gitignored, created by pipelines)
.github/workflows/   CI
```

Folders for connectors, Airflow DAGs, dbt, API and infrastructure are added
in the milestone that needs them.

## Data and licensing

Source data belongs to its providers. PlusLiga data is © PLS S.A. and is used
here for private, non-commercial analysis only; raw data is never committed
to this repository. See [docs/sources/plusliga.md](docs/sources/plusliga.md).
