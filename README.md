# VBdata.io

**Turn every rally into intelligence.**

VBdata.io is a volleyball data platform for Polish and international
competitions. It collects match, team and player data, standardizes it into
one canonical model, and builds analytics, match predictions and an AI
assistant on top. It is built as an open lakehouse (S3 + Apache Iceberg,
DuckDB, dbt, Dagster) designed to run for ~$5–30/month.

> **Status:** M3 done, plus BI dashboards and a second league. Dagster crawls PlusLiga, TAURON 1. Liga and TAURON Liga Kobiet (women) nightly and keeps Bronze (HTML + Iceberg tables) → Silver → Gold (dbt + DuckDB) → dashboards up to date, with one identity for clubs and players across leagues.

## Documentation

| Document | What's in it |
|---|---|
| [Technical blueprint](docs/vbdata_technical_blueprint.md) | Product vision, data model, original plan |
| [How it was built](docs/how_it_was_built.md) | Step-by-step walkthrough of M0–M3: source research, data modeling, every layer, orchestration |
| [Tech stack](docs/tech_stack.md) | Target stack, what each tool is used for, cost guardrails |
| [Milestones](docs/milestones.md) | What to build in M0–M9 and when each is done |
| [PlusLiga source](docs/sources/plusliga.md) | URLs, available data, terms of use |
| [Metric definitions](docs/metrics/metrics.md) | Canonical formulas |
| [Architecture decisions](docs/architecture/decisions/) | ADRs |
| [Deploy on Coolify](docs/deploy/coolify.md) | Production on a small VPS: compose, login gateway, seeding, limits |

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
uv run vbdata ingest tauron1liga --season 2024  #    same for TAURON 1. Liga (second tier)
uv run vbdata ingest tauronligakobiet --season 2024  # and TAURON Liga Kobiet (women)
uv run vbdata load plusliga                     # 2. Load: parse pages into Bronze Iceberg tables
uv run vbdata load tauron1liga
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

## Run it with Dagster

**Without Docker** (fastest for development; SQLite run history in `data/dagster`):

```bash
mkdir -p data/dagster && cp deploy/dagster/dagster.dev.yaml data/dagster/dagster.yaml
DAGSTER_HOME=$PWD/data/dagster uv run dagster dev     # UI: http://localhost:3000
```

**With Docker** (Postgres, webserver, daemon):

```bash
cp .env.example .env              # optional: DAGSTER_UID=$(id -u), alert webhook
docker compose up -d --build      # UI: http://localhost:3000
```

What you see in the UI (*Assets → Lineage*):

| Assets | Built by | Runs |
|---|---|---|
| `bronze/plusliga_pages`, `bronze/tauron1liga_pages` (partitioned by season) | crawler | `plusliga_nightly` / `tauron1liga_nightly` schedules, 05:00 Warsaw Sept–May (**off by default**: turn them on under *Automation*) |
| `bronze/<league>_*` (8 Iceberg tables per league) | loader | automatically when that league's pages change |
| `seeds/*`, `bronze/brz_*`, `silver/*`, `snapshots/*`, `gold/*` | dbt (one asset per model) | automatically when upstream changes, or when missing |

- **Crawl / backfill seasons:** select `bronze/plusliga_pages` (or
  `bronze/tauron1liga_pages`) → *Materialize* → pick partitions (e.g. `2023`,
  `2024`). Everything downstream follows.
- **Clubs across leagues:** after a promotion or relegation, check
  `silver.silver_team_match_candidates` and add the pair to
  `transformations/dbt_vbdata/seeds/id_overrides.csv` (with a note). Players
  are matched automatically by name and birth date (ADR-010).
- **Checks:** every dbt test and the freshness / row-count / null-rate checks
  appear on the asset they check. History: `select * from ops.check_results`.
- **Failures:** failed runs and failed checks are written to
  `data/ops/alerts.jsonl` (and posted to `VBDATA_ALERT_WEBHOOK_URL` if set).
- **Querying (DBeaver, notebooks): use `data/gold/vbdata_read.duckdb`.**
  DuckDB allows one writer *or* several readers, never both, so any open
  connection to `vbdata.duckdb`, even read-only, blocks dbt. Dagster publishes
  the read copy after every Gold update (asset `serving/duckdb_read_copy`).
  Reconnect in DBeaver to see new data. If a run is blocked anyway, dbt retries
  3 times (1, 2, 4 min), and `transform_nightly` (06:00, on by default) catches up.
- **Existing data:** on first start, Dagster registers your existing Bronze
  tables and builds dbt automatically. Containers see `./data` at the same
  absolute path as your host (the Iceberg catalog stores absolute paths), so
  the CLI, `dagster dev` and Docker share one lakehouse.
- Stop with `docker compose down`. Data stays in `./data`; run history stays
  in the `dagster-db` volume (`down -v` deletes it).

## Dashboards (BI)

Evidence dashboards (BI as code: Markdown + SQL in `dashboards/pages/`) at
**http://localhost:3001**, rebuilt by Dagster after every Gold update:

| Page | What's on it |
|---|---|
| Home | season KPIs, standings, table race (points and position by round), latest results, upcoming fixtures |
| Teams | attack vs. opponents' attack, aces / blocks / reception per set, all team stats |
| Team page | position by round, team vs league average, matches, players, next matches |
| Players | leaderboards (points, aces, blocks, attack efficiency, reception) by position, all players |
| Player page | seasons, match-by-match points and stats |
| Matches | results with set scores and MVP, fixtures, attendance |

- **Edit pages with live reload:** `docker compose --profile dev up -d dashboards-dev`,
  then open http://localhost:3002. Saved changes appear immediately.
- **Rebuild now:** materialize `serving/dashboards` in Dagster. The build is
  strict: a broken query fails the run and sends an alert.
- Business logic lives in dbt marts (`mart_team_season_stats`,
  `mart_standings_by_round`, `mart_fixtures`, `mart_match_results`); page SQL
  only selects and filters. Details: ADR-009.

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
  orchestration/     Dagster: assets, dbt assets, checks, schedule, sensors
  quality.py         data quality checks (freshness, row counts, null rates)
  pipelines.py       dbt runner and environment
  cli.py             `vbdata` command
transformations/dbt_vbdata/   dbt project: models/{bronze,silver,gold}, seeds, snapshots, tests
dashboards/          Evidence BI site: pages/ (Markdown + SQL), sources/ (queries on Gold)
deploy/dagster/      Dagster instance and workspace config for Docker
deploy/nginx/        nginx config serving the dashboards
Dockerfile, docker-compose.yml   local Dagster (Postgres + webserver + daemon)
docker-compose.prod.yml          production (Coolify): + login gateway, memory limits
deploy/gateway/      nginx login gateway image (basic auth, /dagster proxy, static site)
scripts/             demos
tests/integration/   offline end-to-end pipeline test (fake site -> Gold)
tests/unit/          fast tests, no network
tests/orchestration/ Dagster definition tests
docs/                blueprint, stack, milestones, sources, metrics, ADRs
data/                local lake (gitignored, created by pipelines)
.github/workflows/   CI
```

Folders for the API and infrastructure are added in the milestone that needs them.

## Data and licensing

Source data belongs to its providers. PlusLiga data is © PLS S.A. and is used
here for private, non-commercial analysis only; raw data is never committed
to this repository. See [docs/sources/plusliga.md](docs/sources/plusliga.md).
