select source_name, source_id as source_player_id, canonical_id as player_id, source_label
from {{ ref('silver_source_id_map') }}
where entity_type = 'player'
