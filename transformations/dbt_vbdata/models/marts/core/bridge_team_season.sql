select season_id, team_id, team_name
from {{ ref('stg_team_seasons') }}
