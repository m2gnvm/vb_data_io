{{
    config(
        materialized='incremental',
        unique_key='match_id',
        incremental_strategy='delete+insert',
        on_schema_change='fail',
    )
}}
-- One row per match, from the newest version of its match page.
-- Incremental: only pages loaded into Bronze since the last run are processed;
-- delete+insert replaces their previous rows (corrections).
with pages as (
    select *
    from {{ ref('brz_pls__matches') }}
    where _is_latest {{ loaded_since_last_run() }}
),

season_of_match as (
    select source_name, match_id, max(tour_id) as tour_id
    from {{ ref('brz_pls__schedule') }}
    where _is_latest
    group by source_name, match_id
),

played as (
    select *, home_sets is not null and away_sets is not null as has_score
    from pages
)

select
    {{ canonical_id('match', 'p.match_id', 'p.source_name') }} as match_id,
    s.competition_id,
    {{ season_id('s.competition_id', 's.start_year') }} as season_id,
    {{ canonical_id('team', 'p.home_team_id', 'p.source_name') }} as home_team_id,
    {{ canonical_id('team', 'p.away_team_id', 'p.source_name') }} as away_team_id,
    case when p.venue_name is not null then {{ canonical_id('venue', slug('p.venue_name')) }} end
        as venue_id,
    {{ local_date('p.start_time') }} as match_date,
    p.start_time,
    case
        when not p.has_score then 'scheduled'
        when greatest(p.home_sets, p.away_sets) = 3 then 'completed'
        else 'in_progress'
    end as status,
    p.phase as source_phase,
    case
        when lower(p.phase) like '%zasadnicza%' then 'regular_season'
        when lower(p.phase) like '%play%' then 'playoff'
        else 'other'
    end as phase,
    p.round,
    case when p.has_score then p.home_sets end as home_sets_won,
    case when p.has_score then p.away_sets end as away_sets_won,
    p.attendance,
    case
        when p.mvp_player_id is not null
            then {{ canonical_id('player', 'p.mvp_player_id', 'p.source_name') }}
    end
        as mvp_player_id,
    p.source_name,
    cast(p.match_id as varchar) as source_match_id,
    p._loaded_at,
    {{ identity_version() }} as _identity_version
from played as p
left join season_of_match as sm using (source_name, match_id)
left join {{ ref('pls_tours') }} as s on s.source_name = sm.source_name and s.tour_id = sm.tour_id
