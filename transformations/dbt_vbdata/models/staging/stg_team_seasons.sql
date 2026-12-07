select
    season_id,
    team_id,
    team_name,
    source_name,
    source_record_id
from {{ source('silver', 'team_seasons') }}
