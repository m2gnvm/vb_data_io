-- Grain: one player in one match. Metric definitions: docs/metrics/metrics.md.
select
    p.match_id,
    p.player_id,
    p.team_id,
    case when p.team_id = m.home_team_id then m.away_team_id else m.home_team_id end
        as opponent_team_id,
    p.team_id = m.home_team_id as is_home,
    m.season_id,
    m.phase,
    m.match_date,
    p.sets_played,
    p.points_total,
    p.serve_attempts,
    p.serve_errors,
    p.service_aces,
    p.reception_attempts,
    p.reception_errors,
    p.positive_receptions,
    p.perfect_receptions,
    p.attack_attempts,
    p.attack_errors,
    p.attack_blocked,
    p.attack_kills,
    p.block_points,
    {{ attack_efficiency('p.attack_kills', 'p.attack_errors', 'p.attack_blocked', 'p.attack_attempts') }}
        as attack_efficiency,
    {{ safe_divide('p.attack_kills', 'p.attack_attempts') }} as attack_kill_pct,
    {{ serve_efficiency('p.service_aces', 'p.serve_errors', 'p.serve_attempts') }}
        as serve_efficiency,
    {{ safe_divide('p.positive_receptions', 'p.reception_attempts') }} as positive_reception_pct,
    {{ safe_divide('p.perfect_receptions', 'p.reception_attempts') }} as perfect_reception_pct,
    {{ safe_divide('p.points_total', 'p.sets_played') }} as points_per_set,
    p.source_name
from {{ ref('silver_player_match_stats') }} p
join {{ ref('silver_matches') }} m using (match_id)
