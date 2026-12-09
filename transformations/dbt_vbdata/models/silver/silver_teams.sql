-- One row per canonical team (names are per season: silver_team_seasons).
with source_ids as (
    select team_id as source_team_id from {{ ref('brz_plusliga__team_seasons') }} where _is_latest
    union
    select home_team_id from {{ ref('brz_plusliga__matches') }} where _is_latest
    union
    select away_team_id from {{ ref('brz_plusliga__matches') }} where _is_latest
)

select distinct
    {{ canonical_id('team', 'source_team_id') }} as team_id,
    'POL' as country
from source_ids
