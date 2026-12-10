-- One row per match on the newest version of each season's schedule page,
-- including matches that have not been played yet (fixtures). The hour is
-- NULL until PLS confirms it (about two weeks ahead, see plusliga.v2).
-- team_a/team_b follow the schedule page; home/away is only known from the
-- match page (silver_matches).
with latest as (
    select *
    from {{ ref('brz_pls__schedule') }}
    where _is_latest
)

select
    {{ canonical_id('match', 'l.match_id', 'l.source_name') }} as match_id,
    s.competition_id,
    {{ season_id('s.competition_id', 's.start_year') }} as season_id,
    coalesce(l.match_date, {{ local_date('l.start_time') }}) as match_date,
    l.start_time,
    l.start_time is not null as is_time_confirmed,
    l.phase_label,
    {{ canonical_id('team', 'l.team_a_id', 'l.source_name') }} as team_a_id,
    l.team_a_name,
    {{ canonical_id('team', 'l.team_b_id', 'l.source_name') }} as team_b_id,
    l.team_b_name,
    l.team_a_sets,
    l.team_b_sets,
    l.team_a_sets is not null and l.team_b_sets is not null as has_result,
    l.source_name,
    cast(l.match_id as varchar) as source_match_id
from latest as l
join {{ ref('pls_tours') }} as s using (source_name, tour_id)
