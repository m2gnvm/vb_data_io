select source_name, source_id as source_player_id, canonical_id as player_id, source_label, created_at
from {{ ref('stg_source_id_map') }}
where entity_type = 'player'
