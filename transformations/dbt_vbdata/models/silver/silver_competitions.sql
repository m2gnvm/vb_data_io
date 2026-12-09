select competition_id, competition_name, country, gender
from {{ ref('competitions') }}
