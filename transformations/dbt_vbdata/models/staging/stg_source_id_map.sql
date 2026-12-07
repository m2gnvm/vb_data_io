select
    entity_type,
    source_name,
    source_id,
    canonical_id,
    source_label,
    created_at
from {{ source('silver', 'source_id_map') }}
