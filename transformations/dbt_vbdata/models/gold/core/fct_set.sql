-- Grain: one row per set in a match.
select
    s.match_id,
    m.season_id,
    s.set_number,
    s.is_golden_set,
    s.home_points,
    s.away_points,
    case when s.home_points > s.away_points then m.home_team_id else m.away_team_id end
        as winner_team_id,
    abs(s.home_points - s.away_points) as point_margin,
    greatest(s.home_points, s.away_points) > case when s.set_number >= 5 then 15 else 25 end
        as went_to_extra_points,
    s.duration_minutes
from {{ ref('silver_match_sets') }} s
join {{ ref('silver_matches') }} m using (match_id)
