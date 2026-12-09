select season_id, team_id, team_name
from {{ ref('silver_team_seasons') }}
