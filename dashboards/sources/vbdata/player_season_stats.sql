select *,
    '/players/' || player_id as player_link,
    '/teams/' || team_id as team_link
from gold.mart_player_season_stats
