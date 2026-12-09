-- SCD Type 2 for teams: one row per *version* of a team's name.
-- A new version starts when the (sponsor) name differs from the previous
-- season ("gaps and islands"). Versions are valid in VALID time: from 1 July
-- of the version's first season to the day before the next version.
-- Facts join on team_id + match_date between valid_from and valid_to.
with seasons as (
    select ts.team_id, ts.team_name, s.start_year
    from {{ ref('silver_team_seasons') }} as ts
    join {{ ref('silver_seasons') }} as s using (season_id)
),

flagged as (
    select
        *,
        coalesce(team_name != lag(team_name) over w, true) as starts_version
    from seasons
    window w as (partition by team_id order by start_year)
),

numbered as (
    select
        *,
        sum(starts_version::int) over (partition by team_id order by start_year) as version
    from flagged
),

versions as (
    select
        team_id,
        version,
        any_value(team_name) as team_name,
        min(start_year) as first_season_start_year,
        max(start_year) as last_season_start_year
    from numbered
    group by team_id, version
)

select
    md5(team_id || '|' || cast(version as varchar)) as team_sk,
    team_id,
    version,
    team_name,
    first_season_start_year,
    last_season_start_year,
    case
        when version = 1 then date '1900-01-01'
        else make_date(first_season_start_year, 7, 1)
    end as valid_from,
    coalesce(
        lead(make_date(first_season_start_year, 7, 1)) over (partition by team_id order by version)
            - interval 1 day,
        date '9999-12-31'
    )::date as valid_to,
    lead(version) over (partition by team_id order by version) is null as is_current
from versions
