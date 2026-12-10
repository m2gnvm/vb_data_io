select competition_id, competition_name, country, gender, tier
from {{ ref('competitions') }}
