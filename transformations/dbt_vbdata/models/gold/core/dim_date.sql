-- Calendar covering all seasons.
with bounds as (
    select min(start_date) as first_day, max(end_date) as last_day
    from {{ ref('silver_seasons') }}
)

select
    d::date as date_day,
    year(d) as year,
    month(d) as month,
    day(d) as day_of_month,
    isodow(d) as iso_day_of_week,
    dayname(d) as day_name,
    isodow(d) in (6, 7) as is_weekend
from bounds, unnest(generate_series(first_day::timestamp, last_day::timestamp, interval 1 day)) as t(d)
