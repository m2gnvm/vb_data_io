-- Competition seasons that have matches. league_order sorts the League picker:
-- men's leagues by tier, then women's (PlusLiga first, so it is the default).
select
    s.season_id,
    s.competition_id,
    s.competition_name || ' ' || s.season_name as season_name,
    s.season_name as season_years,
    s.competition_name,
    c.gender,
    s.tier,
    (case c.gender when 'men' then 0 else 10 end) + s.tier as league_order,
    s.start_year
from gold.dim_season as s
join gold.dim_competition as c using (competition_id)
where exists (select 1 from gold.fct_match as m where m.season_id = s.season_id)
order by s.start_year desc, league_order
