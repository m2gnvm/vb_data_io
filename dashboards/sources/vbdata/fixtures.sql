select *,
    '/teams/' || team_a_id as team_a_link,
    '/teams/' || team_b_id as team_b_link
from gold.mart_fixtures
