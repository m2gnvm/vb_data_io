-- Automatic player matches across sources (ADR-010): the same normalised full
-- name, the same birth date and the same gender (sources seed: a women's and
-- a men's league never share players), with exactly one player per source in
-- the group (ambiguous groups are not merged). Every matched player gets the
-- canonical ID minted from the record of the highest-priority source
-- (PlusLiga before TAURON 1. Liga), so a player who moves between leagues
-- keeps one ID.
--
-- Built from Bronze only (no canonical_id here), so canonical_id can use it.
with players as (
    select source_name, player_id, full_name, birth_date
    from {{ ref('brz_pls__players') }}
    where _is_latest and birth_date is not null and full_name is not null
    qualify row_number() over (
        partition by source_name, player_id order by tour_id desc
    ) = 1
),

keyed as (
    select p.*, {{ person_key('p.full_name') }} as name_key, s.priority, s.gender
    from players as p
    join {{ ref('sources') }} as s using (source_name)
),

groups as (
    select name_key, birth_date, gender
    from keyed
    group by name_key, birth_date, gender
    having count(*) = count(distinct source_name) and count(distinct source_name) > 1
),

ranked as (
    select
        k.*,
        first_value(k.source_name) over w as anchor_source,
        first_value(k.player_id) over w as anchor_player_id
    from keyed as k
    join groups as g using (name_key, birth_date, gender)
    window w as (partition by k.name_key, k.birth_date, k.gender order by k.priority)
)

select
    'player' as entity_type,
    source_name,
    cast(player_id as varchar) as source_id,
    {{ mint_id('player', 'anchor_player_id', 'anchor_source') }} as canonical_id,
    'name_and_birth_date' as match_rule,
    name_key || '|' || cast(birth_date as varchar) || '|' || gender as match_key
from ranked
where not (source_name = anchor_source and player_id = anchor_player_id)
