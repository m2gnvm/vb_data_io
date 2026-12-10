-- Competition seasons that have matches: top league first, newest first.
select
    s.season_id,
    s.competition_id,
    s.competition_name || ' ' || s.season_name as season_name,
    s.season_name as season_years,
    s.competition_name,
    s.tier,
    s.start_year
from gold.dim_season as s
where exists (select 1 from gold.fct_match as m where m.season_id = s.season_id)
order by s.start_year desc, s.tier
