select
    season_id,
    competition_id,
    name as season_name,
    start_year,
    end_year,
    start_date,
    end_date
from {{ source('silver', 'seasons') }}
