-- Crosswalk: every source identifier -> canonical identifier (ADR-006, ADR-010).
-- IDs are minted deterministically per source; silver_identity_overrides holds
-- manual merges and automatic cross-league player matches.
with seen as (
    select source_name, 'team' as entity_type, cast(team_id as varchar) as source_id,
        team_name as label
    from {{ ref('brz_pls__team_seasons') }} where _is_latest
    union all
    select source_name, 'team', cast(home_team_id as varchar), home_team_name
    from {{ ref('brz_pls__matches') }} where _is_latest
    union all
    select source_name, 'team', cast(away_team_id as varchar), away_team_name
    from {{ ref('brz_pls__matches') }} where _is_latest
    union all
    select source_name, 'player', cast(player_id as varchar), full_name
    from {{ ref('brz_pls__players') }} where _is_latest
    union all
    select source_name, 'player', cast(player_id as varchar), player_name
    from {{ ref('brz_pls__team_rosters') }} where _is_latest
    union all
    select source_name, 'match', cast(match_id as varchar), null
    from {{ ref('brz_pls__schedule') }} where _is_latest
    union all
    select source_name, 'venue', {{ slug('venue_name') }}, venue_name
    from {{ ref('brz_pls__matches') }} where _is_latest and venue_name is not null
),

distinct_ids as (
    select source_name, entity_type, source_id, min(label) as source_label
    from seen
    group by source_name, entity_type, source_id
)

{% for entity in ['team', 'player', 'match', 'venue'] %}
select
    entity_type,
    source_name,
    source_id,
    {# venues are shared by all PLS leagues (see silver_venues) #}
    {{ canonical_id(entity, 'source_id', "'plusliga'" if entity == 'venue' else 'source_name') }}
        as canonical_id,
    source_label
from distinct_ids
where entity_type = '{{ entity }}'
{% if not loop.last %}union all{% endif %}
{% endfor %}
