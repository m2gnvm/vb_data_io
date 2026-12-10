-- Seasons that have matches, newest first.
select s.season_id, s.season_name, s.start_year
from gold.dim_season as s
where exists (select 1 from gold.fct_match as m where m.season_id = s.season_id)
order by s.start_year desc
