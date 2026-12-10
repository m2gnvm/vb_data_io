-- Per-player, per-match numbers with names, for player pages.
select
    s.*,
    p.full_name,
    t.team_name,
    o.team_name as opponent_name
from gold.fct_player_match_stats as s
join gold.dim_player as p using (player_id)
left join gold.bridge_team_season as t
    on t.season_id = s.season_id and t.team_id = s.team_id
left join gold.bridge_team_season as o
    on o.season_id = s.season_id and o.team_id = s.opponent_team_id
