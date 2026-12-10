-- PLS has no venue IDs: the slug of the venue name is the source ID. A hall
-- used in both leagues is one venue, so venue IDs of every PLS league are
-- minted in the 'plusliga' namespace (stable IDs for existing venues).
with venues as (
    select
        {{ slug('venue_name') }} as venue_slug,
        venue_name,
        venue_city,
        venue_capacity,
        start_time
    from {{ ref('brz_pls__matches') }}
    where _is_latest and venue_name is not null
),

latest as (
    select
        venue_slug,
        arg_max(venue_name, start_time) as venue_name,
        arg_max(venue_city, start_time) as city,
        arg_max(venue_capacity, start_time) as capacity
    from venues
    group by venue_slug
)

select
    {{ canonical_id('venue', 'venue_slug') }} as venue_id,
    venue_name,
    city,
    'POL' as country,
    nullif(capacity, 0) as capacity
from latest
