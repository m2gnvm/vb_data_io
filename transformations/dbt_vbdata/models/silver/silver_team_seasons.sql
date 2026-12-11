-- A team in a competition season, with that season's (sponsor) name.
-- The name comes from the team page; when PLS has no team page for a team in
-- a season (HTTP 404, e.g. PlusLiga 2021/22 MKS Będzin), from the newest
-- schedule page instead.
with team_pages as (
    select source_name, tour_id, team_id, team_name, _source_record_id
    from {{ ref('brz_pls__team_seasons') }}
    where _is_latest
),

schedule_teams as (
    select source_name, tour_id, team_a_id as team_id, team_a_name as team_name
    from {{ ref('brz_pls__schedule') }} where _is_latest
    union all
    select source_name, tour_id, team_b_id, team_b_name
    from {{ ref('brz_pls__schedule') }} where _is_latest
),

without_page as (
    select source_name, tour_id, team_id, max(team_name) as team_name
    from schedule_teams
    anti join team_pages using (source_name, tour_id, team_id)
    group by source_name, tour_id, team_id
),

teams as (
    select source_name, tour_id, team_id, team_name, _source_record_id as source_record_id
    from team_pages
    union all
    select source_name, tour_id, team_id, team_name, null
    from without_page
)

select
    {{ season_id('s.competition_id', 's.start_year') }} as season_id,
    {{ canonical_id('team', 't.team_id', 't.source_name') }} as team_id,
    t.team_name,
    t.source_name,
    t.source_record_id
from teams as t
join {{ ref('pls_tours') }} as s using (source_name, tour_id)
