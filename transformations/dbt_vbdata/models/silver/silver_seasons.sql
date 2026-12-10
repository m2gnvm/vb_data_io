-- One row per competition season, with its first and last scheduled match day.
with schedule as (
    -- match_date exists since plusliga.v2; older rows only have start_time.
    select source_name, tour_id, coalesce(match_date, {{ local_date('start_time') }}) as match_date
    from {{ ref('brz_pls__schedule') }}
    where _is_latest
)

select
    {{ season_id('t.competition_id', 't.start_year') }} as season_id,
    t.competition_id,
    cast(t.start_year as varchar) || '/' || cast(t.start_year + 1 as varchar) as season_name,
    t.start_year,
    t.start_year + 1 as end_year,
    min(sc.match_date) as start_date,
    max(sc.match_date) as end_date
from schedule as sc
join {{ ref('pls_tours') }} as t using (source_name, tour_id)
group by t.competition_id, t.start_year
