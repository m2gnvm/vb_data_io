# How VBdata.io was built (M0–M3, BI, second league), step by step

This guide explains the platform as if you built it yourself from an empty
folder. Each step covers **what** you do, **why** you do it, **how** it
works, and **what you learn** that changes the next step. Read it in order:
each step builds on the previous one.

> Where the platform stands after M3: PlusLiga is collected from the league
> website and stored raw (Bronze files). Python parses the pages into Bronze
> Iceberg tables. dbt then builds everything else, canonical Silver entities
> and a Gold star schema with SCD2 history, using ELT. Dagster keeps it all up
> to date as software-defined assets, with a nightly crawl, quality checks and alerts.
> 124 Python tests (including Dagster definition tests) and 95 dbt tests run in CI.

```text
            Python (extract + load)                        dbt (transform)
tauronliga.pl ─► Bronze HTML ─► Bronze Iceberg tables ─► bronze ─► silver ─► gold
                 533 pages       8 tables, every version     views     11 models  19 models
```

---

## Contents

1. [Step 0: Define the goal and constraints](#step-0-define-the-goal-and-constraints)
2. [Step 1: Research the data source before writing code](#step-1-research-the-data-source-before-writing-code)
3. [Step 2: Set up a professional Python project](#step-2-set-up-a-professional-python-project)
4. [Step 3: Design the data model](#step-3-design-the-data-model)
5. [Step 4: Write the canonical data contracts](#step-4-write-the-canonical-data-contracts)
6. [Step 5: Build a polite HTTP client](#step-5-build-a-polite-http-client)
7. [Step 6: Build the Bronze store](#step-6-build-the-bronze-store)
8. [Step 7: Write the parsers](#step-7-write-the-parsers)
9. [Step 8: Crawl a season](#step-8-crawl-a-season)
10. [Step 9: Load Bronze tables (the "L" in ELT)](#step-9-load-bronze-tables-the-l-in-elt)
11. [Step 10: Set up the dbt project](#step-10-set-up-the-dbt-project)
12. [Step 11: Build Silver in dbt](#step-11-build-silver-in-dbt)
13. [Step 12: Build Gold (star schema, SCD2, marts)](#step-12-build-gold-star-schema-scd2-marts)
14. [Step 13: Test the whole pipeline](#step-13-test-the-whole-pipeline)
15. [Step 14: Run it end to end](#step-14-run-it-end-to-end)
16. [Step 15: Orchestrate with Dagster (M3)](#step-15-orchestrate-with-dagster-m3)
17. [Step 16: BI dashboards with Evidence](#step-16-bi-dashboards-with-evidence)
18. [Step 17: A second league and identity across sources](#step-17-a-second-league-and-identity-across-sources)
19. [Key decisions and trade-offs](#key-decisions-and-trade-offs)
20. [Known limitations](#known-limitations)
18. [Exercises: rebuild it yourself](#exercises-rebuild-it-yourself)

---

## Step 0: Define the goal and constraints

Before choosing any tool, write down what you are building and what limits you have.

- **Goal:** a volleyball data platform for Polish and international competitions:
  collect data → clean it → analytics → ML predictions → AI assistant.
- **Second goal:** a portfolio project that shows real data engineering, not a notebook.
- **Constraints:**
  - Personal budget, so roughly $5–30 a month at most.
  - Learn a modern stack.
  - Respect the data provider's terms.
- **Principle:** local first, cloud later. Everything must run on a laptop
  before anything goes to AWS.

These constraints drive every later choice. For example, "small data + small
budget" means DuckDB instead of Spark, and Iceberg files instead of Snowflake.

Documents: `docs/vbdata_technical_blueprint.md` (vision), `docs/tech_stack.md`
(tools and costs), `docs/milestones.md` (build order M0–M9).

---

## Step 1: Research the data source before writing code

**Why first?** The source decides what data you *can* have. If you design
tables first, you design for data that may not exist.

### 1.1 Check where the data lives

```bash
curl -sI https://www.plusliga.pl/ | grep -i location
# location: https://tauronliga.pl/
```

The old domain permanently redirects (HTTP 301) to `tauronliga.pl`, so
connectors should use the final domain directly.

### 1.2 Check what you are allowed to do

- **robots.txt:** `User-agent: * / Allow: /`. Crawling is not technically forbidden.
- **Terms of use (Regulamin §10):** content is for **own use**, and
  extracting or redistributing the database needs PLS's permission.

**Consequences:**
- Collect slowly and only for private analysis.
- Never commit scraped pages to git (`data/` is gitignored).
- Test fixtures are synthetic.
- Ask PLS before publishing anything (an open question, before M5).

Everything is written down in `docs/sources/plusliga.md`.

### 1.3 Map the site

Open the pages, save them with `curl`, and inspect the HTML with BeautifulSoup:

| Page | URL pattern | What it gives you |
|---|---|---|
| Schedule of a season | `/games/tour/{tourId}/nocookies/1.html` | all match IDs, dates, teams, set score |
| Match | `/games/action/show/id/{matchId}/nocookies/1.html` | set scores + durations, round, phase, MVP, referees, venue, attendance |
| Team in a season | `/teams/tour/{tourId}/id/{teamId}/nocookies/1.html` | roster (player IDs, shirt numbers, positions) |
| Player in a season | `/players/id/{playerId}/tour/{tourId}/nocookies/1.html` | profile, career history, **one row of stats per match** |

Seasons are identified by an internal `tourId` (2024/25 = 47) rather than by year,
so you build a lookup table from the season dropdown.

### 1.4 Find where per-player match stats live (an important decision)

You need "player X in match Y: 14 points, 3 aces…". There were three candidates:

1. **Match report PDF.** It has the richest data, but it was produced with
   "Microsoft Print to PDF" and **has no text layer**. Running `pdftotext`
   returns nothing, so reading it needs OCR, and OCR misreads digits without
   any warning. Rejected.
2. **Season totals page.** Easy to read, but it has no per-match rows. Rejected.
3. **Player season page.** An HTML table with one row per match, and each row
   links to the match ID. **Chosen.**

The decision is recorded in **ADR-004**. ADRs (Architecture Decision Records)
are short documents: context → decision → alternatives → consequences. They are
how you show reasoning, not just results.

**What you learned:** the source shapes the model. Per-player stats exist per
**match**, not per set, and point-by-point data does not exist. So you will
never create rally-event tables from this source.

---

## Step 2: Set up a professional Python project

**Why:** anyone, including CI and future you, must be able to reproduce your
environment exactly.

| Tool | What it does | Command |
|---|---|---|
| **uv** | Installs Python and dependencies, and locks exact versions in `uv.lock` | `uv sync`, `uv add httpx`, `uv run pytest` |
| **Ruff** | Linter (finds bugs and style issues) and formatter | `uv run ruff check .`, `uv run ruff format .` |
| **mypy (strict)** | Static type checking. It catches `None` bugs before running anything | `uv run mypy` |
| **pytest** | Tests | `uv run pytest` |
| **pre-commit** | Runs Ruff, mypy and file checks automatically before every commit | `uv run pre-commit install` |
| **GitHub Actions** | Runs the same checks on every push (`.github/workflows/ci.yml`) | runs automatically |

Layout: code in `src/vbdata/` (the "src layout" prevents tests from accidentally
importing local files), tests in `tests/`, docs in `docs/`, data in `data/` (gitignored).

**Lesson learned:** CI ran `ruff format --check .`, which also formats Python
code blocks inside Markdown files, while the pre-commit hook only looked at
`.py` files. Local and CI checks must run the same rules, so the hook now
includes Markdown.

---

## Step 3: Design the data model

This is the most important step. Bad models are expensive to fix later.

### 3.1 Conceptual model: what exists in volleyball?

Write down the real-world things and how they relate:

- A **competition** (PlusLiga) has many **seasons** (2024/25).
- A season has many **matches**. A match has a **home team** and an
  **away team**, is played at a **venue**, and consists of 3–5 **sets**.
- **Players** belong to **teams** for a period of time. They can move
  mid-season, so membership has dates.
- In each match, each player who plays produces a **stat line**.

### 3.2 Decide the grain of every table

**Grain** = what one row means. State it explicitly, always.

| Table | Grain (one row = …) |
|---|---|
| `fct_match` | one match |
| `fct_set` | one set of one match |
| `fct_player_match_stats` | one player in one match |
| `int_team_matches` | one team in one match (two rows per match) |
| `bridge_team_season` | one team taking part in one season |
| `bridge_player_team_season` | one player on one team in one season |
| `mart_standings` | one team in one season's table |

Why not one wide "match" table with everything? Because sets and player stats
have **different grains**. Mixing grains causes double counting. For example,
summing match attendance after joining to player stats multiplies it by about 25.

### 3.3 Dimensional (star) model for Gold

```text
                  dim_competition
                        │ 1
                        │ *
 dim_date ── *  dim_season ── 1 ┐
                        │        │
                        │ *      │
 dim_venue ─1──*  fct_match *──1 dim_team   (home role)
                   │      *──1 dim_team     (away role)
                   │ 1
         ┌─────────┴──────────┐
         │ *                  │ *
      fct_set      fct_player_match_stats *──1 dim_player

 bridge_team_season         (season × team, with that season's sponsor name)
 bridge_player_team_season  (season × player × team, with dates)
 map_source_team_id / map_source_player_id   (source ID → canonical ID)
```

- **Facts** hold measurable events (scores, stats).
- **Dimensions** describe things (names, birth dates).
- **Bridges** model many-to-many relationships that change over time.

### 3.4 Three modelling problems found in real data

1. **Team names change every season (sponsors).** "PGE Skra Bełchatów" became
   "PGE GiEK SKRA Bełchatów". The **name is an attribute, not an identity.**
   The team has one stable ID, its per-season name lives in
   `bridge_team_season`, and `dim_team.team_name` shows the latest name.
2. **Players move teams mid-season.** A libero moved from GKS Katowice to
   Resovia in December 2024. So "player → team" is not fixed; it depends on
   the date. That's why `bridge_player_team_season` has `date_from` and
   `date_to`, and stats rows get their team from the **match date**.
3. **Golden set.** In some play-off ties a 6th "golden" set decides the tie.
   It doesn't count towards the match's set score, so it's stored as
   `set_number = 6` with `is_golden_set = true`.

### 3.5 Rules you write down before coding

- **Missing ≠ zero.** If the source doesn't report a statistic, store `NULL`.
  Zero would be a lie that skews averages.
- **Zero denominator → NULL.** Attack efficiency with 0 attempts is unknown, not 0%.
- **All times are timezone-aware.** Match times are Polish local time
  (Europe/Warsaw) and are stored as UTC timestamps.
- **Metric formulas are defined once** (`docs/metrics/metrics.md`), e.g. attack
  efficiency = (kills − errors − blocked) / attempts, which matches PLS's "Eff%".

---

## Step 4: Write the canonical data contracts

**Canonical** means "our own, source-independent definition". Two kinds of
models are kept apart:

- **Source schemas** (`connectors/plusliga/schemas.py`) describe what PLS
  pages contain, with PLS's IDs and field names. Example: `PlayerMatchRow` with
  `reception_positive_pct` exactly as PLS shows it.
- **Canonical models** (`models/canonical.py`) describe what *our platform*
  means by a Match or a Player. Since the ELT refactor (step 9) the same rules
  are enforced in dbt Silver models and tests. The Pydantic models stay as the
  documented contract and will be used for API responses (M5).

They are written with **Pydantic**, which validates data when an object is created:

```python
class Match(CanonicalModel):  # frozen=True, extra="forbid"
    match_id: Id
    home_team_id: Id
    away_team_id: Id
    start_time: AwareDatetime | None  # rejects naive datetimes
    status: MatchStatus  # enum: scheduled / completed / ...
    home_sets_won: int | None  # 0..3

    @model_validator(mode="after")
    def _check_consistency(self):
        # home != away; completed => exactly one team won 3 sets; scheduled => no score
        ...
```

Examples of rules encoded:
- A completed match must be 3:0, 3:1 or 3:2.
- A set can't end tied.
- In `PlayerMatchStats`, kills + errors + blocked must not exceed attempts.
- Unknown fields are rejected (`extra="forbid"`), so typos fail loudly.

**Why:** bad data is stopped at the boundary, before it spreads to every table.
This is a *data contract*.

---

## Step 5: Build a polite HTTP client

File: `src/vbdata/ingestion/http.py`.

Requirements and how each is met:

| Requirement | Implementation |
|---|---|
| Don't overload the site | Waits so there's **at least 1 second between requests** (configurable) |
| Survive temporary errors | **tenacity** retries timeouts and HTTP 429/5xx with exponential backoff (2s, 4s, 8s…) |
| Don't retry pointless errors | 404 fails immediately with `FetchError` |
| Identify yourself | Custom User-Agent, with no personal data |
| Testable without network | Takes an injectable `httpx` transport, sleep and clock, so tests use `httpx.MockTransport` and a fake clock |

The last row matters: making time and network *injectable* is what makes the
retry and rate-limit logic testable in milliseconds.

---

## Step 6: Build the Bronze store

File: `src/vbdata/ingestion/bronze.py`.

**Bronze = raw data exactly as received, never modified.** Why keep raw pages?
- If a parser has a bug, fix it and **re-parse** without downloading again.
- If the provider changes data, you have the **history** for auditing.

### Layout

```text
data/bronze/source=plusliga/entity=match/record_id=1103460/
    20261203T200359860145Z_1e2b6687dec0.html        ← raw bytes
    20261203T200359860145Z_1e2b6687dec0.meta.json   ← metadata
data/bronze/_runs/source=plusliga/<run_id>.json     ← one summary per run
```

Metadata stored for every snapshot (the blueprint's "ingestion metadata"):
`source_url`, `final_url`, `retrieved_at`, `ingestion_run_id`, `http_status`,
`payload_checksum` (SHA-256 of the bytes), `content_fingerprint`,
`schema_version`, `ingestion_status` (parsed / parse_failed), `parse_error`.

### Four design details

1. **Snapshots are never overwritten.** A new version goes into a new file next to the old one.
2. **The meta file is written last, and writes are atomic** (write to `.tmp`, then rename).
   A crash can't leave a half-written snapshot that readers trust.
3. **Duplicates are detected by fingerprinting the parsed content, not the raw bytes.**
   You discover in step 7 that every page contains a changing "latest games"
   widget. Raw bytes would change on every visit, so you'd save a "new" copy
   every run. The fingerprint is a hash of the *parsed* record, so it only
   changes when the volleyball data changes.
4. **File names must sort in write order.** This bug was found in M2: when
   two snapshots had the same timestamp, the checksum decided the order, so an
   *older* snapshot could be returned as "latest". Now a new file name is
   always ordered after the previous one.

---

## Step 7: Write the parsers

File: `src/vbdata/connectors/plusliga/parsers.py`. Each parser turns one page
type into one source schema.

**Strictness principle:** if a required element is missing, raise `ParseError`.
Never return half-filled data. A website redesign then shows up as visible
failures, not as silently empty tables.

### Quirks you discover by reading real HTML

| Quirk | How it's handled |
|---|---|
| Schedule page has a "latest games" widget with 25 *other* matches | Only take `<section>`s that have a `data-team` attribute |
| Play-off ties show a second score (golden set) | Select scores by `data-synced-games-content="setsTeamA/B"` |
| Entity name is in the second `<h1>` (the first is the section title) | Take the first `<h1>` without class `title` |
| Player page has several tables with links to matches | Pick the one whose header row starts with "Rozegrane mecze", and **check all 23 column names**. If PLS changes the columns, parsing fails loudly |
| Reception quality is given only as a rounded % | Recover counts: `round(total × pct / 100)`, exact for up to 100 receptions |
| Dates look like "28.11.2026, 12:00" (local time) | Parse and attach `Europe/Warsaw` |
| Older seasons (2004/05) have no per-match table | Return an empty list; this is not an error |

Exploration was done by saving pages and printing tables in a Python REPL.
That is the fastest way to learn the structure of a site.

---

## Step 8: Crawl a season

File: `src/vbdata/connectors/plusliga/crawler.py`.

### Crawl order (each step discovers the IDs for the next)

```text
1. schedule page    → 264 match IDs + 16 team IDs
2. 264 match pages  → set scores, venue, MVP, round ...
3. 16 team pages    → 252 player IDs (rosters)
4. 252 player pages → per-match stats + career history
= 533 requests ≈ 9 minutes at 1 request/second
```

### Refresh policy: what to download again on the next run?

- The schedule: always (1 request).
- A match page: only while results can still be corrected, i.e. until the
  latest snapshot was taken **more than 7 days after the match**.
- Team and player pages: until 7 days after the season's last match.
- Matches that haven't started yet are skipped.
- `--full-refresh` forces everything.

Result: re-running a finished season costs **1 request** and writes **no new files**.

### Failure handling

Every run writes a manifest with counts and failures:

```json
{"status": "succeeded", "http_requests": 533,
 "counts": {"match.new": 264, "team_season.new": 16, "player_season.new": 252}}
```

- A failed page is recorded and the run continues (`status: "partial"`).
- The next run retries only what is missing.
- If the schedule itself fails, the run stops, because nothing else can be found without it.
- A page that can't be parsed is **still stored**, with `parse_failed`, so you can inspect it.

CLI: `uv run vbdata ingest plusliga --season 2024`.

---

## Step 9: Load Bronze tables (the "L" in ELT)

### 9.1 First version, and why it was changed

The first M2 version did everything in Python: parse the HTML, mint
canonical IDs, resolve teams, validate, then upsert **Silver** Iceberg tables.
dbt only built Gold. That worked, but:
- business logic was split between Python and SQL, so dbt's lineage graph
  started in the middle of the story, and
- the plan is to move to **Snowflake**, which is SQL-first, and Python Silver
  code would not come along.

So the design was changed to **ELT** (Extract, Load, Transform; **ADR-005**):

```text
Python (only what SQL can't do)          dbt (every transformation)
────────────────────────────────         ──────────────────────────────────────────
crawl ─► HTML snapshots ─► parse ─►  BRONZE tables ─► bronze views ─► silver ─► gold
```

This is how most modern data teams work: a loader (here Python; at a company
often Fivetran, Airbyte or dlt) lands source data as tables, and dbt
transforms it.

### 9.2 Bronze tables

File: `src/vbdata/connectors/plusliga/bronze_tables.py`. CLI: `uv run vbdata load plusliga`.

Each Bronze HTML snapshot is parsed into rows **exactly as the source has
them**, with PLS field names, PLS IDs and no business rules:

| Bronze table | One row per … | 2024/25 rows |
|---|---|---|
| `bronze.plusliga_schedule` | match on a schedule page version | 264 |
| `bronze.plusliga_matches` | match page version | 264 |
| `bronze.plusliga_match_sets` | set on a match page version | 1,024 |
| `bronze.plusliga_team_seasons` | team page version | 16 |
| `bronze.plusliga_team_rosters` | player on a team page version | 252 |
| `bronze.plusliga_players` | player page version | 252 |
| `bronze.plusliga_player_careers` | career stint on a player page version | 1,939 |
| `bronze.plusliga_player_match_stats` | match on a player page version | 5,504 |

Rules:
- **Append-only, every version.** If PLS corrects a page, its new snapshot
  adds new rows, and the old rows stay. History is queryable in SQL.
- **Lineage on every row:** `_snapshot_id` (which raw page),
  `_retrieved_at`, `_ingestion_run_id`, `_content_fingerprint`,
  `_schema_version` and `_loaded_at`.
- **Idempotent per snapshot.** A snapshot already in a table is never appended
  again. Re-running `vbdata load` takes about 2 seconds and appends 0 rows.
- **Crash safety:** child tables (sets, stats) are written first and the
  "marker" table (matches, players) last. If a load stops halfway, the snapshot
  isn't marked as loaded and is retried, and the children dedupe by `_snapshot_id`.

**A bug found while designing this:** career links point to team pages, e.g.
`/teams/id/20/tour/47.html`. But links to *other leagues* (tauron1liga.pl)
use their own tour numbers, which can collide with PlusLiga's. The first
Python version didn't check the host, so the loader now stores
`team_url_host` and Silver only trusts `tauronliga.pl` links. The test
fixtures include such a colliding link.

---

## Step 10: Set up the dbt project

Folder: `transformations/dbt_vbdata/`. dbt lets you write every table as a
`SELECT` in a `.sql` file, then works out the build order from `ref()` and
`source()`, runs the models, runs **tests**, and generates documentation
and a lineage graph. It runs on **DuckDB**, an in-process analytical
database with no server.

```text
models/
  bronze/   brz_plusliga__*.sql      typed views over the Bronze tables (schema "bronze")
  silver/   silver_*.sql             canonical entities (schema "silver")
  gold/     core/ dims, facts, bridges, SCD2
            analytics/ marts
            intermediate/ building blocks
seeds/      small CSV lookup tables kept in git
snapshots/  dbt snapshot definitions (SCD2)
macros/     reusable SQL (IDs, metrics, filters)
tests/      business-rule tests + a custom generic test
```

**Reading Iceberg:** `models/bronze/_sources.yml` marks the sources with
`plugin: iceberg`. The dbt-duckdb plugin loads each Bronze table through
PyIceberg into DuckDB (schema `bronze_lake`). **Bug found:** with 4 threads,
models raced to create that schema, so an `on-run-start` hook creates it first.

**Seeds** are small CSV files that dbt loads as tables, so lookup data is
versioned in git like code:

| Seed | Purpose |
|---|---|
| `competitions.csv` | competitions known to the platform |
| `plusliga_seasons.csv` | PLS `tourId` → season year. A Python test checks it matches the crawler's mapping |
| `position_map.csv` | "Przyjmujący" → `OH`, "Środkowy" → `MB`, … |
| `id_overrides.csv` | manual identity merges (empty for now; see step 11.2) |

**Bronze views** (`brz_plusliga__*`) are thin: `select *` plus one flag that
every Silver model uses:

```sql
-- macro is_latest_snapshot(): rows of the newest version of each page
dense_rank() over (partition by _source_record_id
                   order by _retrieved_at desc, _snapshot_id desc) = 1 as _is_latest
```

---

## Step 11: Build Silver in dbt

Silver turns source rows into **canonical entities**: our IDs, the newest
version of each page, and business rules. Its columns match the Pydantic
contracts from step 4.

### 11.1 Canonical IDs in SQL (ADR-006)

**Problem:** PLS calls Skra "team 61". CEV (a later source) will call it
something else. Gold, the API and ML need IDs that don't depend on any source.

**Solution: a macro that mints IDs deterministically**
(`macros/identity.sql`):

```sql
'tm_' || left(sha256('plusliga' || ':team:' || cast(team_id as varchar)), 12)
-- team 61 -> tm_ca3b6e20cf15
```

- The same input always gives the same ID, so a rebuild from scratch reproduces every ID.
- No lookup table or stored state is needed.
- `vbdata.identity.mint_id` is the same function in Python. An integration
  test checks that SQL and Python produce identical IDs.
- **Manual merges:** a row in the `id_overrides` seed (e.g. "CEV team 9876 =
  `tm_ca3b6e20cf15`") wins over the minted ID. Merges are reviewed in git, and
  people are never merged just because names look alike.
- `silver_source_id_map` lists every source ID with its canonical ID.

### 11.2 Newest version and business rules

Every Silver model reads `where _is_latest` from the Bronze views. Examples:
- `silver_matches`:
  - status: no score → `scheduled`; one team has 3 sets → `completed`
  - phase "Zasadnicza" → `regular_season`
  - `match_date` is the **Polish local date** of the UTC start time
- `silver_players`: attributes from the **most recent season's** page, and
  positions mapped through the seed.
- `silver_player_match_stats`: reception counts recovered from rounded
  percentages: `round(total × pct / 100)`.

### 11.3 Mid-season transfers in SQL

Team pages list only the **current** roster. A libero who moved from GKS
Katowice to Resovia in December 2024 appears only on Resovia's page. So
`silver_player_match_stats` decides the team for each row:

1. the **career stint covering the match date** (from the player page),
   among the two teams that played the match; otherwise
2. the only match team the player is linked to at all (stints or rosters); otherwise
3. `NULL`, which fails the `not_null` test. That's a visible error, not a guess.

On real data this gives GKS for his first 3 matches and Resovia for the next 2.

### 11.4 Incremental models

`silver_matches`, `silver_match_sets` and `silver_player_match_stats` are
**incremental**:

```sql
{{ config(materialized='incremental', unique_key='match_id',
          incremental_strategy='delete+insert') }}
select ... from {{ ref('brz_plusliga__matches') }}
where _is_latest
  {{ loaded_since_last_run() }}   -- only rows loaded since this model last ran
```

- The first run (or `--full-refresh`) processes everything.
- Later runs process only Bronze rows with a newer `_loaded_at`.
- **delete+insert** removes the old rows for those keys and inserts the new
  ones. That's how a corrected page replaces its previous version.
- `silver_match_sets` uses `unique_key='match_id'`, so a new match page
  replaces *all* of that match's sets. `silver_player_match_stats` uses the
  player page as its key.
- Incremental and full-refresh builds give identical results (checked on real data).

### 11.5 Model contracts

`silver_matches` has an **enforced dbt contract**: every column's name and
type is declared, and `match_id` / team IDs are `NOT NULL` constraints. If a
change to the SQL alters the shape of the table, the build fails before
anything downstream breaks. It's the same idea as the Pydantic contracts in
step 4, applied to a table.

---

## Step 12: Build Gold (star schema, SCD2, marts)

### 12.1 Layers inside Gold

| Folder | Purpose | Examples |
|---|---|---|
| `gold/intermediate` | reusable building blocks (views) | `int_team_matches`: one row per team per match |
| `gold/core` | star schema | `dim_team`, `dim_player`, `fct_match`, `fct_set`, `fct_player_match_stats`, bridges, maps, SCD2 history |
| `gold/analytics` | answers to business questions | `mart_standings`, `mart_team_form`, `mart_player_season_stats` |

### 12.2 SQL techniques worth understanding

**Turn one row per match into one row per team (UNION ALL)**, from `int_team_matches`:
```sql
select match_id, home_team_id as team_id, away_team_id as opponent_team_id,
       home_sets_won as sets_won, away_sets_won as sets_lost, true as is_home ...
union all
select match_id, away_team_id, home_team_id, away_sets_won, home_sets_won, false ...
```
This makes per-team aggregation (standings, form) a simple `GROUP BY team_id`.

**Business rules in SQL**, with PlusLiga league points:
```sql
case when sets_won = 3 and sets_lost <= 1 then 3   -- 3:0, 3:1
     when sets_won = 3 and sets_lost = 2  then 2   -- 3:2 win
     when sets_won = 2 and sets_lost = 3  then 1   -- 2:3 loss
     else 0 end as league_points
```
The table ranks by league points, then wins, then set ratio, then point ratio.
That's why JSW (75 points) finishes above Projekt Warszawa, which had more
wins (26) but only 72 points because several of its wins were 3:2.

**Latest value per group (`arg_max`)**, from `dim_team`:
```sql
arg_max(team_name, start_year) as team_name   -- name from the most recent season
```

**Window functions without leakage**, from `mart_team_form`:
```sql
avg(is_win::int) over (partition by team_id order by start_time
                       rows between 10 preceding and 1 preceding)
```
"1 preceding" excludes the current match, so the feature uses only information
available **before** the match. That's critical for the prediction model in M6.

**Safe metrics (macros):** `safe_divide(n, d)` = `n::double / nullif(d, 0)`,
so a zero denominator gives NULL, as the rules in step 3 require.

### 12.3 SCD Type 2: two kinds of history

**`dim_team_history`: valid time, by season.** A team's sponsor name changes
between seasons. This model creates a new *version* whenever the name differs
from the previous season. It's a classic "gaps and islands" pattern:

```sql
coalesce(team_name != lag(team_name) over w, true)          as starts_version  -- 1. flag changes
sum(starts_version::int) over (partition by team_id
                               order by start_year)         as version         -- 2. number the islands
-- 3. group by version -> valid_from (1 July of first season), valid_to, is_current
```

Each version gets a surrogate key `team_sk`. `fct_match` joins on
`team_id and match_date between valid_from and valid_to`, so every match
carries the team **as it was named that season** (`home_team_sk`). A test
checks that versions never overlap.

**`dim_player_history`: transaction time, from a dbt snapshot.**
`snapshots/snapshots.yml` defines `snap_players` with `strategy: check` on
name, birth date, position and height. Each `dbt build` compares
`silver_players` with the snapshot. If a checked value changed, the old row
gets `dbt_valid_to`, and a new row is added. This records *when the platform
saw the change*, not when it happened in reality.

| | Valid time | Transaction time |
|---|---|---|
| Question | "What was true on that date?" | "What did we know, and when?" |
| Here | `dim_team_history`, bridge dates | `snap_players`, Bronze versions |

Tracking both kinds of time is called **bitemporal** modelling.

### 12.4 Validation lives in dbt tests

dbt runs **95 data tests** in dependency order. If a test fails, the models
that depend on it are skipped.

| Kind | Example |
|---|---|
| Built-in generic | `unique`, `not_null` on every key |
| Referential integrity | `fct_match.home_team_sk` must exist in `dim_team_history` (`relationships`) |
| Allowed values | positions, status, phase, league points |
| Custom generic | `unique_combination_of_columns` for composite keys |
| Business rules (singular tests) | set rows match the set score; **points reconcile**; SCD2 versions don't overlap |

**The points-reconciliation test** checks that the numbers add up. A point
is scored either by a player (kill, ace, block) or by an opponent's error. So
for each team in each match:

```text
team points ≥ its players' points + opponent serve errors + opponent attack errors
```

The rest are opponent errors that aren't in player stats (net touches,
rotation faults), so the gap should be small and never negative. On
2024/25, across 528 team-matches: min −1, median 2, max 8. The −1 is a
1-point inconsistency in PLS's own data (match 1103826), so the test allows
±2 points (`var('reconciliation_tolerance')`). Checking against an
independent total like this finds bugs that schema checks miss. It's how the
transfer problem was discovered.

---

## Step 13: Test the whole pipeline

85 Python tests, about 20 seconds, all offline:

| Level | Files | What it proves |
|---|---|---|
| Unit | `tests/unit/` | Pydantic rules, HTTP retries and rate limit, Bronze store, Bronze tables (append-only, idempotent) |
| Connector | `tests/connectors/plusliga/` | parsers, crawler behaviour, page → Bronze rows (incl. career links to other leagues), seed matches crawler mapping |
| Integration | `tests/integration/test_pipeline.py` | **fake website → Bronze → Bronze tables → full dbt build**: standings, SQL IDs = Python IDs, the transfer resolved by date, SCD2 keys, leakage-free form, and a correction flowing through incremental Silver, kept in Bronze history and recorded by the snapshot |

Two techniques make this possible:

1. **Synthetic pages** (`tests/connectors/plusliga/pages.py`): HTML builders
   that copy the real page structure with invented teams ("Team Alpha"). They
   test the parsers without redistributing PLS content.
2. **A fake website** (`fake_site.py`): serves those pages through
   `httpx.MockTransport`. It includes a player who transfers mid-season and
   can simulate failures, corrected statistics and changed heights.

Bugs caught by tests: snapshot ordering with equal timestamps (step 6), the
dbt thread race (step 10), a reserved word used as a SQL alias (`at`), and a
misplaced refresh-window expectation.

---

## Step 14: Run it end to end

```bash
uv sync                                         # install
uv run pytest                                   # 124 tests, offline
uv run vbdata ingest plusliga --season 2024     # Extract (~9 min first time, then 1 request)
uv run vbdata load plusliga                     # Load Bronze tables (~1 min first time, then ~2 s)
uv run vbdata dbt build                         # Transform: 139 nodes (models, seeds, snapshot, tests)
```

Query:

```python
import duckdb

con = duckdb.connect("data/gold/vbdata.duckdb", read_only=True)
con.sql("""
    select position, team_name, wins, losses, league_points
    from gold.mart_standings order by position
""").show()
```

Look inside each layer:
- Bronze files: `ls data/bronze/source=plusliga/entity=match/` and open a `.meta.json`.
- Bronze tables, with page history:
  `select * from bronze.brz_plusliga__matches order by match_id, _retrieved_at`.
- Silver and Gold: schemas `silver` and `gold` in `data/gold/vbdata.duckdb`.
- Lineage graph: `uv run vbdata dbt docs generate`, then `uv run vbdata dbt docs serve`.

## Step 15: Orchestrate with Dagster (M3)

**What:** keep every layer up to date on its own, with retries, backfills,
visible failures, data checks and alerts, without anyone typing commands.

### 15.1 Airflow first, then Dagster: tasks vs assets

M3 was first built with Airflow 3 + Astronomer Cosmos: three DAGs linked by
Airflow assets, about 110 tasks per run, four containers and about 4 GB RAM.
It worked, but everything about this pipeline is *data*: pages, Bronze tables,
dbt models. Airflow thinks in **tasks** ("run this function") and needed
assets bolted on. Dagster thinks in **assets** ("this table should exist and
be fresh"), which is the same picture as the medallion diagram. It also runs
in three containers and about 2 GB. ADR-008 records the switch.

Concept map, if you know Airflow:

| Airflow | Dagster |
|---|---|
| DAG of tasks | graph of **assets** (tables, files) |
| task that writes a table | `@asset` / `@multi_asset` that *is* the table |
| asset outlet → DAG `schedule=[asset]` | **automation condition** on the downstream asset |
| `.expand()` per season | **partitions** (one per season) |
| backfill by date range | backfill = select partitions in the UI |
| pool | pool (instance config) |
| `on_failure_callback` | **run-failure sensor** |
| check task | **asset check** (shown on the asset) |
| Cosmos | `dagster-dbt` |

### 15.2 The assets

```text
bronze/plusliga_pages ─► bronze/plusliga_* ─► bronze/brz_* ─► silver/* ─► gold/* ─► checks
 partition per season     8 Iceberg tables     dbt views       dbt         dbt + snapshot
```

- **`bronze/plusliga_pages`** (`ingest.py`) is partitioned by season
  (`StaticPartitionsDefinition`, 2000–2026). Materializing partition `2024`
  crawls 2024/25. A backfill of a whole past season means selecting its
  partition in the UI.
- **`bronze/plusliga_*`** is one `@multi_asset` that produces 8 assets, one per
  Iceberg table, because one load writes all of them. Its outputs are
  **skippable**: when nothing new was loaded it yields nothing, so nothing
  downstream sees an update.
- **dbt** (`transform.py`): `@dbt_assets` turns every seed, model and snapshot
  into an asset and every dbt test into an **asset check**. A translator maps
  the dbt source `bronze_lake.plusliga_matches` to the Python asset
  `bronze/plusliga_matches`, so the lineage graph runs unbroken from HTML
  pages to marts. Running it is one `dbt build` for the selected nodes: a
  single process, about 1 minute for everything.

### 15.3 When things run: schedule + declarative automation

Only one thing has a clock: `plusliga_nightly` (05:00 Warsaw) requests the
partition of the current season (the rule lives in `seasons.py`, with unit
tests) and skips in summer. Everything else **declares when it should be
updated**, and a sensor (`vbdata_automation`) evaluates those rules every 30 s:

```python
# Bronze tables: update when any season's pages were updated.
eager().without(~any_deps_missing())  # don't wait for all 27 seasons to exist

# dbt assets: update when upstream updated, or build if missing.
eager() | (missing() & ~any_deps_missing() & ~in_progress() & ~execution_failed())
```

Two lessons from getting these right:
- `eager()` alone never builds the **seeds**. They have no upstream, so
  nothing ever "updates" them, and Silver waits for them forever. Hence
  *build if missing*.
- `~execution_failed()` prevents a broken model from being retried every 30 s.
  Fix it, then re-materialize from the UI.

Automation reacts to *events*, so a missed event is never replayed. The
first live run showed this. The crawl and load of 2026/27 worked, but dbt
failed because DBeaver held a write lock on the DuckDB file. The next load found
"nothing new" and Silver stayed behind. The fix is the classic pattern
**event-driven + periodic reconcile**:
- dbt retries 3 times (1, 2, 4 min) for transient locks;
- `transform_nightly` (06:00) runs every dbt asset daily, and incremental
  Silver (`_loaded_at` > last run) makes that cheap and complete.

And so that people never block the pipeline at all, Dagster publishes a
**read copy** (`serving/duckdb_read_copy` → `data/gold/vbdata_read.duckdb`)
after each Gold update. DuckDB allows one writer *or* several readers, so
even a read-only DBeaver connection to the main file blocks dbt. Readers use
the copy, and only the pipeline uses `vbdata.duckdb`.

### 15.4 Shared resources: pools

DuckDB allows one writer at a time, and the source should see one crawler at a
time. Both are **pools** with one slot (`concurrency.pools.default_limit: 1`
in `dagster.yaml`):
- `duckdb`: the dbt asset and the quality checks;
- `plusliga_http`: the crawl. A backfill of five seasons queues five runs,
  and they crawl one after another.

### 15.5 Checks over time, next to the dbt tests

dbt tests check rules within one build. `vbdata.quality` adds checks that
compare builds over time, declared as asset checks on the Gold assets
(`checks.py`):

| Check | Fails when | Why |
|---|---|---|
| freshness | in season, the newest match of the current season is > 14 days old | the source or the crawler silently stopped |
| row_count | a core table shrinks by > 5 % vs the last run | a parser broke or the site returned partial pages |
| null_rate_* | a key column has more NULLs than allowed | joins started failing (e.g. team resolution) |

Each result is appended to `ops.check_results`, and the row-count check
compares with that history. In the UI, `gold/fct_match` shows its dbt tests
(`unique_fct_match_match_id`, …) and these checks side by side. `warn`
shows yellow, `fail` shows red. The multi-check is subsettable:
materializing just `gold/fct_match` runs just its checks.

### 15.6 Failures that reach a human

Two kinds of failure, two signals:
- **The code failed** (crawl error, dbt error): the run fails, and
  `alert_on_run_failure`, a run-failure sensor, sends an alert with a link
  to the run.
- **The data is wrong** (a check fails): the run succeeds, the check turns
  red on the asset, and the check sends the alert itself.

Both go through `vbdata.orchestration.alerts`: a structured log, a line in
`data/ops/alerts.jsonl`, and a Slack-compatible webhook if
`VBDATA_ALERT_WEBHOOK_URL` is set. To try it, add a fake bigger previous row
count to `ops.check_results` and re-materialize `gold/fct_match`.

### 15.7 Run and test it

- `DAGSTER_HOME=$PWD/data/dagster uv run dagster dev` starts the UI and daemon
  locally (SQLite history, `deploy/dagster/dagster.dev.yaml`).
- `docker compose up -d --build` starts Postgres, the webserver and the daemon,
  built from the same `uv.lock` as CI. The code and dbt project are mounted,
  so code changes only need *Reload* in the UI.
- `./data` is mounted at the **same absolute path** as on the host. The
  Iceberg SQL catalog stores absolute file paths, so a lakehouse written by the
  CLI at `/home/you/vbdata/data` is unreadable at `/opt/vbdata/data`. In S3
  (M4) every engine sees the same `s3://` path and this problem goes away.
- On a new Dagster instance with an existing lakehouse, nothing needs a manual
  trigger. The Bronze multi-asset runs because its assets are missing, finds
  no new snapshots, *registers* the existing tables, and dbt builds from there.
- `tests/orchestration/test_definitions.py` checks:
  - the code location loads;
  - dbt sources are the Python Bronze assets, and the layers connect;
  - every custom check sits on its asset, and the pools are set;
  - the schedule picks the right season and skips summer.

Three fresh-install bugs were found only by starting from scratch in Docker:
- the dbt Iceberg plugin opens the catalog on every run, even for seeds, so
  `lakehouse/` must exist before the first load;
- dbt's default indirect selection ran a `relationships` test of a model that
  wasn't built yet, so the build uses `--indirect-selection cautious`;
- absolute paths in the Iceberg catalog (above).

### 15.8 What the first real run found

The first orchestrated run ran the nightly path against the **current**
season (2026/27) for the first time. Every earlier run had used the finished
2024/25 season. The crawl failed on the schedule page:
`schedule entry 1104896: missing date`. Future matches show `26.12.2026`
without an hour until the TV schedule confirms it, and the strict parser only
knew `26.12.2026, 17:30`.

This is the system working as designed: the strict parser failed loudly and
nothing half-parsed reached Bronze tables. The step retried, then the run went
red and sent an alert. The fix:
- `ScheduleEntry` keeps `match_date` always and `start_time` only when known.
  The crawler uses `earliest_start` (midnight of the match day when the hour
  is unknown) to decide what has started.
- `SCHEMA_VERSION` → `plusliga.v2`, because the parsed output changed.
- The Bronze `schedule` table gains a `match_date` column through **Iceberg
  schema evolution**: `append_rows` calls `update_schema().union_by_name(...)`
  when a spec has new columns. It's a metadata-only change, and older rows read
  the column as NULL. dbt uses `coalesce(match_date, local_date(start_time))`.

Lesson: test fixtures from a finished season can't show you what an
in-progress season looks like. Nightly runs against live data are part of testing.

**What you learn:** orchestration is mostly about **data dependencies and
shared resources**: what has to exist before what, what may run at the same
time, and who hears about a failure. Model those, and the code is small.

---

## Step 16: BI dashboards with Evidence

**What:** turn Gold into pages people can explore (standings, team and player
performance, fixtures) without writing SQL, and keep them current automatically.

### 16.1 Model for the dashboard first (dbt), then draw it

The first question isn't "which chart?" but "which table makes this chart a
`select`?". Every calculation goes into a tested dbt mart. The page only
filters and displays, so dashboards can't disagree with the metric definitions.

| Mart | Grain | Powers |
|---|---|---|
| `mart_team_season_stats` | team × season | skills per set, efficiencies, and `opp_*`: what opponents achieved *against* the team (defence) |
| `mart_standings_by_round` | team × season × round | table race |
| `mart_fixtures` | upcoming match | next matches (from the new `silver_schedule`) |
| `mart_match_results` | completed match | readable results: names, `25:21, 23:25, …`, MVP, local kick-off time |

Two modelling ideas worth noticing:
- **Defence from the opponent's numbers.** There is no "defence" column at
  the source, but each team's conceded attack efficiency is just the
  opponents' attack stats, grouped by `opponent_team_id`. One `union all` of
  `fct_player_match_stats` with the team and opponent swapped gives both sides.
- **History you can derive needs no snapshots.** The table after round N is
  a cumulative sum of immutable results over rounds 1..N, built on a
  team × round *grid* so a team that didn't play still has a row. A singular
  test checks that the last round equals `mart_standings`.

### 16.2 Why Evidence, and the catch

Evidence pages are Markdown with SQL blocks and components:

````markdown
```sql standings
select position, team_name, league_points, team_link
from vbdata.standings where season_id = '${inputs.season.value}'
```

<DataTable data={standings} link=team_link />
````

That gives BI as code: reviewed in git, diffable, and built into a static
site (cheap and safe to host). `sources/vbdata/*.sql` are run once per build
against DuckDB and saved as Parquet. In the browser, DuckDB-WASM runs the page
queries, so dropdowns filter instantly with no server.

**The catch:** in 2026 Evidence moved its product to a new CLI for its paid
Studio. The open-source framework still works but may not get updates, so:
- **every version is pinned**, including TypeScript 5.4.2, because
  TypeScript 7 breaks the framework's peer dependencies (the first
  `npm install` failed on exactly that);
- pages stay plain SQL and Markdown, so a future move to another tool is a
  port, not a rewrite (ADR-009).

### 16.3 Problems hit, and what they teach

| Symptom | Cause | Fix |
|---|---|---|
| "database file version 999, can read 64–67" | Evidence bundles an older DuckDB than the pipeline (2.x) | the read copy is written with `storage_version 'v1.2.0'`: a serving artefact should target its readers |
| `/home/kamil/.../vbdata_read.duckdb` not found inside `sources/vbdata/…` | Evidence joins even absolute paths onto the source folder | pass the read copy *relative* to the source folder via `EVIDENCE_SOURCE__vbdata__filename` |
| Sets shown as `33.0:6.0` | Evidence's DuckDB read the counts as doubles | `cast(... as integer)` in the page query |
| Kick-off `14:00` for a 15:00 match | timestamps are UTC, the browser can't convert without ICU | `kickoff_local` computed in dbt with `timezone('Europe/Warsaw', …)` |
| Away results read `W 3:0 … 14:25, 23:25` | set scores were from the home side | `set_scores_away_view` in the mart, chosen per team |
| Strict build fails on `/players` with a bare HTTP 500 | (a) a table column that doesn't exist (`attack_kill_pct`); (b) empty tables for players who never played | bisect the page; drop the column; declare `emptySet=pass` where empty is legitimate |
| Player pages 404 on the static site | templated pages are prerendered only if something links to them; the table links only its first 25 rows | a **player directory** page linking all players |

The general lesson: **dev mode is forgiving, strict builds aren't.** The dev
server showed an empty column without complaint, and only `build:strict`
revealed the typo. That's why the pipeline builds strictly.

### 16.4 Wire it into the pipeline

```text
gold/* ─► serving/duckdb_read_copy ─► serving/dashboards ─► nginx :3001
             (v1.2 format)              npm run sources + build:strict
```

`serving/dashboards` is a Dagster asset with the same automation as dbt, so a
nightly crawl ends with fresh dashboards and no manual step. It runs `npm`
in the platform image (Node is copied from the official Node image), and a
failed build alerts like any other run. nginx serves the static `build/`
folder exactly as S3/CloudFront will. For editing, the `dev` compose profile
runs Evidence's live-reload server on :3002.

---

## Step 17: A second league and identity across sources

**What:** add TAURON 1. Liga (second tier) next to PlusLiga, so that a club
promoted from 1. Liga, or a player who moves down, stays **one** team or
player in Gold. This prepares for a CEV source, where the same Polish clubs
appear again.

### 17.1 Investigate before designing (three requests)

Before writing code, look at the new site:
- `robots.txt` allows everything;
- the schedule page has the same markup, and the **unchanged** PlusLiga parser
  read 240 matches and 16 teams;
- the season selector shows tour IDs from the **same sequence** (1. Liga
  2026/27 = 55, PlusLiga = 53).

Then the question that decides the design: **are the IDs shared?** Compare a
club that played in both leagues. Stal Nysa is `68` on PlusLiga and `90` on
1. Liga, so **team IDs are per site**. Later, with data loaded, 64 of 70
matched players turned out to have the *same* player ID on both sites. Teams
and players behave differently, and the design has to handle both.

### 17.2 One connector, one source per site

A source is defined by its **ID space**, not by its software. Same software
means one connector, parametrised by a `League` (key, name, URL,
season → tour IDs). Different ID spaces mean separate sources:

```text
data/bronze/source=plusliga/…        bronze.plusliga_*      mint('plusliga', …)
data/bronze/source=tauron1liga/…     bronze.tauron1liga_*   mint('tauron1liga', …)
```

In dbt, each league keeps its own Bronze views, and **union views**
(`brz_pls__matches` = PlusLiga ∪ 1. Liga + `source_name`) are the only thing
Silver reads. Every Silver model gained `source_name`. Seasons became
per competition (`tauron1liga-2026`), from the `pls_tours` seed. **No Gold model
changed**: a league is just a `competition_id`. That's the test of a good
Silver layer.

In Dagster, a **factory** builds the Extract + Load assets per league. Each
gets its own season partitions, crawl job, nightly schedule and HTTP pool, so
both sites are crawled in parallel and each politely. The transformation
stays one graph.

### 17.3 Identity: deterministic, then merged by evidence

Canonical IDs are still minted per source (ADR-006). Merges are
**overrides** that `canonical_id()` checks first:

| Entity | Evidence | How |
|---|---|---|
| Player | same normalised name **and** birth date, one player per source | automatic: `silver_player_identity_matches`. The ID is minted from the higher-priority source (`sources` seed) |
| Team | names share a distinctive word (city); a person confirms | `silver_team_match_candidates` proposes, the `id_overrides` seed (with a `note`) decides |

Why automate players but not teams? A player's name and birth date are
stable facts. A team's name is a sponsor (`ICT PIERROT Czarni Radom` vs
`Enea Czarni Radom`), and a wrong team merge silently corrupts standings.
A guard test catches mistakes: **a club can't play in two leagues in the
same season** (`assert_team_one_league_per_season`).

Details that mattered:
- `strip_accents` doesn't map Polish **ł** ("Paweł" became `pawe`), so
  `person_key` maps ł → l first. CEV writes "Pawel".
- Ambiguity isn't resolved by guessing: a (name, birth date) group with two
  players from one source isn't merged at all.

### 17.4 The bug only the new data could show

`canonical_id()` looks up overrides in a **correlated subquery**. A caller
that passed an unqualified column (`'source_name'`) got it bound to the
**overrides table's own** `source_name` column, so the condition compared
the column with itself. While the overrides table was empty this was
invisible. The moment automatic player matches filled it, a model failed with
"more than one row returned by a subquery". Worse, other models could have
silently picked a *wrong* canonical ID. The fix: the macro reads the
overrides through private column names (`_o_source_name`, …), so caller
expressions can never be captured.

Lesson: SQL macros that wrap correlated subqueries need **hygienic names**,
just like macros in any language.

### 17.5 A third league: women's TAURON Liga Kobiet

With the `League` abstraction in place, the women's top tier was a config
entry plus seeds. The new concept was **gender**. Women's and men's clubs
share cities (and sometimes names), and two players of different genders can
share a name and birth date. The `sources` seed gained a `gender` column, and
both identity paths stay within one gender: player matching groups by
(name, birth date, gender), and team candidates only pair same-gender
sources. The fake site's women's league includes a trap, a player with
exactly the name and birth date of a men's player, and the test asserts
the two are *not* merged. The site also uses feminine position labels
(przyjmująca, rozgrywająca), so `position_map` covers both forms.

The first crawl "succeeded" but fetched **no player pages**. The women's site
links players as `/zawodnicy/id/…` (Polish) instead of `/players/id/…`, so
team pages parsed with an **empty roster**, and the crawler, which discovers
players from rosters, had nothing to fetch. Two fixes: the parser accepts
both link forms, and an empty roster is now a `ParseError`. A strict parser
should fail on "impossible" results, not only on missing elements. A team
with zero players is impossible.

### 17.6 Test it end to end

The fake site now serves a small 1. Liga too. Player 602 on the 1. Liga site
is "P102", the same name and birth date as PlusLiga player 102, and the
integration test asserts:
- one canonical player, with match stats in both `plusliga-2024` and `tauron1liga-2024`;
- separate standings per league;
- "Alpha Juniors" proposed as a merge candidate for "Team Alpha", but **not** merged.

The first run failed because `person_key` dropped digits, so every fake name
became `p`. The ambiguity rule then correctly refused to merge.

---

## Key decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| Medallion layers: Bronze / Silver / Gold (ADR-002) | Replay parsers from raw data; source quirks stay out of analytics | Data stored three times (tiny here) |
| Player pages for stats, not PDFs (ADR-004) | Exact HTML numbers instead of OCR | ~250 requests per season, no per-set split |
| Fingerprint parsed content | Changing widgets would otherwise create a snapshot every run | Parser changes alter fingerprints, so `schema_version` is recorded |
| Iceberg on files instead of a warehouse (ADR-001) | Free, open, time travel, engine-neutral | More moving parts (catalog, table maintenance) |
| ELT: Python loads Bronze tables, dbt transforms (ADR-005) | One lineage graph, all rules in SQL, ports to Athena/Snowflake | Locally Silver/Gold live in DuckDB (no Silver time travel) |
| Append-only Bronze tables + incremental Silver (ADR-007) | Full page history in SQL; cheap runs; corrections flow through | Logic changes need `--full-refresh`; deleted source records stay |
| Deterministic IDs + override seed (ADR-006) | Reproducible without state; merges reviewed in git | IDs are not human-readable |
| SCD2: valid time (team names) + transaction time (snapshot) | Facts show names as they were; attribute changes are audited | Two kinds of history to explain |
| DuckDB instead of Spark | Data is megabytes; single-node is faster and free | Spark is learned later as an experiment |
| Dagster instead of Airflow (ADR-008, supersedes ADR-003) | Asset-centric like the data; half the resources; partitions and dbt-as-assets | Less common in job ads; automation conditions take learning |
| Season partitions + declarative automation (ADR-008) | Backfill = select partitions; each layer updates when its inputs do | No-op and missing cases need explicit conditions |
| dbt as assets via dagster-dbt (ADR-008) | One lineage graph; dbt tests are asset checks; one `dbt build` process | Asset keys follow dbt schemas, which can surprise at first |
| One-slot pools: `duckdb`, `plusliga_http` (ADR-008) | One DuckDB writer; polite crawling across runs | Steps wait in queue locally |
| One source per league site, union in Silver (ADR-010) | IDs are per site; Gold unchanged by a new league | One more Bronze table set per league |
| Players merged automatically, teams by review (ADR-010) | Stable evidence vs sponsor-changing names | Team merges need a human |
| Evidence for BI, built by Dagster (ADR-009) | BI as code in git; static site; always current; strict build catches broken pages | Vendor moved on, so versions are pinned; ~2 min builds |
| Checks over time + alerts (ADR-008) | Catch silent drops that dbt tests can't see; alerts reach a human | Thresholds need tuning as data grows |
| Strict parsers | Site changes fail loudly | A redesign stops ingestion until fixed (intended) |

---

## Known limitations

- Only one season (2024/25) has been ingested so far, so team form doesn't carry across seasons yet.
- Locally, DuckDB steps run one at a time (pool); the Dagster UI has no login (local only).
- Bronze stores uncompressed HTML (~250 MB per season); gzip would cut it ~10×.
- A match removed from the source is not deleted from Silver.
- Incremental Silver models only reprocess pages loaded since the last run, so
  run `dbt build --full-refresh` after changing their logic.
- Per-player stats have no per-set split, and the source has no rally-level data.
- Publishing data or dashboards needs PLS's written permission (before M5).

---

## Exercises: rebuild it yourself

Do these without looking at the code first, then compare.

1. **Source:** save one match page with `curl` and write a 15-line
   BeautifulSoup script that prints the set scores.
2. **Model:** on paper, draw the star schema and write the grain of each table.
   Explain why player stats can't live in `fct_match`.
3. **Contract:** write a Pydantic `Match` that rejects 3:3 and naive datetimes.
   Write the tests first.
4. **Bronze:** implement "write a snapshot only if the parsed content changed".
   Show that re-running writes nothing.
5. **Reconciliation:** compute the gap for one match by hand from the player
   pages and the set scores.
6. **ELT + incremental:** load two versions of the same page into a Bronze
   table, then write an incremental dbt model that keeps only the newest
   version, and check that a `--full-refresh` gives the same result.
7. **dbt:** write `mart_standings` yourself from `int_team_matches`, including
   the 3/2/1/0 points rule and the tie-break order.
8. **Leakage:** change the window in `mart_team_form` to include the current
   match and explain why that would make the M6 model look better than it is.
9. **SCD2:** add a second season where one team has a new sponsor name and
   check that `dim_team_history` gets two versions and `fct_match` uses the right `team_sk`.

10. **Orchestration:** without looking at `src/vbdata/orchestration/`, sketch
    the asset graph and the automation condition of each layer. Then make the
    `row_count` check on `gold/fct_match` fail on purpose and find the alert in
    `data/ops/alerts.jsonl`.

When you can do all ten, you can explain every layer of this platform in an interview.
