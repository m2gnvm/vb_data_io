select competition_id, name as competition_name, country, gender
from {{ source('silver', 'competitions') }}
