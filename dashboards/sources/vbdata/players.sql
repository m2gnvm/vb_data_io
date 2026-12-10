select player_id, full_name, position, height_cm, birth_date, nationality, latest_team_id,
    '/players/' || player_id as player_link
from gold.dim_player
