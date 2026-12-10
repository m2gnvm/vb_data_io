-- One row per season, with its first and last scheduled match day.
with schedule as (
    -- match_date exists since plusliga.v2; older rows only have start_time.
    select tour_id, coalesce(match_date, {{ local_date('start_time') }}) as match_date
    from {{ ref('brz_plusliga__schedule') }}
    where _is_latest
)

select
    {{ plusliga_season_id('s.start_year') }} as season_id,
    'plusliga' as competition_id,
    cast(s.start_year as varchar) || '/' || cast(s.start_year + 1 as varchar) as season_name,
    s.start_year,
    s.start_year + 1 as end_year,
    min(sc.match_date) as start_date,
    max(sc.match_date) as end_date
from schedule as sc
join {{ ref('plusliga_seasons') }} as s using (tour_id)
group by s.start_year
