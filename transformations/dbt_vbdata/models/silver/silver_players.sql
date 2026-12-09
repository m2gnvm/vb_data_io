-- One row per canonical player; attributes from the most recent season page.
with pages as (
    select p.*, s.start_year
    from {{ ref('brz_plusliga__players') }} as p
    join {{ ref('plusliga_seasons') }} as s using (tour_id)
    where p._is_latest
    qualify row_number() over (partition by p.player_id order by s.start_year desc) = 1
)

select
    {{ canonical_id('player', 'p.player_id') }} as player_id,
    p.full_name,
    p.birth_date,
    cast(null as varchar) as nationality,
    pm.position,
    case when p.height_cm between 120 and 250 then p.height_cm end as height_cm,
    'plusliga' as source_name,
    p._source_record_id as source_record_id
from pages as p
left join {{ ref('position_map') }} as pm
    on pm.source_name = 'plusliga' and pm.source_label = lower(trim(p.position_label))
