-- A club plays in one league per season. If a canonical team appears in two
-- competitions in the same season, two different clubs were merged by
-- mistake (check the id_overrides seed).
select t.team_id, s.start_year, list(distinct s.competition_id) as competitions
from {{ ref('silver_team_seasons') }} as t
join {{ ref('silver_seasons') }} as s using (season_id)
group by t.team_id, s.start_year
having count(distinct s.competition_id) > 1
