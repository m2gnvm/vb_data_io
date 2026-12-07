select team_id, country
from {{ source('silver', 'teams') }}
