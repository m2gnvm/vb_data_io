-- Every identity override canonical_id() applies, in priority order:
--   1. manual merges from the id_overrides seed (reviewed in git),
--   2. automatic player matches across leagues (silver_player_identity_matches).
-- A source ID without an override gets a minted ID (ADR-006).
with manual as (
    select entity_type, source_name, source_id, canonical_id, 'manual' as match_rule
    from {{ ref('id_overrides') }}
),

automatic as (
    select a.entity_type, a.source_name, a.source_id, a.canonical_id, a.match_rule
    from {{ ref('silver_player_identity_matches') }} as a
    anti join manual as m using (entity_type, source_name, source_id)
)

select * from manual
union all
select * from automatic
