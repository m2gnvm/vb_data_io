-- Upcoming matches: on the newest schedule page but not completed yet.
-- start_time is NULL until the hour is confirmed (is_time_confirmed).
select
    s.season_id,
    s.match_id,
    s.match_date,
    s.start_time,
    strftime(timezone('Europe/Warsaw', s.start_time), '%H:%M') as kickoff_local,
    s.is_time_confirmed,
    s.phase_label,
    s.team_a_id,
    coalesce(ta.team_name, s.team_a_name) as team_a_name,
    s.team_b_id,
    coalesce(tb.team_name, s.team_b_name) as team_b_name
from {{ ref('silver_schedule') }} as s
left join {{ ref('bridge_team_season') }} as ta
    on ta.season_id = s.season_id and ta.team_id = s.team_a_id
left join {{ ref('bridge_team_season') }} as tb
    on tb.season_id = s.season_id and tb.team_id = s.team_b_id
where not s.has_result
    and s.match_id not in (
        select match_id from {{ ref('fct_match') }} where status = 'completed'
    )
