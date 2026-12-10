-- One row per canonical player; attributes from the most recent season page,
-- in any league (a player matched across leagues is one row).
with pages as (
    select
        p.*,
        s.start_year,
        {{ canonical_id('player', 'p.player_id', 'p.source_name') }} as canonical_player_id
    from {{ ref('brz_pls__players') }} as p
    join {{ ref('pls_tours') }} as s using (source_name, tour_id)
    where p._is_latest
    qualify row_number() over (
        partition by canonical_player_id
        order by s.start_year desc, s.competition_id = 'plusliga' desc
    ) = 1
)

select
    p.canonical_player_id as player_id,
    p.full_name,
    p.birth_date,
    cast(null as varchar) as nationality,
    pm.position,
    case when p.height_cm between 120 and 250 then p.height_cm end as height_cm,
    p.source_name,
    p._source_record_id as source_record_id
from pages as p
left join {{ ref('position_map') }} as pm
    on pm.source_name = p.source_name and pm.source_label = lower(trim(p.position_label))
