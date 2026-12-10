-- Completed matches, ready to display: team names, score, set scores, MVP.
with sets as (
    select
        match_id,
        string_agg(home_points || ':' || away_points, ', ' order by set_number) as set_scores,
        -- the same sets from the away team's point of view (for team pages)
        string_agg(away_points || ':' || home_points, ', ' order by set_number)
            as set_scores_away_view
    from {{ ref('fct_set') }}
    group by match_id
)

select
    m.season_id,
    m.match_id,
    m.phase,
    m.round,
    m.match_date,
    m.start_time,
    strftime(timezone('Europe/Warsaw', m.start_time), '%H:%M') as kickoff_local,
    m.home_team_id,
    h.team_name as home_team_name,
    m.away_team_id,
    a.team_name as away_team_name,
    m.home_sets_won,
    m.away_sets_won,
    m.home_sets_won || ':' || m.away_sets_won as score,
    s.set_scores,
    s.set_scores_away_view,
    m.winner_team_id,
    case when m.winner_team_id = m.home_team_id then h.team_name else a.team_name end
        as winner_team_name,
    m.went_to_tiebreak,
    m.home_points,
    m.away_points,
    m.duration_minutes,
    m.attendance,
    p.full_name as mvp_name,
    v.venue_name,
    v.city
from {{ ref('fct_match') }} as m
left join sets as s using (match_id)
left join {{ ref('bridge_team_season') }} as h
    on h.season_id = m.season_id and h.team_id = m.home_team_id
left join {{ ref('bridge_team_season') }} as a
    on a.season_id = m.season_id and a.team_id = m.away_team_id
left join {{ ref('dim_player') }} as p on p.player_id = m.mvp_player_id
left join {{ ref('dim_venue') }} as v using (venue_id)
where m.status = 'completed'
