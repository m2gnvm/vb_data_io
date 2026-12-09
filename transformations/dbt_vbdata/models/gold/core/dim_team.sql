-- One row per canonical team. Club names change with sponsors every season;
-- team_name is the most recent season's name.
with team_seasons as (
    select ts.team_id, ts.team_name, s.start_year
    from {{ ref('silver_team_seasons') }} ts
    join {{ ref('silver_seasons') }} s using (season_id)
)

select
    t.team_id,
    arg_max(ts.team_name, ts.start_year) as team_name,
    t.country,
    min(ts.start_year) as first_season_start_year,
    max(ts.start_year) as last_season_start_year,
    count(distinct ts.start_year) as seasons_played
from {{ ref('silver_teams') }} t
left join team_seasons ts using (team_id)
group by t.team_id, t.country
