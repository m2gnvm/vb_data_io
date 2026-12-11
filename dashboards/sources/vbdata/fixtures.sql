-- Upcoming matches. Evidence writes an invalid (empty) Parquet file for a
-- source with zero rows, which fails the build: in summer there are no
-- fixtures at all. So there is always one placeholder row (is_placeholder),
-- and every page filters it out.
select
    f.*,
    '/teams/' || f.team_a_id as team_a_link,
    '/teams/' || f.team_b_id as team_b_link,
    false as is_placeholder
from gold.mart_fixtures as f
union all by name
select null as season_id, true as is_placeholder
where not exists (select 1 from gold.mart_fixtures)
