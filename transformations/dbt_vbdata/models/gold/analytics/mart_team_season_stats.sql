-- One row per team and season (all phases): results, skill totals, per-set
-- rates and efficiencies, plus the same skills *conceded* to opponents.
-- Definitions: docs/metrics/metrics.md.
with results as (
    select
        season_id,
        team_id,
        count(*) as matches_played,
        count(*) filter (where is_win) as wins,
        sum(sets_won) as sets_won,
        sum(sets_lost) as sets_lost,
        sum(sets_won + sets_lost) as sets_played,
        sum(points_won) as rally_points_won,
        sum(points_lost) as rally_points_lost
    from {{ ref('int_team_matches') }}
    group by season_id, team_id
),

skills as (
    -- by_team: what the team did; by_opponent: what it conceded.
    select
        season_id,
        side,
        team_id,
        sum(points_total) as points_scored,
        sum(service_aces) as service_aces,
        sum(serve_attempts) as serve_attempts,
        sum(serve_errors) as serve_errors,
        sum(attack_attempts) as attack_attempts,
        sum(attack_kills) as attack_kills,
        sum(attack_errors) as attack_errors,
        sum(attack_blocked) as attack_blocked,
        sum(block_points) as block_points,
        sum(reception_attempts) as reception_attempts,
        sum(reception_errors) as reception_errors,
        sum(positive_receptions) as positive_receptions,
        sum(perfect_receptions) as perfect_receptions
    from (
        select *, 'by_team' as side from {{ ref('fct_player_match_stats') }}
        union all
        select * replace (opponent_team_id as team_id), 'by_opponent'
        from {{ ref('fct_player_match_stats') }}
    )
    group by season_id, side, team_id
),

own as (select * from skills where side = 'by_team'),
opp as (select * from skills where side = 'by_opponent')

select
    r.season_id,
    r.team_id,
    bts.team_name,
    r.matches_played,
    r.wins,
    r.matches_played - r.wins as losses,
    r.sets_won,
    r.sets_lost,
    r.sets_played,
    r.rally_points_won,
    r.rally_points_lost,
    round({{ safe_divide('r.rally_points_won', 'r.rally_points_won + r.rally_points_lost') }}, 4)
        as rally_point_share,

    -- what the team did
    o.points_scored,
    o.service_aces,
    o.serve_errors,
    o.serve_attempts,
    o.attack_kills,
    o.attack_errors,
    o.attack_blocked,
    o.attack_attempts,
    o.block_points,
    o.reception_attempts,
    o.reception_errors,
    round({{ safe_divide('o.service_aces', 'r.sets_played') }}, 3) as aces_per_set,
    round({{ safe_divide('o.serve_errors', 'r.sets_played') }}, 3) as serve_errors_per_set,
    round({{ safe_divide('o.block_points', 'r.sets_played') }}, 3) as blocks_per_set,
    round({{ safe_divide('o.attack_kills', 'r.sets_played') }}, 3) as kills_per_set,
    round({{ serve_efficiency('o.service_aces', 'o.serve_errors', 'o.serve_attempts') }}, 4)
        as serve_efficiency,
    round({{ safe_divide('o.attack_kills', 'o.attack_attempts') }}, 4) as attack_kill_pct,
    round(
        {{ attack_efficiency('o.attack_kills', 'o.attack_errors', 'o.attack_blocked', 'o.attack_attempts') }},
        4
    ) as attack_efficiency,
    round({{ safe_divide('o.positive_receptions', 'o.reception_attempts') }}, 4)
        as positive_reception_pct,
    round({{ safe_divide('o.perfect_receptions', 'o.reception_attempts') }}, 4)
        as perfect_reception_pct,

    -- what the team conceded (opponents' numbers against it)
    round(
        {{ attack_efficiency('x.attack_kills', 'x.attack_errors', 'x.attack_blocked', 'x.attack_attempts') }},
        4
    ) as opp_attack_efficiency,
    round({{ safe_divide('x.service_aces', 'r.sets_played') }}, 3) as opp_aces_per_set,
    round({{ safe_divide('x.block_points', 'r.sets_played') }}, 3) as opp_blocks_per_set
from results as r
left join own as o using (season_id, team_id)
left join opp as x using (season_id, team_id)
left join {{ ref('bridge_team_season') }} as bts using (season_id, team_id)
