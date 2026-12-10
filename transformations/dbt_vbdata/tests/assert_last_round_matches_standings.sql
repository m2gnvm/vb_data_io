-- The table after a season's last round must equal the season table.
with last_round as (
    select *
    from {{ ref('mart_standings_by_round') }}
    qualify round = max(round) over (partition by season_id)
)

select l.season_id, l.team_id, l.position, s.position as standings_position
from last_round as l
join {{ ref('mart_standings') }} as s using (season_id, team_id)
where l.position <> s.position or l.league_points <> s.league_points
