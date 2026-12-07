# VBdata.io

**Turn every rally into intelligence.**

VBdata.io is a volleyball data platform for Polish and international
competitions. It collects match, team and player data, standardizes it into
one canonical model, and builds analytics, match predictions and an AI
assistant on top. It is built as an open lakehouse (S3 + Apache Iceberg,
DuckDB, dbt, Airflow) designed to run for ~$5–30/month.

> **Status:** M1: PlusLiga ingestion into a local Bronze layer.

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

## Ingest data

```bash
uv run vbdata ingest plusliga --season 2024     # 2024/2025 into data/bronze (~9 min first time)
uv run vbdata validate plusliga --season 2024   # schema checks + points reconciliation
```

- Raw pages are stored unchanged in
  `data/bronze/source=plusliga/entity=<schedule|match|team_season|player_season>/`,
  each with a `.meta.json` (URL, timestamp, run ID, checksums, parse status).
- Every run writes a manifest to `data/bronze/_runs/source=plusliga/<run_id>.json`
  with counts and failures. Exit code 1 means some pages failed. Re-running
  retries them.
- Re-runs are cheap. Pages are re-fetched only while results can still be
  corrected (7 days after a match, `--refresh-days`), or with `--full-refresh`.
  A new snapshot is written only when the parsed content changed.
- Requests are sequential at 1 per second (`VBDATA_REQUEST_INTERVAL_S`).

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
  connectors/        one package per source (plusliga/: urls, parsers, crawler, validation)
  cli.py             `vbdata` command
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
