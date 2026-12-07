select
    s.season_id,
    s.competition_id,
    c.competition_name,
    s.season_name,
    s.start_year,
    s.end_year,
    s.start_date,
    s.end_date
from {{ ref('stg_seasons') }} s
join {{ ref('stg_competitions') }} c using (competition_id)
