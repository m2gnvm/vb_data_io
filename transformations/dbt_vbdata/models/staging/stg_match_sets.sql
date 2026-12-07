select
    match_id,
    set_number,
    home_points,
    away_points,
    duration_minutes,
    is_golden_set
from {{ source('silver', 'match_sets') }}
