select venue_id, name as venue_name, city, country, capacity
from {{ source('silver', 'venues') }}
