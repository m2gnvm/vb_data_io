-- Pre-match form for every team and match. All "form_" columns use only
-- matches played BEFORE this one, so they are safe as ML features (no leakage).
with ordered as (
    select
        *,
        row_number() over (partition by team_id, season_id order by start_time) as match_number_in_season
    from {{ ref('int_team_matches') }}
)

select
    match_id,
    season_id,
    team_id,
    opponent_team_id,
    is_home,
    match_date,
    match_number_in_season,
    is_win,
    count(*) over prev10 as form_matches,
    avg(is_win::int) over prev10 as form_win_rate_last10,
    sum(sets_won) over prev10 as form_sets_won_last10,
    sum(sets_lost) over prev10 as form_sets_lost_last10,
    {{ safe_divide('sum(points_won) over prev10', 'sum(points_won + points_lost) over prev10') }}
        as form_point_share_last10,
    avg(is_win::int) over prev_all_season as season_win_rate_before
from ordered
window
    prev10 as (partition by team_id order by start_time rows between 10 preceding and 1 preceding),
    prev_all_season as (
        partition by team_id, season_id order by start_time
        rows between unbounded preceding and 1 preceding
    )
