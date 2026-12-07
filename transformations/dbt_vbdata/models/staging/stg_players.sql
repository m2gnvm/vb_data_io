select
    player_id,
    full_name,
    birth_date,
    nationality,
    position,
    height_cm,
    source_name,
    source_record_id
from {{ source('silver', 'players') }}
