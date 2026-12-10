select *,
    '/teams/' || home_team_id as home_link,
    '/teams/' || away_team_id as away_link
from gold.mart_match_results
