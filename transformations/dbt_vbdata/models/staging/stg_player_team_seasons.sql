select
    season_id,
    player_id,
    team_id,
    shirt_number,
    position,
    date_from,
    date_to
from {{ source('silver', 'player_team_seasons') }}
