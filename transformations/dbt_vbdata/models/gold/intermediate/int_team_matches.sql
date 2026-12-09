-- One row per team per completed match: the building block for standings and form.
with matches as (
    select * from {{ ref('silver_matches') }} where status = 'completed'
),

set_points as (
    select
        match_id,
        sum(home_points) filter (where not is_golden_set) as home_points,
        sum(away_points) filter (where not is_golden_set) as away_points
    from {{ ref('silver_match_sets') }}
    group by match_id
),

sides as (
    select
        m.match_id, m.season_id, m.phase, m.match_date, m.start_time,
        m.home_team_id as team_id, m.away_team_id as opponent_team_id, true as is_home,
        m.home_sets_won as sets_won, m.away_sets_won as sets_lost,
        p.home_points as points_won, p.away_points as points_lost
    from matches m left join set_points p using (match_id)
    union all
    select
        m.match_id, m.season_id, m.phase, m.match_date, m.start_time,
        m.away_team_id, m.home_team_id, false,
        m.away_sets_won, m.home_sets_won,
        p.away_points, p.home_points
    from matches m left join set_points p using (match_id)
)

select
    *,
    sets_won > sets_lost as is_win,
    -- PlusLiga table points: 3:0 / 3:1 -> 3 and 0; 3:2 -> 2 and 1.
    case
        when sets_won = 3 and sets_lost <= 1 then 3
        when sets_won = 3 and sets_lost = 2 then 2
        when sets_won = 2 and sets_lost = 3 then 1
        else 0
    end as league_points
from sides
