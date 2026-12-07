-- One row per player, team and season (a mid-season transfer gives two rows).
with totals as (
    select
        season_id,
        player_id,
        team_id,
        count(*) as matches_played,
        sum(sets_played) as sets_played,
        sum(points_total) as points_total,
        sum(service_aces) as service_aces,
        sum(serve_attempts) as serve_attempts,
        sum(serve_errors) as serve_errors,
        sum(block_points) as block_points,
        sum(attack_attempts) as attack_attempts,
        sum(attack_kills) as attack_kills,
        sum(attack_errors) as attack_errors,
        sum(attack_blocked) as attack_blocked,
        sum(reception_attempts) as reception_attempts,
        sum(positive_receptions) as positive_receptions,
        sum(perfect_receptions) as perfect_receptions
    from {{ ref('fct_player_match_stats') }}
    group by season_id, player_id, team_id
)

select
    t.*,
    p.full_name,
    r.position,
    bts.team_name,
    {{ safe_divide('t.points_total', 't.sets_played') }} as points_per_set,
    {{ attack_efficiency('t.attack_kills', 't.attack_errors', 't.attack_blocked', 't.attack_attempts') }}
        as attack_efficiency,
    {{ serve_efficiency('t.service_aces', 't.serve_errors', 't.serve_attempts') }} as serve_efficiency,
    {{ safe_divide('t.positive_receptions', 't.reception_attempts') }} as positive_reception_pct,
    {{ safe_divide('t.perfect_receptions', 't.reception_attempts') }} as perfect_reception_pct
from totals t
join {{ ref('dim_player') }} p using (player_id)
left join {{ ref('bridge_player_team_season') }} r using (season_id, player_id, team_id)
left join {{ ref('bridge_team_season') }} bts using (season_id, team_id)
