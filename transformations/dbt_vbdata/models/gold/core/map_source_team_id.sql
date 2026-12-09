select source_name, source_id as source_team_id, canonical_id as team_id, source_label
from {{ ref('silver_source_id_map') }}
where entity_type = 'team'
