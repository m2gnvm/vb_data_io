-- Grain: one row per match.
with set_totals as (
    select
        match_id,
        count(*) filter (where not is_golden_set) as sets_played,
        sum(home_points) filter (where not is_golden_set) as home_points,
        sum(away_points) filter (where not is_golden_set) as away_points,
        sum(duration_minutes) as duration_minutes,
        bool_or(is_golden_set) as has_golden_set
    from {{ ref('stg_match_sets') }}
    group by match_id
)

select
    m.match_id,
    m.competition_id,
    m.season_id,
    m.phase,
    m.round,
    m.match_date,
    m.start_time,
    m.status,
    m.home_team_id,
    m.away_team_id,
    m.venue_id,
    m.home_sets_won,
    m.away_sets_won,
    case
        when m.status = 'completed' and m.home_sets_won > m.away_sets_won then m.home_team_id
        when m.status = 'completed' then m.away_team_id
    end as winner_team_id,
    t.sets_played,
    t.sets_played = 5 as went_to_tiebreak,
    t.home_points,
    t.away_points,
    t.duration_minutes,
    coalesce(t.has_golden_set, false) as has_golden_set,
    m.attendance,
    m.mvp_player_id,
    m.source_name,
    m.source_match_id
from {{ ref('stg_matches') }} m
left join set_totals t using (match_id)
