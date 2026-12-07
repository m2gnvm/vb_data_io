select source_name, source_id as source_team_id, canonical_id as team_id, source_label, created_at
from {{ ref('stg_source_id_map') }}
where entity_type = 'team'
