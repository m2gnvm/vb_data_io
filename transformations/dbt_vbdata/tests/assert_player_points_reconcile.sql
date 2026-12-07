-- For each team in a match with player stats:
--   team points >= its players' points + opponent serve and attack errors.
-- The rest are opponent errors not in player stats (net touches etc.).
-- A gap below -reconciliation_tolerance means wrong or double-counted data.
with player_side as (
    select
        match_id,
        team_id,
        sum(points_total) as player_points,
        sum(serve_errors + attack_errors) as errors_given
    from {{ ref('fct_player_match_stats') }}
    group by match_id, team_id
)

select
    t.match_id,
    t.team_id,
    t.points_won,
    p.player_points,
    o.errors_given as opponent_errors,
    t.points_won - p.player_points - o.errors_given as unexplained
from {{ ref('int_team_matches') }} t
join player_side p on p.match_id = t.match_id and p.team_id = t.team_id
join player_side o on o.match_id = t.match_id and o.team_id = t.opponent_team_id
where t.points_won - p.player_points - o.errors_given < -{{ var('reconciliation_tolerance') }}
