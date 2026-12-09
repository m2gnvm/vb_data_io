# VBdata.io

**Turn every rally into intelligence.**

VBdata.io is a volleyball data platform for Polish and international
competitions. It collects match, team and player data, standardizes it into
one canonical model, and builds analytics, match predictions and an AI
assistant on top. It is built as an open lakehouse (S3 + Apache Iceberg,
DuckDB, dbt, Airflow) designed to run for ~$5–30/month.

> **Status:** M2 — local lakehouse (ELT). PlusLiga 2024/25 flows Bronze (HTML + Iceberg tables) → Silver → Gold (dbt + DuckDB).

## Documentation

| Document | What's in it |
|---|---|
| [Technical blueprint](docs/vbdata_technical_blueprint.md) | Product vision, data model, original plan |
| [How it was built](docs/how_it_was_built.md) | Step-by-step walkthrough of M0–M2: source research, data modeling, every layer |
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
uv run vbdata ingest plusliga --season 2024     # 1. Extract: raw pages into Bronze (~9 min first time)
uv run vbdata load plusliga                     # 2. Load: parse pages into Bronze Iceberg tables
uv run vbdata dbt build                         # 3. Transform: dbt Silver + Gold, snapshot, tests
```

Then query, for example from Python:

```python
import duckdb

con = duckdb.connect("data/gold/vbdata.duckdb", read_only=True)
con.sql("select position, team_name, wins, losses, league_points from gold.mart_standings")
```

| Layer | Built by | Where | What |
|---|---|---|---|
| Bronze (files) | Python crawler | `data/bronze/` | Raw HTML snapshots + `.meta.json`, run manifests in `_runs/` |
| Bronze (tables) | Python loader | `data/lakehouse/` (Iceberg, namespace `bronze`) | Pages parsed into rows as the source has them, every version |
| Silver | dbt | `data/gold/vbdata.duckdb`, schema `silver` | Canonical entities and IDs, newest versions, business rules |
| Gold | dbt | same file, schema `gold` | Star schema, SCD2 history, marts |

Gold: `dim_competition`, `dim_season`, `dim_team`, `dim_team_history` (SCD2),
`dim_player`, `dim_player_history` (SCD2 from a dbt snapshot), `dim_venue`,
`dim_date`, `bridge_team_season`, `bridge_player_team_season`,
`map_source_team_id`, `map_source_player_id`, `fct_match`, `fct_set`,
`fct_player_match_stats`, `mart_standings`, `mart_team_form`,
`mart_player_season_stats`. Browse them with `uv run vbdata dbt docs generate`
then `uv run vbdata dbt docs serve`.

Notes:
- Ingestion re-fetches pages only while results can still be corrected
  (7 days after a match, `--refresh-days`) or with `--full-refresh`.
  Requests are sequential at 1 per second (`VBDATA_REQUEST_INTERVAL_S`).
- Every step is idempotent: re-running with unchanged data adds nothing.
  Corrections become new Bronze versions and reach Silver through
  incremental dbt models (ADR-007). After changing incremental model logic,
  run `uv run vbdata dbt build --full-refresh`.
- Canonical IDs (`tm_…`, `pl_…`) are minted in SQL; manual merges go in the
  `id_overrides` seed (ADR-006).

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
                     Bronze table loader)
  lakehouse/         Iceberg catalog, table specs, append-only writer
  identity.py        canonical ID function (reference for the dbt macro)
  pipelines.py       dbt runner and environment
  cli.py             `vbdata` command
transformations/dbt_vbdata/   dbt project: models/{bronze,silver,gold}, seeds, snapshots, tests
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
