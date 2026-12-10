-- One row per canonical team (a club). A club seen in several leagues (after
-- promotion or relegation) is one row: its source IDs are merged by the
-- id_overrides seed. Names are per season: silver_team_seasons.
with source_ids as (
    select source_name, team_id as source_team_id
    from {{ ref('brz_pls__team_seasons') }} where _is_latest
    union
    select source_name, home_team_id from {{ ref('brz_pls__matches') }} where _is_latest
    union
    select source_name, away_team_id from {{ ref('brz_pls__matches') }} where _is_latest
)

select distinct
    {{ canonical_id('team', 'source_team_id', 'source_name') }} as team_id,
    'POL' as country
from source_ids
